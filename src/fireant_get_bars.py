#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lấy nến 1m VN30F1M từ FireAnt SignalR (không cần tài khoản).

QUAN TRỌNG — vì sao cần HEADERS:
    FireAnt chặn request không có dấu hiệu trình duyệt. Thiếu header
    User-Agent/Origin/Referer thì GetBars trả về rỗng (không phải lỗi, mà là
    "trả về 0 nến"). Thêm đủ header thì lấy được ~571 nến/ngày trong ~1.1s.

QUAN TRỌNG — vì sao days >= 3:
    FireAnt trả 0 nến nếu khoảng thời gian yêu cầu quá ngắn (< 3 ngày),
    kể cả khi request thành công. Mặc định 5 ngày là mức an toàn.
"""
import argparse
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from signalrcore.hub_connection_builder import HubConnectionBuilder
from signalrcore.helpers import Helpers

ROOT = Path(__file__).resolve().parent.parent   # thư mục gốc dự án

# signalrcore 断线重连时会把 socket 异常打到 stderr（不影响抓数），静音以免刷屏
Helpers.configure_logger(50)

TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiIsIng1dCI6IkdYdExONzViZlZQakdvNERWdjV4QkRITHpnSSIsImtpZCI6IkdYdExONzViZlZQakdvNERWdjV4QkRITHpnSSJ9.eyJpc3MiOiJodHRwczovL2FjY291bnRzLmZpcmVhbnQudm4iLCJhdWQiOiJodHRwczovL2FjY291bnRzLmZpcmVhbnQudm4vcmVzb3VyY2VzIiwiZXhwIjoxODg5NjIyNTMwLCJuYmYiOjE1ODk2MjI1MzAsImNsaWVudF9pZCI6ImZpcmVhbnQudHJhZGVzdGF0aW9uIiwic2NvcGUiOlsiYWNhZGVteS1yZWFkIiwiYWNhZGVteS13cml0ZSIsImFjY291bnRzLXJlYWQiLCJhY2NvdW50cy13cml0ZSIsImJsb2ctcmVhZCIsImNvbXBhbmllcy1yZWFkIiwiZmluYW5jZS1yZWFkIiwiaW5kaXZpZHVhbHMtcmVhZCIsImludmVzdG9wZWRpYS1yZWFkIiwib3JkZXJzLXJlYWQiLCJvcmRlcnMtd3JpdGUiLCJwb3N0cy1yZWFkIiwicG9zdHMtd3JpdGUiLCJzZWFyY2giLCJzeW1ib2xzLXJlYWQiLCJ1c2VyLWRhdGEtcmVhZCIsInVzZXItZGF0YS13cml0ZSIsInVzZXJzLXJlYWQiXSwianRpIjoiMjYxYTZhYWQ2MTQ5Njk1ZmJiYzcwODM5MjM0Njc1NWQifQ.dA5-HVzWv-BRfEiAd24uNBiBxASO-PAyWeWESovZm_hj4aXMAZA1-bWNZeXt88dqogo18AwpDQ-h6gefLPdZSFrG5umC1dVWaeYvUnGm62g4XS29fj6p01dhKNNqrsu5KrhnhdnKYVv9VdmbmqDfWR8wDgglk5cJFqalzq6dJWJInFQEPmUs9BW_Zs8tQDn-i5r4tYq2U8vCdqptXoM7YgPllXaPVDeccC9QNu2Xlp9WUvoROzoQXg25lFub1IYkTrM66gJ6t9fJRZToewCt495WNEOQFa_rwLCZ1QwzvL0iYkONHS_jZ0BOhBCdW9dWSawD6iF1SIQaFROvMDH1rg"
URL = "wss://tradestation.fireant.vn/quote"

# Header giả lập trình duyệt — BẮT BUỘC.
# Thiếu User-Agent/Origin/Referer thì FireAnt trả về 0 nến (không phải lỗi).
# Thêm đủ header thì lấy được ~571 nến/ngày trong ~1.1s.
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Origin": "https://fireant.vn",
    "Referer": "https://fireant.vn/",
    "Accept-Language": "vi,en-US;q=0.9,en;q=0.8",
}

MIN_DAYS = 3          # FireAnt trả 0 nến nến window < 3 ngày
DEFAULT_DAYS = 5     # an toàn, ~571 nến/ngày


def _to_vn_naive(series: pd.Series) -> pd.Series:
    """Chuyển cột thời gian FireAnt về giờ Việt Nam naive (không timezone).

    VÌ SAO CẦN HÀM NÀY:
        FireAnt trả về thời gian KHÔNG ĐỒNG NHẤT về hậu tố giữa các ngày:
          * Ngày đầu (và nến cũ): "2026-12-03T02:00:00Z"  -> có 'Z'
          * Ngày sau:                 "2026-12-04T02:00:00"   -> KHÔNG 'Z'
        NHƯNG CẢ HAI ĐỀU LÀ GIỜ UTC — chỉ khác nhau ở việc có đánh dấu 'Z' hay không.

        Nếu cưỡng ép utc=True cho toàn bộ (như code cũ) thì nhóm KHÔNG 'Z' bị dịch
        thêm +7 giờ -> nến 09:00 biến thành 16:00, nằm ngoài phiên giao dịch,
        dẫn tới dữ liệu rác: nến rải rác khắp 24h, có cả cuối tuần.

    CÁCH SỬA:
        Vì cả hai đều là UTC nên chỉ cần chuẩn hoá về UTC trước, rồi chuyển
        sang giờ VN:
          * Có 'Z'        -> pd.to_datetime(..., utc=True) hiểu sẵn là UTC.
          * Không 'Z'     -> gắn 'Z' (coi là UTC) trước khi parse.
        Kết quả: mọi nến nằm đúng 09:00-11:30 / 13:00-14:30 giờ Việt Nam.
    """
    s = series.astype(str).str.strip()
    # Gắn 'Z' cho các giá trị thiếu hậu tố -> tất cả cùng là UTC.
    s = s.where(s.str.endswith("Z") | s.str.contains(r"[+-]\d{2}:?\d{2}$", regex=True),
                s + "Z")
    ts = pd.to_datetime(s, format="mixed", utc=True)
    return ts.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)


def fetch_bars(symbol="VN30F1M", days=DEFAULT_DAYS, token=None, timeout=15):
    """Trả về DataFrame nến 1m (giờ VN), cột time/open/high/low/close/volume.

    Args:
        symbol: mã hợp đồng, ví dụ "VN30F1M".
        days: số ngày lịch sử lấy. Bị nâng lên tối thiểu MIN_DAYS vì FireAnt
            trả 0 nến nếu khoảng thời gian yêu cầu quá ngắn.
        token: JWT của FireAnt. Mặc định lấy từ biến môi trường FIREANT_TOKEN,
            sau đó tới TOKEN công khai nhúng sẵn.
    """
    token = token or os.getenv("FIREANT_TOKEN", "").strip() or TOKEN
    days = max(int(days or DEFAULT_DAYS), MIN_DAYS)
    conn = (
        HubConnectionBuilder()
        .with_url(URL, options={
            "access_token_factory": lambda: token,
            "verify_ssl": False,
            "headers": dict(HEADERS),
        })
        .build()
    )
    opened = threading.Event()
    done = threading.Event()
    box = {}

    def on_open():
        opened.set()

    def on_result(message):
        if getattr(message, "error", None):
            box["error"] = message.error
        else:
            box["result"] = getattr(message, "result", None)
        done.set()

    def on_error(err):
        box["error"] = err
        opened.set()
        done.set()

    def on_close():
        if "result" not in box and "error" not in box:
            box["error"] = "WebSocket đã đóng trước khi nhận dữ liệu"
        opened.set()
        done.set()

    conn.on_open(on_open)
    conn.on_error(on_error)
    conn.on_close(on_close)
    conn.start()
    try:
        if not opened.wait(min(timeout, 10)):
            raise TimeoutError("Không kết nối được tới FireAnt SignalR")
        if "error" in box:
            raise RuntimeError(f"FireAnt trả lỗi: {box['error']}")
        end = datetime.now() + timedelta(days=1)
        start = end - timedelta(days=days)
        fmt = lambda d: d.strftime("%Y-%m-%d %H:%M:%S")
        conn.send("GetBars", [symbol, "1", fmt(start), fmt(end)], on_invocation=on_result)
        if not done.wait(timeout):
            raise TimeoutError("FireAnt GetBars không phản hồi")
    finally:
        try:
            conn.stop()
        except Exception:
            pass
    if "error" in box:
        raise RuntimeError(f"FireAnt trả lỗi: {box['error']}")
    raw = box.get("result")
    rows = (raw or {}).get("bars") if isinstance(raw, dict) else raw
    if not rows:
        # KHÔNG dùng cache khi API trả rỗng: bảo đảm mọi nến hiển thị đều là dữ liệu thật từ FireAnt.
        raise RuntimeError(
            f"FireAnt GetBars trả về rỗng (days={days}). "
            "Kiểm tra lại HEADERS hoặc thử tăng days."
        )
    df = pd.DataFrame(rows).iloc[:, :6]
    df.columns = ["time", "open", "high", "low", "close", "volume"]
    df["time"] = _to_vn_naive(df["time"])
    return df.astype({"open": float, "high": float, "low": float, "close": float, "volume": float}).sort_values("time").reset_index(drop=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Lấy nến 1m VN30F1M từ FireAnt")
    ap.add_argument("--symbol", default="VN30F1M")
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    df = fetch_bars(a.symbol, a.days)
    print("rows:", len(df))
    if len(df):
        print(df.tail(10).to_string(index=False))
        print("latest:", df["time"].iloc[-1])
    if a.out:
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(p, index=False)
        print("saved:", p.resolve())
