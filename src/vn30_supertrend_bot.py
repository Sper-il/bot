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
from urllib.parse import parse_qs, urlparse, quote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import product

import numpy as np
import pandas as pd

# Cho phép import user_store dù bot được chạy trực tiếp (python src/...py)
# lẫn khi được import như một module.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import user_store as us
import auth
import webapi

# Nap .env (bien da co san trong moi truong duoc uu tien)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass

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
    poll_seconds: int = 10
    max_lag_minutes: int = 4                    # cảnh báo nếu dữ liệu trễ quá số phút GIAO DỊCH này
    bar_time_is_end: bool = False               # True nếu nguồn gắn nhãn nến 1m bằng giờ KẾT THÚC
    live_modes: tuple = ("A", "B")
    live_tp_mode: str = "rr"
    warmup_days: int = 90
    out_dir: str = "out"
    # Tiền cảnh báo: ngưỡng khoảng cách tới đường ST (điểm). 0 = tắt.
    pre_alert_distance: float = 2.0
    # Số giây giữa 2 lần gửi cùng 1 kênh cho 1 user (chống spam khi nhiều khung).
    notify_cooldown: int = 20


CFG = Config()
SESSIONS = [("09:00", "11:25"), ("13:00", "14:25")]


def hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


# ============================== DỮ LIỆU ==============================
def _to_vn_naive(series) -> pd.Series:
    """Chuyển thời gian về giờ Việt Nam naive (không timezone).

    Lưu ý: fireant_get_bars.fetch_bars() và CSV giờ VN đã ở giờ VN naive
    (datetime64[ns] hoặc chuỗi không hậu tố tz). Chỉ các chuỗi có hậu tố tz
    ('Z' hoặc '+HH:MM'/'-HH:MM') mới quy đổi từ tz đó sang Asia/Ho_Chi_Minh.
    """
    s = pd.Series(series)
    if pd.api.types.is_datetime64_any_dtype(s):
        if getattr(s.dt, "tz", None) is not None:
            return s.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
        return s
    text = s.astype(str).str.strip()
    has_tz = text.str.endswith("Z") | text.str.contains(r"[+-]\d{2}:?\d{2}$", regex=True)
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    if has_tz.any():
        tz_ts = pd.to_datetime(text[has_tz], format="mixed", utc=True, errors="coerce")
        out.loc[has_tz] = tz_ts.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
    if (~has_tz).any():
        out.loc[~has_tz] = pd.to_datetime(text[~has_tz], format="mixed", errors="coerce")
    return out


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
                # FireAnt trộn 2 định dạng: có 'Z' (UTC) và không 'Z' (giờ VN).
                # pd.to_datetime thuần sẽ làm hỏng nhóm không 'Z' -> dùng _to_vn_naive.
                ts = _to_vn_naive(s)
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

    def __init__(self, days=30):
        # days mặc định = 30 để đủ >= 105 nến cho ATR 100 trên các khung 5m/15m/1h.
        self.days = days
        self.token = os.getenv("FIREANT_TOKEN", "").strip() or os.getenv("FIREANT_API_TOKEN", "").strip()
        env_path = ROOT / ".env"
        if env_path.exists() and "FIREANT_TOKEN=" not in (os.getenv("FIREANT_TOKEN") or ""):
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("FIREANT_TOKEN="):
                    self.token = line.strip().split("=", 1)[1].strip().strip("'\"")
                    break

    def fetch_1m(self):
        """Lấy nến 1m từ FireAnt (gọi thẳng, không qua data_feed).

        Lưu ý: data_feed.fetch_1m() sẽ gọi lại hàm này khi provider=None.
        Khi provider được truyền vào data_feed, hàm này KHÔNG được gọi lại
        data_feed để tránh vòng lặp vô hạn.
        """
        import fireant_get_bars as fg
        token = self.token
        if not token:
            try:
                from fireant_get_token import get_token
                token = get_token()
            except Exception:
                token = self.TOKEN
        raw = fg.fetch_bars(CFG.symbol, self.days, token=token)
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
    bound = start.normalize() + timedelta(minutes=hm("11:25") if m < hm("11:25") else hm("14:25"))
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
    # Ghi lại độ dài ATR theo thứ tự chỉ báo để pre_alert biết đường nào là
    # đường gần nhất (ATR nhỏ = đường sát giá hơn).
    bars.attrs["atr_lengths"] = tuple(CFG.atr_lengths)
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
        # Cổng chống gửi trùng tiền cảnh báo PRE (mỗi tf/mode/side 1 lần).
        import pre_alert as pa
        self._gate = pa.AlertGate()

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

    def _tp_options(self, bars, i, side, flipped, entry_est, risk):
        """Tính SẴN cả 3 mức TP để người dùng tự chọn.

        Trả về list các dict: {"mode", "label", "price", "points"}.
        * rr      -> TP = entry ± risk × RR
        * swing   -> đỉnh/đáy gần nhất (lookback)
        * prev_st -> đỉnh/đáy của chu kỳ ST trước

        Điểm TP tính theo giá vào DỰ KIẾN (giá đóng nến báo hiệu) — vào lệnh thật
        sẽ vào ở GIÁ MỞ nến kế tiếp nên điểm thực tế lệch nhẹ.
        """
        opts = []
        entry = float(entry_est)
        side = 1 if side > 0 else -1

        # --- 1. Theo RR ---
        rr_tp = entry + side * self.cfg.rr * max(risk, 0.5)
        opts.append(dict(mode="rr", label="Theo RR", price=float(rr_tp),
                         points=round(side * (rr_tp - entry), 1)))

        # --- 2 & 3. Đỉnh/đáy gần nhất và chu kỳ ST trước ---
        hi, lo = bars["high"].values, bars["low"].values

        a = max(0, i - self.cfg.swing_lookback)
        swing_lvl = hi[a:i + 1].max() if side > 0 else lo[a:i + 1].min()
        if side * (swing_lvl - entry) >= self.cfg.min_tp_points:
            opts.append(dict(mode="swing", label="Đỉnh/đáy gần nhất",
                             price=float(swing_lvl),
                             points=round(side * (swing_lvl - entry), 1)))

        prev_lvl = None
        col = bars[f"dr{flipped[0]}"].values[:i + 1]
        changes = np.where(col[1:] != col[:-1])[0] + 1
        if len(changes) >= 2:
            start = changes[-2]
            prev_lvl = hi[start:i + 1].max() if side > 0 else lo[start:i + 1].min()
        if prev_lvl is not None and side * (prev_lvl - entry) >= self.cfg.min_tp_points:
            opts.append(dict(mode="prev_st", label="Chu kỳ ST trước",
                             price=float(prev_lvl),
                             points=round(side * (prev_lvl - entry), 1)))

        return opts

    # ---------- xử lý 1 nến đã đóng ----------
    def _pre_signal(self, bars: pd.DataFrame, i: int, close: float):
        """Tiền cảnh báo: giá áp sát đường ST -> sắp có điểm vào lệnh.

        Dùng AlertGate để không gửi trùng mỗi nến khi giá đứng cạnh đường.
        Ngưỡng lấy từ cfg.pre_alert_distance (điểm), 0 = tắt.
        """
        thr = getattr(self.cfg, "pre_alert_distance", 0)
        if not thr or float(thr) <= 0:
            return None
        import pre_alert as pa
        info = pa.detect(bars, i, mode=self.mode, threshold=thr)
        if not info:
            return None
        # Chống spam: mỗi (tf, mode, side) chỉ báo 1 lần cho tới khi giá rời xa
        key = (self.tf, self.mode, info["side"])
        if not self._gate.should_notify(key, info["distance"], thr):
            return None
        return dict(type="PRE_SIGNAL", side=info["side"], price=info["price"],
                    distance=info["distance"], band=info["band"], atr_len=info["atr_len"],
                    n_agree=info["n_agree"], mode=self.mode, time=bars.index[i])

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
        # (3.5) TIỀN CẢNH BÁO: giá đang áp sát đường ST -> sắp có điểm vào lệnh.
        # Chỉ báo khi KHÔNG đang có lệnh (đang có lệnh thì cảnh báo vô nghĩa).
        if self.pos is None and not exited_now:
            pre = self._pre_signal(bars, i, c)
            if pre:
                ev.append(pre)
        # (4) tìm tín hiệu vào lệnh mới
        if self.pos is None and self.pending_entry is None and not exited_now and t_min < self.cutoff:
            sg = self._signal(bars, i)
            if sg:
                side, flipped, st_now = sg
                # Đường ST vừa đảo chiều -> mở khoá cảnh báo PRE cho hướng mới.
                self._gate.on_flip((self.tf, self.mode, side))
                sl_ref = max(st_now[flipped]) if side > 0 else min(st_now[flipped])
                dist = abs(c - sl_ref)
                if dist >= cfg.max_sl_points:
                    self.skipped += 1
                    ev.append(dict(type="SKIPPED", side=side, price=c, dist=dist, time=bars.index[i]))
                else:
                    tp = self._tp_level(bars, i, side, flipped, c)
                    # Tính SẴN cả 3 mức TP -> người dùng tự chọn, không cần cài đặt.
                    risk = max(abs(c - sl_ref), 0.5)
                    tp_opts = self._tp_options(bars, i, side, flipped, c, risk)
                    self.pending_entry = dict(side=side, flipped=flipped, sl_ref=float(sl_ref), tp=tp,
                                              date=bars.index[i].date())
                    ev.append(dict(type="ENTRY_SIGNAL", side=side, price=c, sl_st=float(sl_ref), tp=tp,
                                   tp_options=tp_opts, dist=dist, time=bars.index[i]))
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


def fmt_tp_options(opts, entry=None):
    """Định dạng 3 mức TP gợi ý thành text nhiều dòng.

    Mỗi dòng: tên phương án · giá TP · (+/- điểm) và tỷ lệ R nếu tính được.
    """
    opts = opts or []
    if not opts:
        return f"TP dự kiến: RR {CFG.rr}\n"
    lines = ["📊 3 mức TP gợi ý (chọn 1):"]
    for i, o in enumerate(opts, 1):
        price = o.get("price")
        pts = o.get("points")
        line = f"{i}. {o.get('label')} — {price:.1f}"
        if pts is not None:
            line += f" ({pts:+.1f}đ)"
        lines.append(line)
    return "\n".join(lines) + "\n"


def fmt_event(s: Strategy, e):
    tag = f"[{s.label}{' ★' if s.tf == CFG.main_tf else ''} | mode {s.mode}]"
    side = "LONG" if e.get("side", 0) > 0 else "SHORT"
    t = e["time"].strftime("%d/%m %H:%M")
    if e["type"] == "ENTRY_SIGNAL":
        return (f"🔔 {tag}\nTÍN HIỆU {side} (nến đóng {t})\nGiá đóng: {e['price']:.1f}\n"
                f"Đường ST bị phá: {e['sl_st']:.1f} (cách {e['dist']:.1f}đ)\n"
                f"{fmt_tp_options(e.get('tp_options'), e.get('price'))}"
                f"👉 Vào ở GIÁ MỞ nến kế tiếp")
    if e["type"] == "PRE_SIGNAL":
        # Tiền cảnh báo: giá đang áp sát đường ST -> sắp có điểm vào lệnh.
        atr_txt = f" (ATR {e['atr_len']})" if e.get("atr_len") else ""
        agree = ""
        if e.get("n_agree"):
            agree = f"\nSố đường cùng hướng: {e['n_agree']}/4"
        return (f"⚠️ {tag}\nSẮP CÓ ĐIỂM VÀO LỆNH {side}{atr_txt}\n"
                f"Nến đóng {t} — giá {e['price']:.1f}\n"
                f"Còn {e['distance']:.1f}đ tới đường ST {e['band']:.1f}{agree}\n"
                f"👉 Chuẩn bị vào lệnh {side}")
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
STATE = {"lock": threading.Lock(), "tf": {}, "events": deque(maxlen=200), "meta": {},
         # Tiền cảnh báo đang "nóng": khóa (tf,mode,side) -> thông tin PRE gần nhất.
         # Chỉ giữ các mục còn trong ngưỡng cảnh báo; đã hết hạn thì bị xoá.
         "pre": {}}


def _ts(t):  # hiển thị giờ VN trên chart (lightweight-charts coi là UTC)
    return calendar.timegm(t.timetuple())


def _r(v, nd=2):
    """Làm tròn số thập phân trước khi serialize (tiết kiệm ~218KB, không ảnh hưởng hiển thị)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):   # NaN / inf
        return None
    return round(f, nd)


def snapshot_tf(tf, bars, strategies):
    n = len(CFG.atr_lengths)
    tail = bars  # toàn bộ lịch sử đã nạp (giữ nguyên trục thời gian thật, không làm giả gap)
    candles = [dict(time=_ts(t), open=_r(r.open), high=_r(r.high), low=_r(r.low), close=_r(r.close))
               for t, r in tail.iterrows()]
    lines = []
    for k in range(n):
        pts = []
        for t, v, d in zip(tail.index, tail[f"st{k}"].values, tail[f"dr{k}"].values):
            if not np.isnan(v):
                # FireAnt/TradingView: màu theo HƯỚNG của đường (dr), không theo vị trí so với giá.
                pts.append(dict(time=_ts(t), value=_r(v), dir=int(d)))
        lines.append(pts)
    last = bars.iloc[-1]
    cur = [dict(length=CFG.atr_lengths[k], value=_r(last[f"st{k}"]) if not np.isnan(last[f"st{k}"]) else None,
                dir=int(last[f"dr{k}"])) for k in range(n)]
    modes = {}
    for (f, mode), s in strategies.items():
        if f != tf:
            continue
        pos = None
        if s.pos is not None:
            pos = dict(side=s.pos.side, entry=_r(s.pos.entry), tp=_r(s.pos.tp), sl_st=_r(s.pos.sl_ref),
                       ref=_r(s.pos.ref_low if s.pos.side > 0 else s.pos.ref_high),
                       since=s.pos.entry_time.strftime("%H:%M"))
        modes[mode] = dict(pos=pos, pending_entry=None if not s.pending_entry else
                           ("LONG" if s.pending_entry["side"] > 0 else "SHORT"),
                           pending_exit=s.pending_exit, skipped=s.skipped)
    return dict(tf=tf, bar_time=bars.index[-1].strftime("%d/%m %H:%M"), close=_r(last["close"]),
                prev_close=_r(bars["close"].iat[-2]), candles=candles, lines=lines, current=cur, modes=modes)


def safe_json(obj):
    """json.dumps nhưng NaN/Infinity -> null để trình duyệt luôn đọc được."""
    raw = json.dumps(obj, default=str, ensure_ascii=False)
    if "NaN" in raw or "Infinity" in raw:
        raw = json.dumps(json.loads(raw, parse_constant=lambda c: None), ensure_ascii=False)
    return raw.encode("utf-8")


def dashboard_json(tf=None, limit=0):
    """tf=None -> gửi toàn bộ. tf="5" -> chỉ gửi candles/lines của khung đó
    (các khung khác chỉ gửi phần nhỏ: current/modes/bar_time/close) => payload giảm mạnh.
    limit>0 -> chỉ giữ N nến mới nhất."""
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
        tf_out = {}
        for k, snap in STATE["tf"].items():
            if tf is not None and str(k) != str(tf):
                # Khung không được chọn: bỏ candles/lines (phần nặng), giữ phần tóm tắt.
                slim = {kk: vv for kk, vv in snap.items() if kk not in ("candles", "lines")}
                tf_out[k] = slim
            else:
                snap = dict(snap)
                if limit and limit > 0:
                    snap["candles"] = snap.get("candles", [])[-limit:]
                    snap["lines"] = [pts[-limit:] for pts in snap.get("lines", [])]
                tf_out[k] = snap
        out = dict(meta=STATE["meta"], tf=tf_out, events=list(STATE["events"])[::-1],
                   trades=trades[:100],
                   pre=list(STATE.get("pre", {}).values()),
                   config=dict(
                       symbol=CFG.symbol, factor=CFG.factor, atr=list(CFG.atr_lengths), max_sl=CFG.max_sl_points,
                       rr=CFG.rr, max_lag=CFG.max_lag_minutes, main_tf=CFG.main_tf, alert_all=CFG.alert_other_tfs,
                       tp_mode=STATE.get("tp_mode"), modes=list(CFG.live_modes), timeframes=list(CFG.timeframes),
                       pre_alert_distance=CFG.pre_alert_distance))
        return safe_json(out)


# Giao diện web nằm ở thư mục web/ (index.html + app.js + style trong file HTML).
# File .py chỉ lo phục vụ, không nhúng HTML nữa => sửa giao diện không phải đụng vào bot.
WEB_DIR = ROOT / "web"


def _web_file(name):
    # Đọc file trong web/ và đoán kiểu nội dung theo đuôi file.
    p = WEB_DIR / name
    ctype = {
        ".html": "text/html; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".ico": "image/x-icon",
        ".woff2": "font/woff2",
    }.get(p.suffix.lower(), "application/octet-stream")
    return p.read_bytes(), ctype


# ============================== API DỮ LIỆU NGƯỜI DÙNG ==============================
# Lớp dữ liệu riêng (tài khoản / cài đặt / nhật ký lệnh) lưu trong SQLite.
# Cùng file DB này được MCP server @database-mcp/sqlite đọc-ghi,
# nên tên bảng/cột phải giữ ổn định (xem src/user_store.py).

def me_json(handler=None):
    """Thông tin người dùng hiện tại + toàn bộ cài đặt.

    Nếu OAuth đã bật và chưa đăng nhập -> ok=False, code=unauthorized.
    Nếu OAuth chưa bật (chạy local) -> dùng user mặc định.
    """
    return webapi.get_me(handler)


def journal_json(handler=None):
    return webapi.get_journal(handler)


def _json_body(handler):
    """Đọc body JSON của request. Trả về dict (rỗng nếu body rỗng/lỗi)."""
    try:
        n = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return {}
    raw = handler.rfile.read(n)
    # Client (trình duyệt) gửi UTF-8; vài client dòng lệnh trên Windows lại gửi
    # byte theo codepage cũ (cp1252/latin-1) -> decode utf-8 sẽ lỗi.
    # Khi đó thử khoảng lại: decode theo latin-1 rồi encode lại utf-8 để khôi
    # phục đúng ký tự Unicode, thay vì lưu chuỗi "?" mất dấu.
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1").encode("utf-8").decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            text = raw.decode("latin-1")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"Body không phải JSON hợp lệ: {e}")
    if not isinstance(data, dict):
        raise ValueError("Body phải là JSON object")
    return data


def _api_response(payload, status=200):
    return safe_json(payload), status


def handle_user_post(path, handler):
    """Xử lý các API ghi dữ liệu người dùng. Trả (body_bytes, status)."""
    try:
        data = _json_body(handler)
    except ValueError as e:
        return _api_response(dict(ok=False, error=str(e)), 400)

    # Webhook Telegram: KHÔNG cần đăng nhập (Telegram gọi trực tiếp).
    # Xác thực bằng secret token (nếu quản trị viên đặt TELEGRAM_WEBHOOK_SECRET).
    if path in ("/telegram/webhook", "/telegram/poll"):
        try:
            if path == "/telegram/webhook":
                return webapi.post_telegram_webhook(handler, data)
            return webapi.post_telegram_poll(handler, data)
        except Exception as e:
            return _api_response(dict(ok=False, error=repr(e)), 500)

    # Người dùng đang đăng nhập (session cookie). Nếu OAuth đã bật mà chưa
    # đăng nhập -> trả 401 để client chuyển sang trang login.
    user = auth.current_user(handler)
    if user is None:
        return _api_response(dict(ok=False, error="Chưa đăng nhập", code="unauthorized"), 401)
    uid = user["id"]

    try:
        if path == "/api/prefs":
            return webapi.post_prefs(handler, data)
        if path == "/api/channels":
            return webapi.post_channels(handler, data)
        if path == "/api/telegram/link":
            return webapi.post_telegram_link(handler, data)
        if path == "/api/journal":
            return webapi.post_journal(handler, data)
        if path == "/api/journal/delete":
            return webapi.post_journal_delete(handler, data)

        if path == "/api/onboard":
            # Với bản OAuth, tên/email lấy từ Google — chỉ lưu prefs.
            prefs = data.get("prefs") or {}
            if not isinstance(prefs, dict):
                return _api_response(dict(ok=False, error="'prefs' phải là object"), 400)
            if prefs:
                us.set_prefs(prefs, user_id=uid)
            return _api_response(dict(ok=True, user=user, prefs=us.get_prefs(uid)))
    except ValueError as e:
        return _api_response(dict(ok=False, error=str(e)), 400)
    except Exception as e:                      # lỗi DB lạ -> 500, không làm sập server
        return _api_response(dict(ok=False, error=repr(e)), 500)

    return _api_response(dict(ok=False, error="Không có API này"), 404)


class DashHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        # ---- OAuth ----
        if u.path == "/auth/google":
            return self._auth_google()
        if u.path == "/auth/google/callback":
            return self._auth_callback(parse_qs(u.query))
        if u.path == "/auth/logout":
            return self._auth_logout()
        if u.path == "/api/me":
            body, ctype = me_json(self), "application/json; charset=utf-8"
        elif u.path == "/api/journal":
            body, ctype = journal_json(self), "application/json; charset=utf-8"
        elif u.path == "/api/signals":
            body = webapi.get_signals(self, parse_qs(u.query))
            ctype = "application/json; charset=utf-8"
        elif u.path in ("/api/health", "/healthz"):
            body = webapi.get_health(self)
            ctype = "application/json; charset=utf-8"
        elif u.path == "/api/stream":
            # Server-Sent Events — đẩy tín hiệu realtime
            return webapi.stream_sse(self)
        elif u.path == "/api/state":
            q = parse_qs(u.query)
            tf = (q.get("tf") or [None])[0]
            lim = int((q.get("limit") or ["0"])[0] or 0)
            body, ctype = dashboard_json(tf=tf, limit=lim), "application/json; charset=utf-8"
        elif u.path == "/chartlib.js":
            body = (ROOT / "web" / "lightweight-charts.standalone.production.js").read_bytes()
            ctype = "application/javascript; charset=utf-8"
        elif u.path == "/api/bt/run":
            bt_start(u.query)
            body, ctype = bt_json(), "application/json; charset=utf-8"
        elif u.path == "/api/bt":
            body, ctype = bt_json(), "application/json; charset=utf-8"
        elif u.path in ("/", "/index.html"):
            body, ctype = _web_file("index.html")
        else:
            # Các file tĩnh trong web/ (app.js, css, ảnh...)
            name = u.path.lstrip("/")
            f = WEB_DIR / name
            if not f.is_file() or ".." in name:
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                return
            body, ctype = _web_file(name)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ------------------------------------------------------------------
    # OAuth (Google)
    # ------------------------------------------------------------------
    def _redirect(self, location, extra_headers=None):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        for h in (extra_headers or []):
            self.send_header(*h)
        self.end_headers()

    def _auth_google(self):
        """Bắt đầu luồng đăng nhập: redirect tới Google."""
        if not auth.oauth_enabled():
            self._redirect("/login.html?error=oauth_disabled")
            return
        url, _state = auth.build_authorize_url()
        self._redirect(url)

    def _auth_callback(self, q):
        """Google redirect về sau khi user chọn tài khoản."""
        code = (q.get("code") or [None])[0]
        state = (q.get("state") or [None])[0]
        err = (q.get("error") or [None])[0]
        if err:
            self._redirect(f"/login.html?error={quote(err)}")
            return
        user, error = auth.complete_login(code, state, self)
        if not user:
            self._redirect(f"/login.html?error={quote(error or 'login_failed')}")
            return
        token, _sess = auth.login(user["id"], self)
        cookie = auth.set_session_cookie(token, secure=auth.is_secure_request(self))
        self._redirect("/", extra_headers=[("Set-Cookie", cookie)])

    def _auth_logout(self):
        cookie = auth.logout(self)
        self._redirect("/login.html", extra_headers=[("Set-Cookie", cookie)])

    def do_POST(self):
        u = urlparse(self.path)
        allowed = ("/api/onboard", "/api/prefs", "/api/journal", "/api/journal/delete",
                   "/api/channels", "/api/telegram/link",
                   "/telegram/webhook", "/telegram/poll")
        if u.path not in allowed:
            self._send(404, safe_json(dict(ok=False, error="Không có API này")))
            return
        try:
            body, status = handle_user_post(u.path, self)
        except Exception as e:                  # lỗi không lười trước -> 500, không làm sập server
            body, status = safe_json(dict(ok=False, error=repr(e))), 500
        self._send(status, body)

    def _send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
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
        # Ghi tín hiệu vào DB + đẩy vào hàng đợi giao thông báo.
        # Việc gửi thật do worker xử lý -> bot loop không bị chặn bởi mạng.
        self._publish(s, e, tf, now)
        with STATE["lock"]:
            evt = dict(time=now.strftime("%d/%m %H:%M:%S"), tf=tf, mode=s.mode,
                       type=e["type"], text=msg)
            # Thêm metadata cho tiền cảnh báo để web hiển thị panel
            # "Tín hiệu sắp tới" mà không cần parse lại text.
            if e["type"] == "PRE_SIGNAL":
                evt.update(distance=e.get("distance"), band=e.get("band"),
                           side=e.get("side"), price=e.get("price"),
                           n_agree=e.get("n_agree"), atr_len=e.get("atr_len"))
            if e["type"] == "ENTRY_SIGNAL":
                # 3 mức TP gợi ý -> frontend render dạng chip, không cần parse text
                evt.update(side=e.get("side"), price=e.get("price"),
                           sl_st=e.get("sl_st"), tp_options=e.get("tp_options") or [])
            STATE["events"].append(evt)
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(f"{now:%Y-%m-%d %H:%M:%S} | {msg.replace(chr(10), ' / ')}\n")
        except OSError:
            pass

    # Mức sự kiện -> mức cảnh báo trong hệ thống
    _LEVEL_MAP = {"PRE_SIGNAL": "pre", "ENTRY_SIGNAL": "entry",
                  "FILLED": "fill", "EXIT_SIGNAL": "exit", "CLOSED": "exit"}

    def _publish(self, s, e, tf, now):
        """Ghi tín hiệu vào DB và đẩy vào queue thông báo (best-effort)."""
        level = self._LEVEL_MAP.get(e.get("type"))
        if level is None:
            return
        try:
            import user_store as us
            signal_id = us.record_signal(
                tf=int(tf), mode=s.mode, side=int(e.get("side") or 0),
                level=level, price=float(e.get("price") or 0),
                sl_st=e.get("sl_st"), tp=e.get("tp"), distance=e.get("distance"),
                bar_time=e.get("time"), tp_options=e.get("tp_options") or [])
        except Exception as ex:
            print(f"[signal] ghi DB lỗi: {ex}")
            return

        task = dict(
            signal_id=signal_id, level=level, tf=int(tf), mode=s.mode,
            side=int(e.get("side") or 0), price=e.get("price"),
            sl_st=e.get("sl_st"), tp=e.get("tp"), distance=e.get("distance"),
            band=e.get("band"), bar_time=e.get("time"),
            tp_options=e.get("tp_options") or [],
            created_at=now.isoformat() if hasattr(now, "isoformat") else str(now),
        )
        try:
            from notifiers.worker import NotifyWorker
            NotifyWorker.enqueue_signal(task)
        except Exception as ex:
            print(f"[signal] đẩy queue lỗi: {ex}")

    def _refresh_pre(self, tf, bars):
        """Cập nhật danh sách tiền cảnh báo đang 'nóng' cho 1 khung giờ."""
        thr = getattr(CFG, "pre_alert_distance", 0)
        if not thr or float(thr) <= 0 or len(bars) < 2:
            return
        import pre_alert as pa
        i = len(bars) - 1
        for mode in CFG.live_modes:
            s = self.strategies.get((tf, mode))
            if s is None or s.pos is not None:
                continue
            info = pa.nearest_band(bars, i, mode)
            if not info or info["flipped_now"]:
                continue
            if info["distance"] > float(thr):
                continue
            key = f"{tf}|{mode}|{info['side']}"
            with STATE["lock"]:
                STATE["pre"][key] = dict(
                    tf=str(tf), mode=mode, side=info["side"],
                    distance=info["distance"], band=info["band"],
                    price=float(bars["close"].iat[i]), n_agree=info["n_agree"],
                    atr_len=info["atr_len"], time=bars.index[i].strftime("%d/%m %H:%M"),
                    updated=vn_now().strftime("%H:%M:%S"))

    def _prune_pre(self):
        """Xoá các mục PRE đã quá cũ (quá 10 phút không cập nhật)."""
        now = vn_now()
        with STATE["lock"]:
            for k in list(STATE["pre"].keys()):
                m = STATE["pre"][k]
                try:
                    t = datetime.strptime(m["updated"], "%H:%M:%S").time()
                except Exception:
                    continue
                ref = now.replace(hour=t.hour, minute=t.minute, second=t.second)
                if (now - ref).total_seconds() > 600:
                    STATE["pre"].pop(k, None)

    def step(self, now):
        if isinstance(self.provider, FireAntProvider):
            # data_feed đã tự retry + backoff + fallback cache đĩa bên trong.
            import data_feed
            df1 = data_feed.fetch_1m()
            if df1 is None or df1.empty:
                raise ValueError("Nguồn dữ liệu FireAnt trả về rỗng")
        else:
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
        # Lưu bản nến để dùng lại cho backtest / warm-up.
        # data_feed cũng giữ một bản cache riêng (data/vn30f1m_1m_cache.csv).
        # PHẢI reset_index() với index=time: nếu to_csv(index=False) thì cột thời gian
        # sẽ bị mất hoàn toàn, file lưu ra chỉ còn giá.
        try:
            out = df1.copy()
            out.index.name = "time"
            out.reset_index().to_csv(ROOT / "data" / "vn30f1m_fireant_live.csv", index=False)
        except OSError:
            pass
        df1_live = df1[df1.index <= now + timedelta(seconds=3)]
        df1 = df1_live[df1_live.index + timedelta(minutes=1) <= now + timedelta(seconds=3)]   # bỏ nến 1m chưa đóng
        if df1.empty:
            raise ValueError("Chưa có nến 1 phút nào đã đóng trong dữ liệu")
        df1 = df1[df1.index >= df1.index[-1] - timedelta(days=CFG.warmup_days)]
        df1_live = df1_live[df1_live.index >= df1.index[0]]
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
            # Biểu đồ & giá hiện tại: gộp thêm nến đang chạy (realtime) nếu có,
            # còn chiến lược (s.on_bar) vẫn chỉ chạy trên nến đã đóng hoàn toàn.
            bars_live = resample(df1_live, tf)
            bars_live = bars_live[bars_live.index <= now + timedelta(seconds=3)].copy()
            bars_live = add_indicators(bars_live) if len(bars_live) >= warm else bars
            with STATE["lock"]:
                STATE["tf"][str(tf)] = snapshot_tf(tf, bars_live, self.strategies)
                # Cập nhật tiền cảnh báo "đang nóng" (dùng để hiển thị panel
                # "Tín hiệu sắp tới"). Tính lại ở mỗi vòng quét để phản ánh
                # khoảng cách hiện tại, không phụ thuộc AlertGate đã gửi hay chưa.
                self._refresh_pre(tf, bars_live)
        # Dọn các mục PRE quá cũ (không còn trong ngưỡng) ở các tf khác
        self._prune_pre()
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
                                 last_1m=df1_live.index[-1].strftime("%d/%m %H:%M"))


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
                                     idle_reason="Ngoài giờ giao dịch (T2-T6 09:00-11:25, 13:00-14:25)",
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
    ap.add_argument("--source", default=(os.getenv("BOT_SOURCE") or "quantvn").strip().lower(),
                    choices=["quantvn", "fireant", "custom"])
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
        return

    # ---- UI ----
    if a.cmd == "ui":
        STATE["provider"] = prov
        start_dashboard(a.host, a.port)

        # Web container CÓ chạy bot luôn không?
        #   - Render 1 service (đơn giản): mặc định CÓ -> bot + web chung container.
        #   - Render 3 service (render.yaml): đặt BOT_RUN_IN_WEB=0 -> bot chạy
        #     container riêng, web container chỉ phục vụ giao diện/API.
        #   Lý do tách: deploy/restart web không làm gián đoạn tín hiệu.
        run_in_web = os.getenv("BOT_RUN_IN_WEB", "1").strip().lower() not in ("0", "false", "no")
        if not run_in_web:
            print("BOT_RUN_IN_WEB=0 -> container này chỉ phục vụ web/API. "
                  "Bot chạy ở worker riêng.", flush=True)
            _idle_web(a.host, a.port)
            return

    run_live(prov, a.tp)


def _idle_web(host, port):
    """Giữ web server sống mà không chạy bot (bot ở container riêng)."""
    import time as _t
    while True:
        _t.sleep(3600)


if __name__ == "__main__":
    main()
