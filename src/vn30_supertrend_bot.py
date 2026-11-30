#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BOT SUPERTREND VN30F1M  (CHỈ khung M5)  - backtest + realtime scanner
==========================================================================
Cài đặt:      pip install pandas numpy requests
              (tuỳ nguồn dữ liệu) pip install quantvn   hoặc   pip install xnoapi

Chạy:
  Backtest từ file CSV 1 phút:
      python src/vn30_supertrend_bot.py backtest --csv vn30f1m_1m.csv
  Backtest từ API:
      python src/vn30_supertrend_bot.py backtest --source quantvn
  Realtime + GIAO DIỆN WEB (tự mở trình duyệt tại http://localhost:8765, chỉ cần 1 file này):
      python src/vn30_supertrend_bot.py ui --source quantvn
  Realtime (quét liên tục, báo Telegram):
      export TELEGRAM_TOKEN=xxx  TELEGRAM_CHAT_ID=yyy
      python src/vn30_supertrend_bot.py live --source quantvn

CSV cần cột: time,open,high,low,close,volume  (nến 1 phút, time = giờ BẮT ĐẦU nến, giờ VN)

Quy ước (đã duyệt):
  * Mọi điều kiện xét trên GIÁ ĐÓNG của nến đã đóng.
  * Tín hiệu ở nến n -> vào lệnh ở GIÁ MỞ nến n+1. Thoát lệnh cũng ở giá mở nến kế tiếp.
  * 4 đường Supertrend: factor 4, ATR 10/20/50/100 (công thức SuperTrend V.1 của DieciTrader/Rajandran R,
    chuyển từ Pine v2: TrendUp=max(Up,prev) / TrendDown=min(Dn,prev), Trend=close so với band trước).
  * Tín hiệu = lúc Trend đảo chiều (tương đương cross(close, Tsl)). Không dùng mũi tên.
  * Entry A: cả 4 đường cùng chuyển 1 hướng.  Entry B: đường đầu tiên bị phá (từ trạng thái 4 đường cùng phía).
  * SL: (1) gãy 1 trong các đường vừa bị phá khi vào lệnh (đóng nến ngược lại)
        (2) đóng cửa phá đáy/đỉnh của nến vào lệnh (nến sau nến tín hiệu)
        + bộ lọc: khoảng cách entry -> đường ST bị phá phải < MAX_SL_POINTS (5đ).
  * TP: "rr" (theo RR cố định) | "swing" (đỉnh/đáy gần nhất) | "prev_st" (đỉnh/đáy chu kỳ Supertrend trước).
  * Mỗi khung chỉ 1 lệnh, không giữ qua đêm, không vào lệnh sau 14:15, ép đóng từ 14:20.
  * MÀU: xanh = tăng / up / Long / lãi, đỏ = giảm / down / Short / lỗ (trên mọi khung và biểu đồ).
"""
import argparse
import calendar
import json
import os
import sys
import threading
import time as _time
from collections import deque
from dataclasses import replace
from datetime import timezone
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import product

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent   # thư mục gốc dự án (chứa data/, web/, out/)

# ============================== CẤU HÌNH ==============================
@dataclass
class Config:
    symbol: str = "VN30F1M"
    atr_lengths: tuple = (10, 20, 50, 100)
    factor: float = 4.0
    timeframes: tuple = (5,)                            # CHỈ khung M5 (theo yêu cầu)
    main_tf: int = 5                            # KHUNG GIAO DỊCH CHÍNH (hiện cũng là khung duy nhất)
    alert_other_tfs: bool = False               # True = vẫn gửi Telegram cho các khung tham chiếu
    max_sl_points: float = 5.0                  # bỏ lệnh nếu khoảng SL >= 5 điểm
    rr: float = 1.5                             # dùng cho tp_mode = "rr" (và fallback)
    swing_lookback: int = 40                    # số nến tìm đỉnh/đáy gần nhất
    min_tp_points: float = 1.0                  # TP gần hơn mức này thì fallback về RR
    slippage_points: float = 0.1                # mỗi chiều (backtest)
    entry_cutoff: str = "14:15"                 # không vào lệnh mới sau giờ này
    eod_exit: str = "14:20"                     # ép đóng lệnh từ giờ này
    # live
    poll_seconds: int = 15
    max_lag_minutes: int = 4                    # cảnh báo nếu dữ liệu trễ quá số phút GIAO DỊCH này
    bar_time_is_end: bool = False               # True nếu nguồn gắn nhãn nến 1m bằng giờ KẾT THÚC
    live_modes: tuple = ("A", "B")
    live_tp_mode: str = "rr"
    warmup_days: int = 90
    out_dir: str = "out"


CFG = Config()
SESSIONS = [("09:00", "11:30"), ("13:00", "14:30")]


def hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


# ============================== DỮ LIỆU ==============================
def normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hoá về index=thời gian bắt đầu nến (naive, giờ VN), cột open/high/low/close/volume."""
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "date" in df.columns and "time" in df.columns and not pd.api.types.is_numeric_dtype(df["time"]):
        ts = pd.to_datetime(df["date"].astype(str) + " " + df["time"].astype(str))
    else:
        col = next((c for c in ("datetime", "timestamp", "time", "date") if c in df.columns), None)
        if col is None and isinstance(df.index, pd.DatetimeIndex):
            ts = pd.Series(df.index, index=df.index)
        elif col is None:
            raise ValueError(f"Không tìm thấy cột thời gian trong dữ liệu (các cột: {list(df.columns)})")
        else:
            s = df[col]
            if pd.api.types.is_numeric_dtype(s):
                ts = pd.to_datetime(s, unit="s" if s.iloc[0] < 1e11 else "ms", utc=True)
            else:
                ts = pd.to_datetime(s)
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
    df.index = pd.DatetimeIndex(ts, name="time")
    if "volume" not in df.columns:
        df["volume"] = 0.0
    miss = [c for c in ("open", "high", "low", "close") if c not in df.columns]
    if miss:
        raise ValueError(f"Dữ liệu thiếu cột {miss} (các cột: {list(df.columns)})")
    df = df[["open", "high", "low", "close", "volume"]].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    if CFG.bar_time_is_end:
        df.index = df.index - timedelta(minutes=1)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    # chỉ giữ phiên liên tục (loại ATO/ATC/giờ nghỉ)
    mins = df.index.hour * 60 + df.index.minute
    keep = np.zeros(len(df), bool)
    for a, b in SESSIONS:
        keep |= (mins >= hm(a)) & (mins < hm(b))
    return df[keep]


class CSVProvider:
    def __init__(self, path):
        self.path = path

    def fetch_1m(self):
        return normalize(pd.read_csv(self.path))


class QuantVNProvider:
    """Nguồn qua thư viện quantvn. Cần API key của tài khoản QuantVN.

    Lấy key: đăng nhập https://quantvn.com -> trang tài khoản/profile -> sao chép API key.
    Cấu hình 1 trong 2 cách (không nên commit key vào git):
      * Đặt biến môi trường QUANTVN_API_KEY=... trước khi chạy bot, hoặc
      * Tạo file .env trong thư mục này với dòng QUANTVN_API_KEY=... .
    Lưu ý: nguồn này có thể TRỄ vài phút. Nếu cần realtime đúng nghĩa hãy viết provider riêng (xem CustomProvider)."""

    def __init__(self):
        key = os.getenv("QUANTVN_API_KEY")
        if not key:
            env_path = ROOT / ".env"
            if env_path.exists():
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line.startswith("QUANTVN_API_KEY="):
                        key = line.split("=", 1)[1].strip().strip("'\"")
                        break
        if not key:
            raise ValueError(
                "Thiếu QUANTVN_API_KEY. Lấy key tại https://quantvn.com (đăng nhập -> tài khoản/profile "
                "-> API key), rồi đặt biến môi trường QUANTVN_API_KEY hoặc ghi vào file .env."
            )
        import quantvn
        quantvn.client(apikey=key)

    def fetch_1m(self):
        from quantvn.vn.data import get_derivatives_hist
        raw = get_derivatives_hist(CFG.symbol, frequency="1m")
        if isinstance(raw, dict) and raw.get("error"):
            raise ValueError(f"QuantVN trả lỗi: {raw['error']}")
        return normalize(raw)


class FireAntProvider:
    """Nguồn realtime FireAnt qua SignalR GetBars — dùng token công khai của web FireAnt.

    Lấy 100 ngày để đủ nến lịch sử cho khung 1h (ATR 100 cần ~105 nến 1h).

    Token mặc định được lấy từ bundle JS công khai của fireant.vn (không cần tài khoản).
    Có thể tự cập nhật: mở https://fireant.vn -> F12/Network -> xem header Authorization
    của request tới restv2.fireant.vn, rồi ghi vào FIREANT_TOKEN=... hoặc file .env.
    """

    TOKEN = (
        "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiIsIng1dCI6IkdYdExONzViZlZQakdvNERWdjV4QkRITHpnSSJ9"
        ".eyJpc3MiOiJodHRwczovL2FjY291bnRzLmZpcmVhbnQudm4iLCJhdWQiOiJodHRwczovL2FjY291bnRzLmZpcmVhbnQudm4vcmVzb3VyY2VzIiwiZXhwIjoxODg5NjIyNTMwLCJuYmYiOjE1ODk2MjI1MzAsImNsaWVudF9pZCI6ImZpcmVhbnQudHJhZGVzdGF0aW9uIiwic2NvcGUiOlsiYWNhZGVteS1yZWFkIiwiYWNhZGVteS13cml0ZSIsImFjY291bnRzLXJlYWQiLCJhY2NvdW50cy13cml0ZSIsImJsb2ctcmVhZCIsImNvbXBhbmllcy1yZWFkIiwiZmluYW5jZS1yZWFkIiwiaW5kaXZpZHVhbHMtcmVhZCIsImludmVzdG9wZWRpYS1yZWFkIiwib3JkZXJzLXJlYWQiLCJvcmRlcnMtd3JpdGUiLCJwb3N0cy1yZWFkIiwicG9zdHMtd3JpdGUiLCJzZWFyY2giLCJzeW1ib2xzLXJlYWQiLCJ1c2VyLWRhdGEtcmVhZCIsInVzZXItZGF0YS13cml0ZSIsInVzZXJzLXJlYWQiXSwianRpIjoiMjYxYTZhYWQ2MTQ5Njk1ZmJiYzcwODM5MjM0Njc1NWQifQ"
        ".dA5-HVzWv-BRfEiAd24uNBiBxASO-PAyWeWESovZm_hj4aXMAZA1-bWNZeXt88dqogo18AwpDQ-h6gefLPdZSFrG5umC1dVWaeYvUnGm62g4XS29fj6p01dhKNNqrsu5KrhnhdnKYVv9VdmbmqDfWR8wDgglk5cJFqalzq6dJWJInFQEPmUs9BW_Zs8tQDn-i5r4tYq2U8vCdqptXoM7YgPllXaPVDeccC9QNu2Xlp9WUvoROzoQXg25lFub1IYkTrM66gJ6t9fJRZToewCt495WNEOQFa_rwLCZ1QwzvL0iYkONHS_jZ0BOhBCdW9dWSawD6iF1SIQaFROvMDH1rg"
    )
    URL = "wss://tradestation.fireant.vn/quote"

    def __init__(self, days=100):
        self.days = days
        self.token = os.getenv("FIREANT_TOKEN", "").strip() or os.getenv("FIREANT_API_TOKEN", "").strip()
        env_path = ROOT / ".env"
        if env_path.exists() and "FIREANT_TOKEN=" not in (os.getenv("FIREANT_TOKEN") or ""):
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("FIREANT_TOKEN="):
                    self.token = line.strip().split("=", 1)[1].strip().strip("'\"")
                    break

    def fetch_1m(self):
        from fireant_get_bars import fetch_bars
        token = self.token
        if not token:
            try:
                from fireant_get_token import get_token
                token = get_token()
            except Exception:
                token = self.TOKEN
        raw = fetch_bars(CFG.symbol, self.days, token=token)
        return normalize(raw)


class CustomProvider:
    """Mẫu để gắn nguồn realtime của bạn (DNSE / SSI FastConnect / entrade...).
    Chỉ cần trả về DataFrame nến 1 phút có cột time/open/high/low/close/volume, rồi bọc qua normalize().
    Gợi ý: gọi API lịch sử nến 1m của broker (nến đang chạy có thể có trong kết quả - bot tự loại nến chưa đóng)."""

    def fetch_1m(self):
        raise NotImplementedError("Hãy tự cài đặt hàm này theo API broker của bạn")


def get_provider(args):
    if getattr(args, "csv", None):
        return CSVProvider(args.csv)
    if args.source == "quantvn":
        return QuantVNProvider()
    if args.source == "fireant":
        return FireAntProvider()
    return CustomProvider()


def bucket_end(start: pd.Timestamp, tf: int) -> pd.Timestamp:
    nominal = start + timedelta(minutes=tf)
    m = start.hour * 60 + start.minute
    bound = start.normalize() + timedelta(minutes=hm("11:30") if m < hm("11:30") else hm("14:30"))
    return min(nominal, bound)


def resample(df1: pd.DataFrame, tf: int) -> pd.DataFrame:
    r = df1.resample(f"{tf}min", label="left", closed="left", origin="start_day").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna(subset=["open"])
    r["end"] = [bucket_end(t, tf) for t in r.index]
    return r


# ============================== CHỈ BÁO ==============================
def supertrend(h, l, c, period, factor):
    """SuperTrend V.1 (DieciTrader / Rajandran R) — chuyển từ Pine v2 sang Python.

        Up        = hl2 - factor*ATR(period)          # band DƯỚI
        Dn        = hl2 + factor*ATR(period)          # band TRÊN
        TrendUp   = close[1] > TrendUp[1] ? max(Up, TrendUp[1]) : Up
        TrendDown = close[1] < TrendDown[1] ? min(Dn, TrendDown[1]) : Dn
        Trend     = close > TrendDown[1] ? +1 : close < TrendUp[1] ? -1 : nz(Trend[1], +1)
        Tsl       = Trend == +1 ? TrendUp : TrendDown

    ATR ở đây là ATR Wilder của Pine `atr()` (seed SMA, sau đó Wilder smoothing).
    dir = +1 → uptrend (đường dưới giá, XANH) ; dir = -1 → downtrend (đường trên giá, ĐỎ).
    """
    n = len(c)
    # ATR Wilder (giống Pine ta.atr / atr())
    tr = np.empty(n)
    tr[0] = h[0] - l[0]
    pc = c[:-1]
    tr[1:] = np.maximum.reduce([h[1:] - l[1:], np.abs(h[1:] - pc), np.abs(l[1:] - pc)])
    atr = np.full(n, np.nan)
    if n >= period:
        atr[period - 1] = tr[:period].mean()
        for i in range(period, n):
            atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period

    st = np.full(n, np.nan)
    dr = np.full(n, 1, dtype=np.int8)     # nz(Trend[1], 1): mặc định UP từ đầu
    trend_up = trend_down = np.nan       # giữ giá trị band của nến trước (TrendUp[1]/TrendDown[1])
    prev_close = np.nan
    for i in range(n):
        if np.isnan(atr[i]):
            continue
        hl2 = (h[i] + l[i]) / 2.0
        up_band = hl2 - factor * atr[i]   # band dưới (dùng khi uptrend)
        dn_band = hl2 + factor * atr[i]   # band trên (dùng khi downtrend)

        # close[1] > TrendUp[1] ? max(Up, TrendUp[1]) : Up
        if not np.isnan(prev_close) and not np.isnan(trend_up) and prev_close > trend_up:
            trend_up = max(up_band, trend_up)
        else:
            trend_up = up_band
        # close[1] < TrendDown[1] ? min(Dn, TrendDown[1]) : Dn
        if not np.isnan(prev_close) and not np.isnan(trend_down) and prev_close < trend_down:
            trend_down = min(dn_band, trend_down)
        else:
            trend_down = dn_band

        # Trend = close > TrendDown[1] ? 1 : close < TrendUp[1] ? -1 : nz(Trend[1], 1)
        if np.isnan(prev_close) or np.isnan(trend_down) or np.isnan(trend_up):
            d = 1
        elif c[i] > trend_down:
            d = 1
        elif c[i] < trend_up:
            d = -1
        else:
            d = int(dr[i - 1]) if i > 0 else 1

        st[i] = trend_up if d == 1 else trend_down
        dr[i] = d
        prev_close = c[i]
    return st, dr


def add_indicators(bars: pd.DataFrame) -> pd.DataFrame:
    h, l, c = bars["high"].values, bars["low"].values, bars["close"].values
    for k, p in enumerate(CFG.atr_lengths):
        st, dr = supertrend(h, l, c, p, CFG.factor)
        bars[f"st{k}"] = st
        bars[f"dr{k}"] = dr
    return bars


# ============================== CHIẾN LƯỢC ==============================
@dataclass
class Position:
    side: int                      # +1 long, -1 short
    entry: float
    entry_i: int
    entry_time: pd.Timestamp
    flipped: list                  # các đường ST bị phá khi vào lệnh
    sl_ref: float                  # giá của đường ST bị phá (gần giá nhất) tại tín hiệu
    ref_low: float
    ref_high: float
    tp: float


class Strategy:
    """Một máy trạng thái cho 1 khung giờ + 1 mode + 1 kiểu TP. Dùng chung cho backtest và live."""

    def __init__(self, tf, mode="A", tp_mode="rr", cfg=CFG, label=""):
        self.tf, self.mode, self.tp_mode, self.cfg = tf, mode, tp_mode, cfg
        self.label = label or f"{cfg.symbol} {tf}m"
        self.pos = None
        self.pending_entry = None   # dict
        self.pending_exit = None    # reason
        self.trades = []
        self.skipped = 0
        self.cutoff = hm(cfg.entry_cutoff)
        self.eod = hm(cfg.eod_exit)

    # ---------- helpers ----------
    def _close_trade(self, bars, i, price, reason):
        p = self.pos
        slip = self.cfg.slippage_points * 2
        pnl = p.side * (price - p.entry) - slip
        self.trades.append(dict(
            tf=self.tf, mode=self.mode, tp_mode=self.tp_mode, side="LONG" if p.side > 0 else "SHORT",
            entry_time=p.entry_time, entry=p.entry, exit_time=bars.index[i], exit=price,
            reason=reason, points=pnl))
        self.pos = None
        return dict(type="CLOSED", side=p.side, price=price, reason=reason, points=pnl, time=bars.index[i])

    def _signal(self, bars, i):
        """Trả về (side, flipped_idx) hoặc None."""
        n = len(self.cfg.atr_lengths)
        dr_now = np.array([bars[f"dr{k}"].iat[i] for k in range(n)])
        dr_prev = np.array([bars[f"dr{k}"].iat[i - 1] for k in range(n)])
        st_now = np.array([bars[f"st{k}"].iat[i] for k in range(n)])
        if np.isnan(st_now).any() or np.isnan([bars[f"st{k}"].iat[i - 1] for k in range(n)]).any():
            return None
        # FireAnt/Pine convention now: dr = +1 uptrend (green), -1 downtrend (red)
        up_now, up_prev = dr_now == 1, dr_prev == 1
        dn_now, dn_prev = ~up_now, ~up_prev
        side = 0
        if self.mode == "A":
            if up_now.all() and not up_prev.all():
                side = 1
            elif dn_now.all() and not dn_prev.all():
                side = -1
        else:  # B: đường đầu tiên bị phá, trước đó cả 4 đường cùng phía
            if up_now.any() and not up_prev.any():
                side = 1
            elif dn_now.any() and not dn_prev.any():
                side = -1
        if side == 0:
            return None
        flipped = [k for k in range(n) if dr_now[k] != dr_prev[k] and ((dr_now[k] == 1) == (side == 1))]
        if not flipped:
            return None
        return side, flipped, st_now

    def _tp_level(self, bars, i, side, flipped, entry_est):
        """Mức TP theo swing / chu kỳ ST trước; None -> dùng RR."""
        hi, lo = bars["high"].values, bars["low"].values
        if self.tp_mode == "swing":
            a = max(0, i - self.cfg.swing_lookback)
            lvl = hi[a:i + 1].max() if side > 0 else lo[a:i + 1].min()
        elif self.tp_mode == "prev_st":
            col = bars[f"dr{flipped[0]}"].values[:i + 1]
            # đầu chu kỳ ST trước = lần đảo chiều thứ 2 tính ngược từ i
            changes = np.where(col[1:] != col[:-1])[0] + 1
            if len(changes) < 2:
                return None
            start = changes[-2]
            lvl = hi[start:i + 1].max() if side > 0 else lo[start:i + 1].min()
        else:
            return None
        if side * (lvl - entry_est) < self.cfg.min_tp_points:
            return None
        return float(lvl)

    # ---------- xử lý 1 nến đã đóng ----------
    def on_bar(self, bars: pd.DataFrame, i: int):
        ev = []
        if i < 1:
            return ev
        t_end = bars["end"].iat[i]
        t_min = t_end.hour * 60 + t_end.minute
        o, h, l, c = (bars[x].iat[i] for x in ("open", "high", "low", "close"))
        cfg = self.cfg

        # (0) qua ngày mới mà còn lệnh -> thoát ở giá mở
        if self.pos is not None and bars.index[i].date() != self.pos.entry_time.date():
            ev.append(self._close_trade(bars, i, o, "OVERNIGHT"))
        # (1) khớp lệnh thoát chờ sẵn ở giá mở nến này
        if self.pending_exit and self.pos is not None:
            ev.append(self._close_trade(bars, i, o, self.pending_exit))
        self.pending_exit = None
        # (2) khớp lệnh vào chờ sẵn ở giá mở nến này
        pe, self.pending_entry = self.pending_entry, None
        if pe is not None and self.pos is None and bars.index[i].date() == pe["date"]:
            side, entry = pe["side"], o
            risk = max(abs(entry - pe["sl_ref"]), 0.5)
            tp = pe["tp"]
            if tp is None or side * (tp - entry) < cfg.min_tp_points:
                tp = entry + side * cfg.rr * risk
            self.pos = Position(side, entry, i, bars.index[i], pe["flipped"], pe["sl_ref"], l, h, tp)
            ev.append(dict(type="FILLED", side=side, price=entry, sl_st=pe["sl_ref"], tp=tp,
                           time=bars.index[i]))
        # (3) kiểm tra thoát lệnh theo giá đóng
        exited_now = False
        p = self.pos
        if p is not None:
            side = p.side
            reason = None
            if any(bars[f"dr{k}"].iat[i] == (-1 if side > 0 else 1) for k in p.flipped):
                reason = "SL_ST"
            elif i > p.entry_i and ((c < p.ref_low) if side > 0 else (c > p.ref_high)):
                reason = "SL_CANDLE"
            elif (c >= p.tp) if side > 0 else (c <= p.tp):
                reason = "TP"
            if t_min >= self.eod:
                ev.append(self._close_trade(bars, i, c, "EOD"))
                exited_now = True
            elif reason:
                self.pending_exit = reason
                exited_now = True
                ev.append(dict(type="EXIT_SIGNAL", side=side, reason=reason, price=c, time=bars.index[i]))
        # (4) tìm tín hiệu vào lệnh mới
        if self.pos is None and self.pending_entry is None and not exited_now and t_min < self.cutoff:
            sg = self._signal(bars, i)
            if sg:
                side, flipped, st_now = sg
                sl_ref = max(st_now[flipped]) if side > 0 else min(st_now[flipped])
                dist = abs(c - sl_ref)
                if dist >= cfg.max_sl_points:
                    self.skipped += 1
                    ev.append(dict(type="SKIPPED", side=side, price=c, dist=dist, time=bars.index[i]))
                else:
                    tp = self._tp_level(bars, i, side, flipped, c)
                    self.pending_entry = dict(side=side, flipped=flipped, sl_ref=float(sl_ref), tp=tp,
                                              date=bars.index[i].date())
                    ev.append(dict(type="ENTRY_SIGNAL", side=side, price=c, sl_st=float(sl_ref), tp=tp,
                                   dist=dist, time=bars.index[i]))
        return ev


# ============================== BACKTEST ==============================
def stats(trades: pd.DataFrame, skipped=0):
    if trades.empty:
        return dict(trades=0, skipped=skipped)
    pts = trades["points"]
    eq = pts.cumsum()
    gp, gl = pts[pts > 0].sum(), -pts[pts < 0].sum()
    return dict(trades=len(pts), skipped=skipped, winrate=round((pts > 0).mean() * 100, 1),
                total_pts=round(pts.sum(), 1), avg_pts=round(pts.mean(), 2),
                pf=round(gp / gl, 2) if gl > 0 else np.inf,
                max_dd=round((eq.cummax() - eq).max(), 1))


def backtest_core(df1, cfg, tfs, modes=("A", "B"), tp_modes=("rr", "swing", "prev_st"), progress=None):
    rows, trades_by = [], {}
    total, done = len(tfs) * len(modes) * len(tp_modes), 0
    for tf in tfs:
        bars = add_indicators(resample(df1, tf))
        warm = max(cfg.atr_lengths) + 5
        for mode, tpm in product(modes, tp_modes):
            s = Strategy(tf, mode, tpm, cfg=cfg)
            for i in range(warm, len(bars)):
                s.on_bar(bars, i)
            tr = pd.DataFrame(s.trades)
            key = f"{tf}|{mode}|{tpm}"
            rows.append(dict(key=key, tf=tf, mode=mode, tp=tpm, **stats(tr, s.skipped)))
            trades_by[key] = tr
            done += 1
            if progress:
                progress(done, total)
    return rows, trades_by


def run_backtest(df1, tfs, modes=("A", "B"), tp_modes=("rr", "swing", "prev_st")):
    os.makedirs(CFG.out_dir, exist_ok=True)
    rows, tb = backtest_core(df1, CFG, tfs, modes, tp_modes)
    res = pd.DataFrame(rows).drop(columns="key")
    res["tf"] = res["tf"].astype(str) + "m"
    pd.set_option("display.width", 200)
    print(res.to_string(index=False))
    all_tr = [t for t in tb.values() if not t.empty]
    if all_tr:
        path = os.path.join(CFG.out_dir, "backtest_trades.csv")
        pd.concat(all_tr).to_csv(path, index=False)
        print(f"\nĐã lưu danh sách lệnh: {path}")
    res.to_csv(os.path.join(CFG.out_dir, "backtest_summary.csv"), index=False)


# ---- backtest chạy từ giao diện web ----
BT = {"status": "idle", "error": None, "progress": 0, "rows": [], "curves": {}, "trades": {}, "params": {}, "info": {}}
BT_LOCK = threading.Lock()


def _clean(v):
    if isinstance(v, (float, np.floating)):
        return None if not np.isfinite(v) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def _bt_worker(params):
    try:
        cfg = replace(CFG, max_sl_points=params["max_sl"], rr=params["rr"], slippage_points=params["slip"])
        # Backtest luôn dùng bộ lịch sử đã duyệt 2018-2023, không phụ thuộc nguồn realtime.
        hist = ROOT / "data" / "vn30f1m_1m_quantvn_2018-2023.csv"
        df1 = normalize(pd.read_csv(hist))
        if params["days"] > 0:
            df1 = df1[df1.index >= df1.index[-1] - timedelta(days=params["days"])]
        if len(df1) < 500:
            raise ValueError(f"Dữ liệu quá ít ({len(df1)} nến 1 phút), cần nhiều hơn để backtest")

        def prog(d, t):
            with BT_LOCK:
                BT["progress"] = round(d / t * 100)

        rows, tb = backtest_core(df1, cfg, params["tfs"], progress=prog)
        curves, trades = {}, {}
        for k, tr in tb.items():
            curves[k] = [round(float(x), 2) for x in tr["points"].cumsum()] if not tr.empty else []
            trades[k] = [] if tr.empty else [
                dict(entry_time=r.entry_time.strftime("%d/%m %H:%M"), exit_time=r.exit_time.strftime("%d/%m %H:%M"),
                     side=r.side, entry=round(r.entry, 1), exit=round(r.exit, 1), reason=r.reason,
                     points=round(r.points, 2)) for r in tr.tail(80).itertuples()]
        rows = [{k: _clean(v) for k, v in r.items()} for r in rows]
        with BT_LOCK:
            BT.update(status="done", error=None, progress=100, rows=rows, curves=curves, trades=trades,
                      info=dict(bars_1m=len(df1), first=df1.index[0].strftime("%d/%m/%Y"),
                                last=df1.index[-1].strftime("%d/%m/%Y"),
                                finished=datetime.now().strftime("%H:%M:%S")))
    except Exception as ex:
        with BT_LOCK:
            BT.update(status="error", error=repr(ex))


def bt_start(query):
    q = {k: v[0] for k, v in parse_qs(query).items()}

    def num(name, default, lo, hi):
        try:
            return min(max(float(q.get(name, default)), lo), hi)
        except ValueError:
            return default

    tfs = [int(x) for x in q.get("tfs", "").split(",") if x.strip().isdigit() and int(x) in set(CFG.timeframes) | {3, 5, 15, 60}]
    params = dict(tfs=tfs or [CFG.main_tf], max_sl=num("max_sl", CFG.max_sl_points, 0.5, 100),
                  rr=num("rr", CFG.rr, 0.2, 10), slip=num("slip", CFG.slippage_points, 0, 5),
                  days=int(num("days", 0, 0, 3650)))
    with BT_LOCK:
        if BT["status"] == "running":
            return
        BT.update(status="running", error=None, progress=0, params=params)
    threading.Thread(target=_bt_worker, args=(params,), daemon=True).start()


def bt_json():
    with BT_LOCK:
        return safe_json(BT)


# ============================== LIVE ==============================
def telegram(msg):
    print(msg, flush=True)
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return
    try:
        import requests
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": msg}, timeout=10)
    except Exception as e:  # không để lỗi mạng làm chết bot
        print("Telegram lỗi:", e)


def fmt_event(s: Strategy, e):
    tag = f"[{s.label}{' ★' if s.tf == CFG.main_tf else ''} | mode {s.mode} | TP {s.tp_mode}]"
    side = "LONG" if e.get("side", 0) > 0 else "SHORT"
    t = e["time"].strftime("%d/%m %H:%M")
    if e["type"] == "ENTRY_SIGNAL":
        tp = f"{e['tp']:.1f}" if e["tp"] else f"RR {CFG.rr}"
        return (f"🔔 {tag}\nTÍN HIỆU {side} (nến đóng {t})\nGiá đóng: {e['price']:.1f}\n"
                f"Đường ST bị phá: {e['sl_st']:.1f} (cách {e['dist']:.1f}đ)\nTP dự kiến: {tp}\n"
                f"👉 Vào ở GIÁ MỞ nến kế tiếp")
    if e["type"] == "FILLED":
        return (f"✅ {tag}\nĐã vào {side} @ {e['price']:.1f} ({t})\nSL: đóng nến phá đường ST {e['sl_st']:.1f} "
                f"hoặc phá {'đáy' if e['side'] > 0 else 'đỉnh'} nến vào lệnh\nTP: {e['tp']:.1f}")
    if e["type"] == "EXIT_SIGNAL":
        return (f"⚠️ {tag}\nTÍN HIỆU THOÁT {side}: {e['reason']} (nến đóng {t}, giá {e['price']:.1f})\n"
                f"👉 Thoát ở GIÁ MỞ nến kế tiếp")
    if e["type"] == "CLOSED":
        return f"🏁 {tag}\nĐã thoát {side} @ {e['price']:.1f} - {e['reason']} - {e['points']:+.1f}đ"
    if e["type"] == "SKIPPED":
        return f"⏭ {tag}\nBỏ qua tín hiệu {side} ({t}): SL cách {e['dist']:.1f}đ ≥ {CFG.max_sl_points}đ"
    return str(e)


def in_session(now: datetime):
    m = now.hour * 60 + now.minute
    return any(hm(a) <= m <= hm(b) + 2 for a, b in SESSIONS)



# ============================== GIAO DIỆN WEB (dashboard) ==============================
STATE = {"lock": threading.Lock(), "tf": {}, "events": deque(maxlen=200), "meta": {}}


def _ts(t):  # hiển thị giờ VN trên chart (lightweight-charts coi là UTC)
    return calendar.timegm(t.timetuple())


def snapshot_tf(tf, bars, strategies):
    n = len(CFG.atr_lengths)
    tail = bars  # toàn bộ lịch sử đã nạp (giữ nguyên trục thời gian thật, không làm giả gap)
    candles = [dict(time=_ts(t), open=r.open, high=r.high, low=r.low, close=r.close) for t, r in tail.iterrows()]
    lines = []
    for k in range(n):
        pts = []
        for t, v, d in zip(tail.index, tail[f"st{k}"].values, tail[f"dr{k}"].values):
            if not np.isnan(v):
                # FireAnt/TradingView: màu theo HƯỚNG của đường (dr), không theo vị trí so với giá.
                pts.append(dict(time=_ts(t), value=float(v), dir=int(d)))
        lines.append(pts)
    last = bars.iloc[-1]
    cur = [dict(length=CFG.atr_lengths[k], value=None if np.isnan(last[f"st{k}"]) else float(last[f"st{k}"]),
                dir=int(last[f"dr{k}"])) for k in range(n)]
    modes = {}
    for (f, mode), s in strategies.items():
        if f != tf:
            continue
        pos = None
        if s.pos is not None:
            pos = dict(side=s.pos.side, entry=s.pos.entry, tp=s.pos.tp, sl_st=s.pos.sl_ref,
                       ref=s.pos.ref_low if s.pos.side > 0 else s.pos.ref_high,
                       since=s.pos.entry_time.strftime("%H:%M"))
        modes[mode] = dict(pos=pos, pending_entry=None if not s.pending_entry else
                           ("LONG" if s.pending_entry["side"] > 0 else "SHORT"),
                           pending_exit=s.pending_exit, skipped=s.skipped)
    return dict(tf=tf, bar_time=bars.index[-1].strftime("%d/%m %H:%M"), close=float(last["close"]),
                prev_close=float(bars["close"].iat[-2]), candles=candles, lines=lines, current=cur, modes=modes)


def safe_json(obj):
    """json.dumps nhưng NaN/Infinity -> null để trình duyệt luôn đọc được."""
    raw = json.dumps(obj, default=str, ensure_ascii=False)
    if "NaN" in raw or "Infinity" in raw:
        raw = json.dumps(json.loads(raw, parse_constant=lambda c: None), ensure_ascii=False)
    return raw.encode("utf-8")


def dashboard_json():
    with STATE["lock"]:
        trades = []
        for s in STATE.get("strategies", {}).values():
            for t in s.trades:
                trades.append(dict(tf=t["tf"], mode=t["mode"], side=t["side"], entry=t["entry"], exit=t["exit"],
                                   reason=t["reason"], points=t["points"],
                                   entry_time=t["entry_time"].strftime("%d/%m %H:%M"),
                                   exit_time=t["exit_time"].strftime("%d/%m %H:%M"),
                                   sort=t["exit_time"].isoformat()))
        trades.sort(key=lambda x: x["sort"], reverse=True)
        out = dict(meta=STATE["meta"], tf=STATE["tf"], events=list(STATE["events"])[::-1],
                   trades=trades[:100], config=dict(
                       symbol=CFG.symbol, factor=CFG.factor, atr=list(CFG.atr_lengths), max_sl=CFG.max_sl_points,
                       rr=CFG.rr, max_lag=CFG.max_lag_minutes, main_tf=CFG.main_tf, alert_all=CFG.alert_other_tfs,
                       tp_mode=STATE.get("tp_mode"), modes=list(CFG.live_modes), timeframes=list(CFG.timeframes)))
        return safe_json(out)


# Giao diện web được nhúng sẵn trong file này (không cần file HTML riêng)
DASHBOARD_HTML = r'''<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bảng Supertrend VN30F1M</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet">
<script src="/chartlib.js?v=20261130c"></script>
<style>
:root{
  --bg:#e9edf1; --panel:#ffffff; --ink:#13202b; --muted:#5d6b78; --line:#d3dae1;
  --up:#087f52; --up-bg:#e1f3ea; --down:#cc2f27; --down-bg:#fbe6e4; --wait:#a8690b; --wait-bg:#fbefd8;
  --accent:#1f4e79; --chart-grid:#edf0f3;
  color-scheme:light;
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#10171e; --panel:#18222c; --ink:#e6edf3; --muted:#92a1af; --line:#2b3947;
    --up:#34c48a; --up-bg:#143629; --down:#ff6b62; --down-bg:#3d1c1a; --wait:#e8ac4f; --wait-bg:#3a2d12;
    --accent:#7db4e6; --chart-grid:#202c37;
    color-scheme:dark;
  }
}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0;font-family:"Be Vietnam Pro",system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);
  background:var(--bg);font-size:14px;line-height:1.45;font-variant-numeric:tabular-nums}
button{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{max-width:1320px;margin:0 auto;padding:18px 20px 40px}

/* đầu trang */
.top{display:flex;flex-wrap:wrap;align-items:flex-end;gap:14px 36px;padding-bottom:16px;border-bottom:2px solid var(--ink)}
.sym{font-size:15px;font-weight:600;color:var(--muted)}
.price{font-size:46px;font-weight:700;letter-spacing:-.02em;line-height:1}
.chg{font-size:18px;font-weight:600;margin-left:10px}
.up{color:var(--up)} .down{color:var(--down)}
.status{display:flex;flex-wrap:wrap;gap:8px 22px;margin-left:auto;color:var(--muted);font-size:13px}
.status b{color:var(--ink);font-weight:600}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--muted);margin-right:6px}
.dot.ok{background:var(--up)} .dot.error{background:var(--down)} .dot.starting{background:var(--wait)}
.banner{margin-top:14px;padding:12px 14px;background:var(--down-bg);color:var(--down);border-left:4px solid var(--down);font-weight:500}
.banner small{display:block;color:var(--ink);font-weight:400;margin-top:2px;word-break:break-word}
.banner.info{background:var(--wait-bg);color:var(--wait);border-color:var(--wait)}

/* thẻ khung giờ */
.tfs{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:16px}
.tf{all:unset;display:block;cursor:pointer;background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:12px 14px 12px}
.tf:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.tf[aria-pressed="true"]{border-color:var(--ink);box-shadow:inset 0 0 0 1px var(--ink)}
.tf-head{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.tf-name{font-size:20px;font-weight:700}
.main-tag{margin-left:8px;font-size:12px;font-weight:600;padding:1px 7px;border-radius:3px;background:var(--ink);color:var(--panel);vertical-align:3px}
.ref-tag{margin-left:8px;font-size:12px;font-weight:400;color:var(--muted);vertical-align:2px}
.tf.ref{opacity:.82}
.tf-verdict{font-size:13px;font-weight:600;padding:2px 8px;border-radius:3px}
.tf-verdict.up{background:var(--up-bg)} .tf-verdict.down{background:var(--down-bg)}
.tf-verdict.mix{background:var(--bg);color:var(--muted)}
.tf-sub{color:var(--muted);font-size:12.5px;margin-top:1px}
.st-ladder{display:grid;gap:3px;margin:8px 0 4px}
.st-row{display:grid;grid-template-columns:54px 1fr auto 14px;gap:6px;align-items:baseline;padding:3px 7px;border-left:3px solid var(--muted);background:var(--bg);border-radius:3px;font-size:12.5px;font-variant-numeric:tabular-nums}
.st-row.up{border-left-color:var(--up);color:var(--up)} .st-row.down{border-left-color:var(--down);color:var(--down)}
.st-k{color:var(--muted);font-weight:600} .st-v{font-weight:700} .st-d{color:var(--muted);font-size:11.5px} .st-ar{text-align:right}
.modes{border-top:1px solid var(--line);margin-top:6px;padding-top:6px;display:grid;gap:4px}
.mode{display:flex;gap:6px;align-items:baseline;font-size:12.5px}
.mode .m{flex:none;width:134px;color:var(--muted)}   /* cố định để Mode A/B thẳng cột */
.mode .strat{flex:none;color:var(--muted);font-size:11.5px}
.mode .body{flex:1}
.bang{display:inline-flex;align-items:center;justify-content:center;flex:none;
  width:16px;height:16px;border-radius:50%;background:var(--wait);color:#fff;
  font-size:12px;font-weight:800;line-height:1;margin-right:5px;
  box-shadow:0 0 0 0 rgba(168,105,11,.55);animation:bang-pulse 1.6s ease-out infinite}
@keyframes bang-pulse{
  0%{box-shadow:0 0 0 0 rgba(168,105,11,.55);transform:scale(1)}
  70%{box-shadow:0 0 0 6px rgba(168,105,11,0);transform:scale(1.08)}
  100%{box-shadow:0 0 0 0 rgba(168,105,11,0);transform:scale(1)}
}
@media (prefers-reduced-motion:reduce){.bang{animation:none}}
.tag{padding:0 6px;border-radius:3px;font-weight:600;font-size:12.5px}
.tag.long{background:var(--up-bg);color:var(--up)} .tag.short{background:var(--down-bg);color:var(--down)}
.tag.wait{background:var(--wait-bg);color:var(--wait)}
.idle{color:var(--muted)}

/* chart + nhật ký */
.main{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:12px;margin-top:12px;align-items:start}
@media(max-width:980px){.main{grid-template-columns:minmax(0,1fr)}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:6px}
.card h2{margin:0;padding:12px 14px;font-size:15px;font-weight:700;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.card h2 span{font-weight:400;color:var(--muted);font-size:12.5px}
#chart{height:430px}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;padding:8px 14px;border-top:1px solid var(--line);color:var(--muted);font-size:12.5px}
.legend i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle;background:#0b7a0b}
.log{max-height:476px;overflow:auto}
.ev{padding:9px 14px;border-bottom:1px solid var(--line)}
.ev:last-child{border-bottom:0}
.ev-h{display:flex;justify-content:space-between;gap:8px;font-weight:600}
.ev-h time{font-weight:400;color:var(--muted);font-size:12px}
.ev pre{margin:3px 0 0;font:inherit;font-size:12.5px;color:var(--muted);white-space:pre-wrap}
.empty{padding:22px 14px;color:var(--muted)}

/* bảng lệnh */
.sumline{display:flex;flex-wrap:wrap;gap:6px 26px;padding:10px 14px;border-bottom:1px solid var(--line)}
.sumline div{color:var(--muted);font-size:12.5px} .sumline b{display:block;color:var(--ink);font-size:18px}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:8px 14px;text-align:left;white-space:nowrap;border-bottom:1px solid var(--line)}
th{font-weight:600;color:var(--muted);font-size:12.5px}
td.r,th.r{text-align:right}
tr:last-child td{border-bottom:0}

/* backtest */
.bt-form{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:flex-end;padding:12px 14px;border-bottom:1px solid var(--line)}
.bt-form label{display:flex;flex-direction:column;gap:3px;font-size:12.5px;color:var(--muted)}
.bt-form input[type=number]{width:96px;padding:6px 8px;border:1px solid var(--line);border-radius:4px;background:var(--bg);color:var(--ink);font:inherit}
.bt-form .chk{flex-direction:row;align-items:center;gap:5px;color:var(--ink);font-size:13.5px}
.bt-form fieldset{border:0;margin:0;padding:0;display:flex;gap:12px;align-items:center}
.bt-form legend{float:left;margin-right:10px;font-size:12.5px;color:var(--muted)}
.btn{padding:8px 18px;border:0;border-radius:4px;background:var(--ink);color:var(--panel);font-weight:600;cursor:pointer}
.btn:disabled{opacity:.5;cursor:wait}
.bar{height:4px;background:var(--line)} .bar i{display:block;height:100%;background:var(--accent);transition:width .3s}
.bt-note{padding:10px 14px;color:var(--muted);font-size:12.5px}
tr.pick{cursor:pointer} tr.pick:hover td{background:var(--bg)} tr.pick[aria-selected="true"] td{background:var(--bg);font-weight:600}
.eq{padding:10px 14px 4px} .eq svg{width:100%;height:170px;display:block}
.eq text{font-family:inherit;font-size:11px;fill:var(--muted)}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <div class="sym" id="sym">VN30F1M</div>
      <div><span class="price" id="price">–</span><span class="chg" id="chg"></span></div>
    </div>
    <div class="status" id="status"></div>
    <button class="btn" id="notifBtn" style="margin-left:auto;white-space:nowrap" title="Bật thông báo khi có tín hiệu mới">🔔 Bật thông báo</button>
  </header>
  <div id="notice"></div>

  <section class="tfs" id="tfs" aria-label="Trạng thái theo khung giờ"></section>

  <section class="main">
    <div class="card">
      <h2><span style="color:var(--ink);font-weight:700;font-size:15px" id="chartTitle">Biểu đồ</span><span id="chartSub"></span></h2>
      <div id="chart" role="img" aria-label="Biểu đồ nến và 4 đường Supertrend"></div>
      <div class="legend" id="legend"></div>
    </div>
    <div class="card">
      <h2>Nhật ký tín hiệu <span id="evCount"></span></h2>
      <div class="log" id="log"></div>
    </div>
  </section>

  <section class="card" style="margin-top:12px" id="btcard">
    <h2>Backtest <span id="btInfo">chạy trên dữ liệu 1 phút của nguồn đang dùng</span></h2>
    <div class="bt-form">
      <fieldset><legend>Khung</legend>
        <label class="chk"><input class="btTf" type="checkbox" value="3">3m</label>
        <label class="chk"><input class="btTf" type="checkbox" value="5" checked>5m</label>
        <label class="chk"><input class="btTf" type="checkbox" value="15">15m</label>
        <label class="chk"><input class="btTf" type="checkbox" value="60">1h</label>
      </fieldset>
      <label>SL tối đa (điểm)<input id="btSl" type="number" step="0.5" min="0.5" value="5"></label>
      <label>RR cho TP<input id="btRr" type="number" step="0.1" min="0.2" value="1.5"></label>
      <label>Trượt giá/chiều<input id="btSlip" type="number" step="0.1" min="0" value="0.1"></label>
      <label>Số ngày gần nhất (0 = tất cả)<input id="btDays" type="number" step="1" min="0" value="0"></label>
      <button class="btn" id="btGo">Chạy backtest</button>
    </div>
    <div class="bar" id="btBar" hidden><i style="width:0"></i></div>
    <div id="btMsg"></div>
    <div class="scroll" id="btTableWrap" hidden><table>
      <thead><tr><th>Khung</th><th>Chế độ</th><th>Kiểu TP</th><th class="r">Số lệnh</th><th class="r">Bỏ qua</th><th class="r">Thắng</th><th class="r">Tổng điểm</th><th class="r">TB/lệnh</th><th class="r">PF</th><th class="r">Sụt vốn tối đa</th></tr></thead>
      <tbody id="btRows"></tbody>
    </table></div>
    <div class="eq" id="btEq" hidden></div>
    <div class="scroll" id="btTrWrap" hidden><table>
      <thead><tr><th>Vào</th><th>Ra</th><th>Hướng</th><th class="r">Giá vào</th><th class="r">Giá ra</th><th>Lý do</th><th class="r">Điểm</th></tr></thead>
      <tbody id="btTrades"></tbody>
    </table></div>
  </section>

  <section class="card" style="margin-top:12px">
    <h2>Lệnh đã đóng <span>tính theo điểm, đã trừ trượt giá</span></h2>
    <div class="sumline" id="sum"></div>
    <div class="scroll"><table>
      <thead><tr><th>Đóng lúc</th><th>Khung</th><th>Chế độ</th><th>Hướng</th><th class="r">Giá vào</th><th class="r">Giá ra</th><th>Lý do</th><th class="r">Điểm</th></tr></thead>
      <tbody id="trades"></tbody>
    </table></div>
  </section>
</div>

<script>
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = (v, d=1) => v == null ? "–" : Number(v).toLocaleString("en-US", {minimumFractionDigits:d, maximumFractionDigits:d});
const tfName = tf => Number(tf) === 60 ? "1 giờ" : tf + " phút";
const REASON = {SL_ST:"Gãy đường Supertrend", SL_CANDLE:"Gãy nến vào lệnh", TP:"Chốt lời", EOD:"Hết phiên", OVERNIGHT:"Qua ngày"};
const EVNAME = {ENTRY_SIGNAL:"Tín hiệu vào lệnh", FILLED:"Đã vào lệnh", EXIT_SIGNAL:"Tín hiệu thoát", CLOSED:"Đã thoát lệnh", SKIPPED:"Bỏ qua tín hiệu"};

let state = null, selected = null, lastSig = "", chart, candle, lineSeries = [], priceLines = [];
let lastOkAt = 0;
const tfKeys = () => {
  const configured = (state.config.timeframes || []).map(String);
  const avail = configured.filter(k => state.tf[k]);
  return avail.length ? avail : Object.keys(state.tf).sort((a, b) => a - b);
};

/* ---------- biểu đồ ---------- */
function css(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); }
function initChart(){
  if (chart || typeof LightweightCharts === "undefined") return;
  chart = LightweightCharts.createChart($("chart"), {
    autoSize:true,
    layout:{background:{type:"solid", color:css("--panel")}, textColor:css("--muted"), fontFamily:"Be Vietnam Pro, system-ui, sans-serif"},
    grid:{vertLines:{color:css("--chart-grid")}, horzLines:{color:css("--chart-grid")}},
    rightPriceScale:{borderColor:css("--line")},
    timeScale:{borderColor:css("--line"), timeVisible:true, secondsVisible:false},
    crosshair:{mode:0}
  });
  candle = chart.addCandlestickSeries({upColor:css("--up"), downColor:css("--down"), borderVisible:false,
    wickUpColor:css("--up"), wickDownColor:css("--down")});
  // lineSeries được tạo theo từng ĐOẠN xu hướng trong drawChart() (xem setSupertrendLines).
}
const ST_UP = "#0b7a0b", ST_DN = "#8b1111";   // xanh sẫm / đỏ sẫm giống FireAnt
/* Vẽ mỗi đoạn xu hướng bằng một LineSeries riêng => ngắt hẳn tại nến đảo chiều.
   light-charts nối các điểm liên tiếp, nên dùng nhiều series là cách duy nhất
   để không có đoạn thẳng đứng giữa mức cũ và mức mới. */
function setSupertrendLines(t){
  lineSeries.forEach(s => chart.removeSeries(s));
  lineSeries = [];
  t.lines.forEach(pts => {
    if (!pts.length) return;
    let seg = [];
    let dir = null;
    const flush = () => {
      if (!seg.length) return;
      lineSeries.push(chart.addLineSeries({lineWidth:3, color: dir > 0 ? ST_UP : ST_DN,
        priceLineVisible:false, lastValueVisible:false, crosshairMarkerVisible:false}));
      lineSeries[lineSeries.length - 1].setData(seg);
      seg = [];
    };
    for (const p of pts){
      if (p.value == null) continue;             // phòng trường hợp có điểm rỗng
      if (dir !== null && p.dir !== dir){        // đảo chiều: chốt đoạn cũ, mở đoạn mới (không nối)
        flush();
      }
      dir = p.dir;
      seg.push({time:p.time, value:p.value});
    }
    flush();
  });
}
function drawChart(){
  const t = state.tf[selected];
  if (!t) return;
  if (!chart){
    $("chart").innerHTML = '<div class="empty">Không tải được thư viện biểu đồ (cần internet để tải lightweight-charts). Các thẻ khung giờ bên trên vẫn hoạt động.</div>';
    return;
  }
  const sig = selected + "|" + t.bar_time + "|" + t.close + "|" + JSON.stringify(t.modes);
  if (sig === lastSig) return;
  const firstDraw = lastSig === "" || !lastSig.startsWith(selected + "|");
  lastSig = sig;
  const range = firstDraw ? null : chart.timeScale().getVisibleLogicalRange();
  candle.setData(t.candles);
  const up = css("--up"), dn = css("--down");
  setSupertrendLines(t);
  priceLines.forEach(l => candle.removePriceLine(l)); priceLines = [];
  Object.entries(t.modes).forEach(([m, md]) => {
    if (!md.pos) return;
    const s = md.pos.side > 0 ? "Long" : "Short";
    priceLines.push(candle.createPriceLine({price:md.pos.entry, color:css("--accent"), lineWidth:1, lineStyle:0, axisLabelVisible:true, title:`${m} ${s}`}));
    if (md.pos.tp) priceLines.push(candle.createPriceLine({price:md.pos.tp, color:up, lineWidth:1, lineStyle:2, axisLabelVisible:true, title:`${m} TP`}));
    priceLines.push(candle.createPriceLine({price:md.pos.sl_st, color:dn, lineWidth:1, lineStyle:2, axisLabelVisible:true, title:`${m} SL`}));
  });
  if (range) chart.timeScale().setVisibleLogicalRange(range); else chart.timeScale().fitContent();
  $("chartTitle").textContent = `VN30F1M · ${tfName(selected)}`;
  $("chartSub").textContent = `Nến đóng gần nhất ${t.bar_time}`;
}

/* ---------- thang Supertrend (4 dòng rõ ràng) ---------- */
function ladder(t){
  const cur = t.current.filter(c => c.value != null);
  if (!cur.length) return "";
  const rows = cur.slice().sort((a,b) => a.length - b.length).map(c => {
    const dy = c.value - t.close;
  const isUp = c.dir > 0;
  const pos = Math.abs(dy) < 0.05 ? "tại giá" : (dy > 0 ? "trên giá" : "dưới giá");
  const dir = isUp ? "Tăng" : "Giảm";
  return `<div class="st-row ${isUp?"up":"down"}"><span class="st-k">ATR ${c.length}</span>` +
    `<span class="st-v">${fmt(c.value)}</span><span class="st-d">${dir} · ${pos}</span>` +
    `<span class="st-ar">${isUp?"▲":"▼"}</span></div>`;
  }).join("");
  return `<div class="st-ladder">${rows}</div>`;
}

function verdict(t){
  const u = t.current.filter(c => c.dir > 0).length, n = t.current.length;
  if (u === n) return ['up', `Tăng ${n}/${n}`];
  if (u === 0) return ['down', `Giảm ${n}/${n}`];
  return ['mix', `${u} tăng · ${n-u} giảm`];
}

function modeLine(m, md){
  const strat = m === "A" ? `<span class="strat" title="Entry: cả 4 đường cùng đổi hướng"><span class="bang">!</span>Cả 4 đường đổi hướng</span>`
                          : `<span class="strat" title="Entry: chạm đường gần giá nhất"><span class="bang">!</span>Chạm đường gần nhất</span>`;
  let body;
  if (md.pos){
    const long = md.pos.side > 0;
    body = `<span class="tag ${long?'long':'short'}">${long?'Long':'Short'}</span> vào ${fmt(md.pos.entry)}` +
           ` · TP ${fmt(md.pos.tp)} · SL ${fmt(md.pos.sl_st)}` + (md.pending_exit ? ` <span class="tag wait">sắp thoát</span>` : "");
  } else if (md.pending_entry){
    body = `<span class="tag wait">Chờ vào ${md.pending_entry === "LONG" ? "Long" : "Short"}</span> ở giá mở nến kế tiếp`;
  } else {
    body = `<span class="idle">Chưa có tín hiệu</span>`;
  }
  return `<div class="mode"><span class="m">Mode ${esc(m)}</span>${strat}<span class="body">${body}</span></div>`;
}

function renderTFs(){
  const box = $("tfs");
  const keys = tfKeys();
  if (!keys.length){ box.innerHTML = ""; return; }
  const html = keys.map(k => {
    const t = state.tf[k], [cls, txt] = verdict(t);
    return `<button class="tf${k === String(state.config.main_tf) ? "" : " ref"}" data-tf="${k}" aria-pressed="${k === selected}">
      <div class="tf-head"><span class="tf-name">${tfName(k)}${k === String(state.config.main_tf) ? '<span class="main-tag">Khung chính</span>' : '<span class="ref-tag">tham chiếu</span>'}</span><span class="tf-verdict ${cls}">${txt}</span></div>
      <div class="tf-sub">Nến đóng ${esc(t.bar_time)}</div>
      ${ladder(t)}
      <div class="modes">${Object.entries(t.modes).map(([m, md]) => modeLine(m, md)).join("")}</div>
    </button>`;
  }).join("");
  if (box.dataset.sig === html) return;
  box.dataset.sig = html; box.innerHTML = html;
  box.querySelectorAll(".tf").forEach(b => b.addEventListener("click", () => { selected = b.dataset.tf; lastSig = ""; render(); }));
}

/* ---------- đầu trang ---------- */
function renderTop(){
  const meta = state.meta || {}, keys = tfKeys();
  $("sym").textContent = `${state.config.symbol} · khung chính ${tfName(state.config.main_tf)} · hệ số ${state.config.factor} · ATR ${state.config.atr.join("/")}`;
  if (keys.length){
    const t = state.tf[keys[0]], d = t.close - t.prev_close;
    $("price").textContent = fmt(t.close);
    $("chg").textContent = `${d >= 0 ? "▲" : "▼"} ${fmt(Math.abs(d))}`;
    $("chg").className = "chg " + (d >= 0 ? "up" : "down");
  }
  const stale = lastOkAt && (Date.now() - lastOkAt > 15000);
  const st = stale ? "error" : (meta.status || "starting");
  const idle = st === "idle";
  const label = idle ? "Đang chờ phiên (nghỉ)" : stale ? "Mất kết nối với bot" : ({ok:"Đang quét", error:"Lỗi lấy dữ liệu", starting:"Đang khởi động"}[st] || st);
  $("status").innerHTML =
    `<span><span class="dot ${idle ? "wait" : st}"></span><b>${label}</b></span>` +
    (idle && meta.idle_reason ? `<span>${esc(meta.idle_reason)}</span>` : "") +
    (!idle && meta.updated ? `<span>Quét lúc <b>${esc(meta.updated)}</b></span>` : "") +
    (meta.source ? `<span>Nguồn <b>${esc(meta.source)}</b></span>` : "") +
    (meta.last_1m ? `<span>Nến 1 phút mới nhất <b>${esc(meta.last_1m)}</b></span>` : "") +
    `<span>SL: ưu tiên gãy ST, hoặc đỉnh/đáy nến vào (gần hơn)</span>` +
    `<span>Telegram <b>${meta.telegram ? "đã bật" : "chưa cấu hình"}</b></span>` +
    `<span>TP <b>${esc(state.config.tp_mode || "")}</b> · SL lọc <b>&lt; ${state.config.max_sl} điểm</b></span>`;
  let n = "";
  if (meta.lag_min > state.config.max_lag) n += `<div class="banner info">Dữ liệu đang trễ khoảng ${meta.lag_min} phút so với thị trường nên tín hiệu có thể đến muộn. Hãy kiểm tra nguồn dữ liệu.</div>`;
  if (meta.error) n += `<div class="banner">Không lấy được dữ liệu từ nguồn. Bot sẽ thử lại sau vài giây.<small>${esc(meta.error)}</small></div>`;
  else if (!keys.length) n += `<div class="banner info">Đang nạp lịch sử nến để tính Supertrend. Nếu màn hình này kéo dài, hãy kiểm tra nguồn dữ liệu trong cửa sổ chạy bot.</div>`;
  $("notice").innerHTML = n;
}

/* ---------- nhật ký + lệnh ---------- */
function renderLog(){
  const ev = state.events || [];
  $("evCount").textContent = ev.length ? `${ev.length} gần nhất` : "";
  $("log").innerHTML = ev.length ? ev.map(e => {
    const lines = String(e.text || "").split("\n"), body = lines.slice(1).join("\n");
    const cls = e.type === "ENTRY_SIGNAL" || e.type === "FILLED" ? "" : "";
    return `<div class="ev"><div class="ev-h"><span>${esc(EVNAME[e.type] || e.type)} · ${tfName(e.tf)} · mode ${esc(e.mode)}</span><time>${esc(e.time)}</time></div>
      <pre>${esc(body)}</pre></div>`;
  }).join("") : `<div class="empty">Chưa có tín hiệu nào kể từ lúc bot khởi động. Khi có nến đóng thoả điều kiện, tín hiệu sẽ hiện ở đây và gửi qua Telegram.</div>`;
}

function renderTrades(){
  const tr = state.trades || [];
  const tot = tr.reduce((a, t) => a + t.points, 0), win = tr.filter(t => t.points > 0).length;
  $("sum").innerHTML = tr.length
    ? `<div>Số lệnh<b>${tr.length}</b></div><div>Tỷ lệ thắng<b>${fmt(win / tr.length * 100, 0)}%</b></div>
       <div>Tổng điểm<b class="${tot >= 0 ? 'up' : 'down'}">${tot >= 0 ? "+" : ""}${fmt(tot)}</b></div>`
    : `<div class="idle" style="color:var(--muted)">Chưa có lệnh nào đóng trong phiên chạy này.</div>`;
  $("trades").innerHTML = tr.map(t => `<tr>
    <td>${esc(t.exit_time)}</td><td>${tfName(t.tf)}</td><td>${esc(t.mode)}</td>
    <td><span class="tag ${t.side === "LONG" ? "long" : "short"}">${t.side === "LONG" ? "Long" : "Short"}</span></td>
    <td class="r">${fmt(t.entry)}</td><td class="r">${fmt(t.exit)}</td><td>${esc(REASON[t.reason] || t.reason)}</td>
    <td class="r ${t.points >= 0 ? "up" : "down"}">${t.points >= 0 ? "+" : ""}${fmt(t.points)}</td></tr>`).join("");
}

function render(){
  if (!state) return;
  const keys = tfKeys();
  if (!selected || !state.tf[selected]) selected = keys[0] || null;
  renderTop(); renderTFs(); renderLog(); renderTrades();
  if (selected){
    $("legend").innerHTML = state.config.atr.map((a) => `<span><i></i>ATR ${a}</span>`).join("") +
      `<span>Xanh = xu hướng tăng (dir +1) · Đỏ = xu hướng giảm (dir -1)</span>`;
    initChart(); drawChart();
  }
}

/* ---------- cảnh báo realtime ---------- */
let seenEvents = null, soundOn = true, notifOn = false;
function ting(){
  if (!soundOn) return;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "sine"; o.frequency.value = 880;
    g.gain.setValueAtTime(0.18, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.45);
    o.connect(g); g.connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.45);
  } catch (e) { /* trình duyệt có thể chặn audio trước khi tương tác */ }
}
const NOTIF_TYPES = ["ENTRY_SIGNAL", "FILLED", "EXIT_SIGNAL"];
function checkAlerts(){
  const ev = state.events || [];
  // Mỗi sự kiện có "time" + "type" + "mode" + "tf"; dùng làm khoá duy nhất.
  const key = e => [e.time, e.type, e.mode, e.tf].join("|");
  const keys = ev.map(key);
  if (seenEvents === null){ seenEvents = keys; return; }   // lần đầu: không báo tín hiệu cũ
  const fresh = ev.filter(e => !seenEvents.includes(key(e)) && NOTIF_TYPES.includes(e.type));
  seenEvents = keys;
  if (!fresh.length) return;
  const e = fresh[0], side = String(e.text || "").includes("LONG") ? "LONG" : "SHORT";
  const first = String(e.text || "").split("\n")[0].replace(/^[^A-ZÀ-ỹ]*/, "");
  const body = String(e.text || "").split("\n").slice(1).join("\n");
  const title = `${EVNAME[e.type] || e.type} ${side} · ${tfName(e.tf)}`;
  ting();
  if (notifOn && "Notification" in window && Notification.permission === "granted"){
    try { new Notification(title, {body: body || first, tag: key(e)}); } catch (err) {}
  }
}
$("notifBtn").addEventListener("click", async () => {
  if (!("Notification" in window)){ $("notifBtn").textContent = "⚠️ Trình duyệt không hỗ trợ"; return; }
  const p = Notification.permission === "granted" ? "granted" : await Notification.requestPermission();
  notifOn = p === "granted";
  $("notifBtn").textContent = notifOn ? "🔔 Đã bật" : "🔕 Chưa bật";
  if (notifOn) new Notification("Đã bật cảnh báo Supertrend", {body: "Sẽ báo khi có tín hiệu mới."});
});

async function tick(){
  try {
    const r = await fetch("/api/state", {cache:"no-store"});
    if (!r.ok) throw new Error(r.status);
    state = await r.json(); lastOkAt = Date.now();
  } catch (e) {
    if (!state) $("notice").innerHTML = `<div class="banner">Chưa kết nối được tới bot. Hãy chạy <code>python src/vn30_supertrend_bot.py ui</code> rồi tải lại trang.</div>`;
  }
  checkAlerts();
  render();
}

/* ---------- backtest ---------- */
let bt = null, btSel = null, btTimer = null;
const TPNAME = {rr:"Theo RR", swing:"Đỉnh/đáy gần nhất", prev_st:"Chu kỳ Supertrend trước"};
async function btLoad(){
  try { bt = await (await fetch("/api/bt", {cache:"no-store"})).json(); } catch (e) { return; }
  renderBT();
  clearTimeout(btTimer);
  if (bt.status === "running") btTimer = setTimeout(btLoad, 1200);
}
async function btRun(){
  const tfs = [...document.querySelectorAll(".btTf:checked")].map(x => x.value).join(",");
  if (!tfs){ $("btMsg").innerHTML = '<div class="bt-note">Chọn ít nhất một khung giờ.</div>'; return; }
  const q = new URLSearchParams({tfs, max_sl:$("btSl").value, rr:$("btRr").value, slip:$("btSlip").value, days:$("btDays").value});
  $("btGo").disabled = true;
  try { await fetch("/api/bt/run?" + q, {cache:"no-store"}); }
  catch (e) { $("btGo").disabled = false; $("btMsg").innerHTML = '<div class="banner">Không gọi được bot. Hãy kiểm tra bot còn đang chạy rồi thử lại.</div>'; return; }
  btSel = null; btLoad();
}
function equitySvg(c){
  if (!c || c.length < 2) return '<div class="empty" style="padding:10px 0">Chưa đủ lệnh để vẽ đường vốn.</div>';
  const W = 600, H = 170, L = 40, R = 8, T = 10, B = 18;
  const lo = Math.min(0, ...c), hi = Math.max(0, ...c), span = (hi - lo) || 1;
  const x = i => L + i / (c.length - 1) * (W - L - R), y = v => T + (hi - v) / span * (H - T - B);
  const pts = c.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const col = c[c.length-1] >= 0 ? css("--up") : css("--down");
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Đường tích luỹ điểm theo từng lệnh">
    <line x1="${L}" x2="${W-R}" y1="${y(0)}" y2="${y(0)}" stroke="${css("--line")}" stroke-width="1"/>
    <text x="${L-6}" y="${y(hi)+4}" text-anchor="end">${fmt(hi,0)}</text><text x="${L-6}" y="${y(lo)+4}" text-anchor="end">${fmt(lo,0)}</text>
    <text x="${L}" y="${H-3}">Lệnh 1</text><text x="${W-R}" y="${H-3}" text-anchor="end">Lệnh ${c.length}</text>
    <polyline points="${pts}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/></svg>`;
}
function renderBT(){
  if (!bt) return;
  const running = bt.status === "running";
  $("btGo").disabled = running;
  $("btBar").hidden = !running; if (running) $("btBar").firstChild.style.width = bt.progress + "%";
  let msg = "";
  if (running) msg = `<div class="bt-note">Đang chạy backtest… ${bt.progress}%</div>`;
  else if (bt.status === "error") msg = `<div class="banner">Backtest không chạy được.<small>${esc(bt.error)}</small></div>`;
  else if (bt.status === "idle") msg = `<div class="bt-note">Chọn khung giờ và thông số rồi bấm “Chạy backtest”. Tín hiệu xét theo giá đóng nến, vào lệnh ở giá mở nến kế tiếp.</div>`;
  $("btMsg").innerHTML = msg;
  const has = bt.status === "done" && bt.rows.length;
  $("btTableWrap").hidden = $("btEq").hidden = $("btTrWrap").hidden = !has;
  if (bt.info && bt.info.first) $("btInfo").textContent = `${bt.info.bars_1m.toLocaleString("en-US")} nến 1 phút · ${bt.info.first} – ${bt.info.last} · xong lúc ${bt.info.finished}`;
  if (!has) return;
  const rows = bt.rows.slice().sort((a, b) => (b.total_pts ?? -1e9) - (a.total_pts ?? -1e9));
  if (!btSel || !bt.curves[btSel]) btSel = (rows.find(r => r.trades) || rows[0]).key;
  $("btRows").innerHTML = rows.map(r => r.trades ? `<tr class="pick" data-k="${esc(r.key)}" aria-selected="${r.key === btSel}">
    <td>${tfName(r.tf)}</td><td>${esc(r.mode)}</td><td>${esc(TPNAME[r.tp] || r.tp)}</td><td class="r">${r.trades}</td><td class="r">${r.skipped}</td>
    <td class="r">${fmt(r.winrate,0)}%</td><td class="r ${r.total_pts >= 0 ? "up" : "down"}">${r.total_pts >= 0 ? "+" : ""}${fmt(r.total_pts)}</td>
    <td class="r">${fmt(r.avg_pts,2)}</td><td class="r">${r.pf == null ? "∞" : fmt(r.pf,2)}</td><td class="r">${fmt(r.max_dd)}</td></tr>`
    : `<tr><td>${tfName(r.tf)}</td><td>${esc(r.mode)}</td><td>${esc(TPNAME[r.tp] || r.tp)}</td><td class="r" colspan="7" style="color:var(--muted)">Không có lệnh (bỏ qua ${r.skipped} tín hiệu do SL quá xa)</td></tr>`).join("");
  $("btRows").querySelectorAll(".pick").forEach(tr => tr.addEventListener("click", () => { btSel = tr.dataset.k; renderBT(); }));
  $("btEq").innerHTML = equitySvg(bt.curves[btSel]);
  const trs = bt.trades[btSel] || [];
  $("btTrades").innerHTML = trs.slice().reverse().map(t => `<tr><td>${esc(t.entry_time)}</td><td>${esc(t.exit_time)}</td>
    <td><span class="tag ${t.side === "LONG" ? "long" : "short"}">${t.side === "LONG" ? "Long" : "Short"}</span></td>
    <td class="r">${fmt(t.entry)}</td><td class="r">${fmt(t.exit)}</td><td>${esc(REASON[t.reason] || t.reason)}</td>
    <td class="r ${t.points >= 0 ? "up" : "down"}">${t.points >= 0 ? "+" : ""}${fmt(t.points)}</td></tr>`).join("");
}
$("btGo").addEventListener("click", btRun);
btLoad();

tick(); setInterval(tick, 3000);
</script>
</body>
</html>
'''


class DashHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if u.path == "/api/state":
            body, ctype = dashboard_json(), "application/json; charset=utf-8"
        elif u.path == "/chartlib.js":
            body = (ROOT / "web" / "lightweight-charts.standalone.production.js").read_bytes()
            ctype = "application/javascript; charset=utf-8"
        elif u.path == "/api/bt/run":
            bt_start(u.query)
            body, ctype = bt_json(), "application/json; charset=utf-8"
        elif u.path == "/api/bt":
            body, ctype = bt_json(), "application/json; charset=utf-8"
        else:
            body, ctype = DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_dashboard(host, port):
    srv = None
    for p in range(port, port + 20):          # cổng bận thì thử cổng kế tiếp
        try:
            srv = ThreadingHTTPServer((host, p), DashHandler)
            port = p
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f"Không mở được cổng {port}-{port + 19}. Hãy đóng chương trình đang dùng cổng hoặc chọn --port khác.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://{'localhost' if host in ('0.0.0.0', '127.0.0.1') else host}:{port}"
    print(f"Giao diện: {url}")
    try:
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()  # tự mở trình duyệt
    except Exception:
        pass


def vn_now():
    """Giờ Việt Nam (UTC+7) bất kể múi giờ của máy chạy bot."""
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None)


def trading_minutes(a: datetime, b: datetime) -> float:
    """Số phút GIAO DỊCH giữa a và b (bỏ giờ nghỉ trưa, ban đêm, cuối tuần)."""
    if b <= a:
        return 0.0
    total, d = 0.0, a.replace(hour=0, minute=0, second=0, microsecond=0)
    while d <= b:
        if d.weekday() < 5:
            for x, y in SESSIONS:
                lo, hi = d + timedelta(minutes=hm(x)), d + timedelta(minutes=hm(y))
                total += max(0.0, (min(hi, b) - max(lo, a)).total_seconds() / 60)
        d += timedelta(days=1)
    return total


class LiveRunner:
    """Một vòng quét = step(now). Tách riêng để kiểm thử được bằng dữ liệu mô phỏng."""

    def __init__(self, provider, tp_mode, notify=None, log_path=None):
        self.provider, self.tp_mode = provider, tp_mode
        self.notify = notify or telegram
        os.makedirs(CFG.out_dir, exist_ok=True)
        self.log_path = log_path or os.path.join(CFG.out_dir, "live_events.log")
        self.strategies, self.last_proc = {}, {}
        for tf in CFG.timeframes:
            for mode in CFG.live_modes:
                self.strategies[(tf, mode)] = Strategy(tf, mode, tp_mode, label=f"{CFG.symbol} {tf}m")
            self.last_proc[tf] = None
        self.lag_alerted = False
        STATE["strategies"], STATE["tp_mode"] = self.strategies, tp_mode
        STATE["meta"] = dict(status="starting", error=None, updated=None, lag_min=0,
                             telegram=bool(os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT_ID")),
                             source=type(self.provider).__name__, idle_reason=None)

    def _emit(self, s, e, tf, now):
        msg = fmt_event(s, e)
        if tf == CFG.main_tf or CFG.alert_other_tfs:
            self.notify(msg)
        with STATE["lock"]:
            STATE["events"].append(dict(time=now.strftime("%d/%m %H:%M:%S"), tf=tf, mode=s.mode,
                                        type=e["type"], text=msg))
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(f"{now:%Y-%m-%d %H:%M:%S} | {msg.replace(chr(10), ' / ')}\n")
        except OSError:
            pass

    def step(self, now):
        df1 = None
        errors = []
        for attempt in range(3):
            try:
                df1 = self.provider.fetch_1m()
                if df1 is None or df1.empty:
                    raise ValueError("Nguồn dữ liệu trả về rỗng")
                break
            except Exception as ex:
                errors.append(repr(ex))
                _time.sleep(2 + attempt * 3)
        if df1 is None:
            raise RuntimeError("Không lấy được dữ liệu sau 3 lần thử: " + " | ".join(errors))
        try:
            df1.to_csv(ROOT / "data" / "vn30f1m_fireant_live.csv", index=False)
        except OSError:
            pass
        df1 = df1[df1.index + timedelta(minutes=1) <= now + timedelta(seconds=3)]   # bỏ nến 1m chưa đóng
        if df1.empty:
            raise ValueError("Chưa có nến 1 phút nào đã đóng trong dữ liệu")
        df1 = df1[df1.index >= df1.index[-1] - timedelta(days=CFG.warmup_days)]
        last_end = df1.index[-1] + timedelta(minutes=1)
        warm = max(CFG.atr_lengths) + 5
        for tf in CFG.timeframes:
            bars = resample(df1, tf)
            bars = bars[bars["end"] <= last_end].copy()      # chỉ nến đã đóng hoàn toàn
            if len(bars) < warm:
                continue
            bars = add_indicators(bars)
            if self.last_proc[tf] is None:   # lần đầu: nạp lịch sử im lặng, không báo tín hiệu cũ
                for key, s in self.strategies.items():
                    if key[0] == tf:
                        for i in range(warm, len(bars)):
                            s.on_bar(bars, i)
                        s.pos = s.pending_entry = s.pending_exit = None
                        s.trades.clear()
                        s.skipped = 0
                self.last_proc[tf] = bars.index[-1]
            else:
                for i in range(len(bars)):
                    if bars.index[i] <= self.last_proc[tf]:
                        continue
                    for key, s in self.strategies.items():
                        if key[0] == tf:
                            for e in s.on_bar(bars, i):
                                self._emit(s, e, tf, now)
                    self.last_proc[tf] = bars.index[i]    # cập nhật ngay từng nến -> không bao giờ báo trùng
            with STATE["lock"]:
                STATE["tf"][str(tf)] = snapshot_tf(tf, bars, self.strategies)
        # kiểm tra dữ liệu có bị trễ không (chỉ tính phút giao dịch)
        lag = trading_minutes(last_end, now) if in_session(now) and now.weekday() < 5 else 0.0
        if lag > CFG.max_lag_minutes and not self.lag_alerted:
            self.lag_alerted = True
            self.notify(f"⚠️ Dữ liệu {CFG.symbol} đang trễ khoảng {lag:.0f} phút so với thị trường. "
                        f"Tín hiệu có thể đến muộn - hãy kiểm tra nguồn dữ liệu.")
        elif lag <= CFG.max_lag_minutes:
            self.lag_alerted = False
        with STATE["lock"]:
            STATE["meta"].update(status="ok", error=None, updated=now.strftime("%H:%M:%S"),
                                 idle_reason=None, lag_min=round(lag),
                                 last_1m=df1.index[-1].strftime("%d/%m %H:%M"))


def run_live(provider, tp_mode):
    runner = LiveRunner(provider, tp_mode)
    telegram(f"🚀 Bot Supertrend {CFG.symbol} khởi động. Khung chính: {CFG.main_tf}m "
             f"(tham chiếu: {[t for t in CFG.timeframes if t != CFG.main_tf]}), mode: {CFG.live_modes}, TP: {tp_mode}. "
             f"Lưu ý: bot không biết các lệnh bạn đang giữ từ trước khi khởi động.")
    ready = False
    while True:
        now = vn_now()
        if ready and (now.weekday() >= 5 or not in_session(now)):
            with STATE["lock"]:
                STATE["meta"].update(status="idle", error=None,
                                     idle_reason="Ngoài giờ giao dịch (T2-T6 09:00-11:30, 13:00-14:30)",
                                     updated=now.strftime("%H:%M:%S"))
            _time.sleep(30)
            continue
        try:
            runner.step(now)
            ready = True
        except Exception as ex:
            print(f"[{now:%H:%M:%S}] Lỗi vòng quét: {ex!r}", file=sys.stderr, flush=True)
            with STATE["lock"]:
                STATE["meta"].update(status="error", error=repr(ex))
        _time.sleep(CFG.poll_seconds)


# ============================== MAIN ==============================
def main():
    for stream in (sys.stdout, sys.stderr):      # tránh lỗi in tiếng Việt/emoji trên Windows
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Bot Supertrend VN30F1M")
    ap.add_argument("cmd", choices=["backtest", "live", "ui"])
    ap.add_argument("--csv", help="File CSV nến 1 phút")
    ap.add_argument("--source", default="quantvn", choices=["quantvn", "fireant", "custom"])
    ap.add_argument("--tp", default="rr", choices=["rr", "swing", "prev_st"], help="Kiểu TP khi chạy live")
    ap.add_argument("--main-tf", type=int, default=None, help="Khung giao dịch chính (mặc định 5)")
    ap.add_argument("--alert-all", action="store_true", help="Gửi Telegram cả các khung tham chiếu")
    ap.add_argument("--ts-is-end", action="store_true", help="Nguồn gắn nhãn nến 1m bằng giờ KẾT THÚC nến")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--tf", default=None, help="Ví dụ 3,5,15,60")
    a = ap.parse_args()
    if a.tf and a.cmd != "backtest":
        CFG.timeframes = tuple(int(x) for x in a.tf.split(","))
    if a.main_tf:
        CFG.main_tf = a.main_tf
    if CFG.main_tf not in CFG.timeframes:       # khung chính luôn phải nằm trong danh sách quét
        CFG.timeframes = (CFG.main_tf,) + tuple(CFG.timeframes)
    CFG.alert_other_tfs = a.alert_all
    CFG.bar_time_is_end = a.ts_is_end
    prov = get_provider(a)
    if a.cmd == "backtest":
        run_backtest(prov.fetch_1m(), tuple(int(x) for x in a.tf.split(",")) if a.tf else (CFG.main_tf,))
    else:
        if a.cmd == "ui":
            STATE["provider"] = prov
            start_dashboard(a.host, a.port)
        run_live(prov, a.tp)


if __name__ == "__main__":
    main()
