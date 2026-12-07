#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SSI FastConnect Market Data provider.

Uses the documented v3 token endpoint, OHLC REST endpoint for warm-up, and
FastConnect market-data WebSocket for live 1m candles. Credentials are read
only from environment variables; no token is persisted or logged.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pandas as pd
import requests

AUTH_URL = os.getenv("SSI_AUTH_URL", "https://api.ssi.com.vn/api/v3/auth/token")
OHLC_URL = os.getenv("SSI_OHLC_URL", "https://api.ssi.com.vn/api/v3/data/ohlc")
WS_URL = os.getenv("SSI_WS_URL", "wss://stream.ssi.com.vn")


class SSIProvider:
    """Persistent SSI stream with REST warm-up and an in-memory candle cache."""

    def __init__(self, symbol="VN30F1M", history_days=None):
        self.symbol = (os.getenv("SSI_SYMBOL") or symbol).strip().upper()
        self.history_days = int(history_days or os.getenv("SSI_HISTORY_DAYS", "90"))
        self.api_key = os.getenv("SSI_API_KEY", "").strip()
        self.api_secret = os.getenv("SSI_API_SECRET", "").strip()
        self.topic = os.getenv("SSI_WS_TOPIC", f"trade.{self.symbol}@1m").strip()
        self._session = requests.Session()
        self._lock = threading.RLock()
        self._bars = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        self._token = None
        self._token_expiry = 0.0
        self._thread = None
        self._stop = threading.Event()
        self._last_error = None
        self._connected = False
        if not self.api_key or not self.api_secret:
            raise ValueError("Thiếu SSI_API_KEY hoặc SSI_API_SECRET trong .env; không thể khởi tạo SSI FastConnect.")

    def _access_token(self, force=False):
        if self._token and not force and time.time() < self._token_expiry - 60:
            return self._token
        response = self._session.post(
            AUTH_URL, json={"apiKey": self.api_key, "apiSecret": self.api_secret},
            headers={"Content-Type": "application/json"}, timeout=15)
        response.raise_for_status()
        payload = response.json()
        token = payload.get("accessToken") or payload.get("access_token")
        if not token:
            raise RuntimeError(f"SSI auth response missing accessToken: {payload}")
        expiry = payload.get("expiresAt") or payload.get("expires_at")
        if expiry:
            expiry = float(expiry)
            if expiry > 1e12:
                expiry /= 1000.0
            elif expiry < 1e9:
                expiry = time.time() + expiry
        else:
            expiry = time.time() + 300
        self._token, self._token_expiry = token, expiry
        return token

    @staticmethod
    def _records(payload):
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("data", "Data", "result", "items", "rows"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
                if isinstance(value, dict):
                    nested = SSIProvider._records(value)
                    if nested:
                        return nested
        return []

    @staticmethod
    def _to_frame(records):
        rows = []
        for item in records:
            if not isinstance(item, dict):
                continue
            low = {str(k).lower(): v for k, v in item.items()}
            stamp = (low.get("time") or low.get("timestamp") or low.get("tradingdate")
                     or low.get("datetime") or low.get("date"))
            if stamp is None:
                continue
            try:
                ts = pd.to_datetime(stamp, errors="raise")
                if getattr(ts, "tzinfo", None) is not None:
                    ts = ts.tz_convert("Asia/Ho_Chi_Minh").tz_localize(None)
                else:
                    # SSI's exchange timestamps are Vietnam local time.
                    ts = ts.tz_localize(None)
                row = {"time": ts}
                for key in ("open", "high", "low", "close", "volume"):
                    val = low.get(key, 0 if key == "volume" else None)
                    row[key] = float(val) if val not in (None, "") else None
                if all(row[k] is not None for k in ("open", "high", "low", "close")):
                    rows.append(row)
            except (TypeError, ValueError):
                continue
        if not rows:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        df = pd.DataFrame(rows).set_index("time").sort_index()
        return df[~df.index.duplicated(keep="last")]

    def _fetch_history(self):
        token = self._access_token()
        end = datetime.now()
        start = end - timedelta(days=self.history_days)
        params = {
            "symbol": self.symbol,
            "from": start.strftime("%Y/%m/%d %H:%M:%S"),
            "to": end.strftime("%Y/%m/%d %H:%M:%S"),
            "timeFrame": "1m",
            "pageIndex": 1,
            "pageSize": 1000,
        }
        frames = []
        for page in range(1, 101):
            params["pageIndex"] = page
            response = self._session.get(
                OHLC_URL, params=params,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                timeout=20)
            response.raise_for_status()
            payload = response.json()
            frame = self._to_frame(self._records(payload))
            if not frame.empty:
                frames.append(frame)
            total = payload.get("pageSize") if isinstance(payload, dict) else None
            if not frame.empty and len(frame) < int(total or params["pageSize"]):
                break
            if not frame.empty and len(frame) < params["pageSize"]:
                break
            if not frame.empty and page > 1 and frame.index.min() <= start:
                break
            if not frame.empty and frame.index.max() >= end - timedelta(minutes=2):
                # Still page through older records: SSI returns newest-first or
                # oldest-first depending on environment; cap prevents runaway.
                pass
            if not self._records(payload):
                break
        if not frames:
            raise RuntimeError(f"SSI không trả nến lịch sử cho symbol={self.symbol}; kiểm tra quyền dữ liệu/mã hợp đồng.")
        df = pd.concat(frames).sort_index()
        return df[~df.index.duplicated(keep="last")]

    def _merge(self, frame):
        if frame is None or frame.empty:
            return
        with self._lock:
            combined = pd.concat([self._bars, frame]).sort_index()
            combined = combined[~combined.index.duplicated(keep="last")]
            cutoff = combined.index.max() - pd.Timedelta(days=max(self.history_days, 10))
            self._bars = combined[combined.index >= cutoff]

    def _handle_message(self, message):
        if isinstance(message, bytes):
            message = message.decode("utf-8", "replace")
        try:
            payload = json.loads(message)
        except (TypeError, ValueError):
            return
        if isinstance(payload, dict):
            method = str(payload.get("type") or payload.get("event") or payload.get("channel") or "").lower()
            if method in ("ping", "heartbeat") or payload.get("method") == "PING":
                return "pong"
            records = self._records(payload)
            if not records:
                data = payload.get("data") or payload.get("Data") or payload.get("payload")
                records = self._records(data) if data is not None else ([payload] if any(
                    k in {str(x).lower() for x in payload} for k in ("open", "tradingdate", "time", "timestamp")) else [])
            frame = self._to_frame(records)
            if not frame.empty:
                self._merge(frame)

    def _stream_loop(self):
        import websocket
        delay = 1.0
        while not self._stop.is_set():
            ws = None
            try:
                token = self._access_token()
                ws = websocket.create_connection(
                    WS_URL, header=[f"Authorization: Bearer {token}"],
                    timeout=30, enable_multithread=True, origin="https://iboard.ssi.com.vn")
                ws.settimeout(30)
                ws.send(json.dumps({"method": "SUBSCRIBE", "channel": "DATA", "topics": [self.topic]}))
                self._connected = True
                self._last_error = None
                delay = 1.0
                last_ping = time.time()
                while not self._stop.is_set():
                    try:
                        message = ws.recv()
                        if message:
                            response = self._handle_message(message)
                            if response == "pong":
                                ws.send(json.dumps({"method": "PONG", "channel": "HEARTBEAT"}))
                    except websocket.WebSocketTimeoutException:
                        if time.time() - last_ping >= 20:
                            ws.send(json.dumps({"method": "PING", "channel": "HEARTBEAT"}))
                            last_ping = time.time()
            except Exception as exc:
                self._last_error = str(exc)
                self._connected = False
                self._stop.wait(delay)
                delay = min(delay * 2, 30.0)
            finally:
                self._connected = False
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        # Historical warm-up is required before enabling a strategy that uses
        # long ATR periods; do not silently start from an empty stream.
        self._merge(self._fetch_history())
        self._thread = threading.Thread(target=self._stream_loop, name="ssi-market-ws", daemon=True)
        self._thread.start()

    def fetch_1m(self):
        if self._thread is None:
            self.start()
        with self._lock:
            if self._bars.empty:
                raise RuntimeError("SSI stream chưa có dữ liệu nến.")
            return self._bars.copy()

    def status(self):
        with self._lock:
            return {"provider": "ssi", "symbol": self.symbol, "connected": self._connected,
                    "rows": len(self._bars), "last_error": self._last_error}

    def close(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
