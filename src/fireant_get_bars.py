#!/usr/bin/env python3
"""Lấy nến 1m VN30F1M từ FireAnt SignalR (không cần tài khoản)."""
import argparse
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


def fetch_bars(symbol="VN30F1M", days=5, token=TOKEN, timeout=30):
    """Trả về DataFrame nến 1m (giờ VN), cột time/open/high/low/close/volume."""
    conn = (
        HubConnectionBuilder()
        .with_url(URL, options={"access_token_factory": lambda: token, "verify_ssl": False})
        .build()
    )
    done = threading.Event()
    box = {}

    def on_result(message):
        if getattr(message, "error", None):
            box["error"] = message.error
        else:
            box["result"] = getattr(message, "result", None)
        done.set()

    def on_error(err):
        box["error"] = err
        done.set()

    conn.on_error(on_error)
    conn.start()
    try:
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
        cache = ROOT / "data" / "vn30f1m_fireant_live.csv"
        if cache.exists():
            cached = pd.read_csv(cache)
            if not cached.empty and "time" in cached.columns:
                return cached[cached["time"] <= datetime.now().strftime("%Y-%m-%d %H:%M:%S")].tail(5000).reset_index(drop=True)
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume"])
    df = pd.DataFrame(rows).iloc[:, :6]
    df.columns = ["time", "open", "high", "low", "close", "volume"]
    df["time"] = pd.to_datetime(df["time"], utc=True, format="mixed").dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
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
