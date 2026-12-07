#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Nguồn nến dùng chung cho nhiều người dùng.

Vì sao cần module này:
    Trong mô hình đa người dùng, chỉ MỘT tiến trình bot được gọi FireAnt.
    Tất cả người dùng dùng chung kết quả này. Như vậy:
      * Chi phí nguồn dữ liệu = 1 lần gọi / 15 giây, không nhân với số user.
      * Không đụng quota FireAnt (đã đo: 5 request liên tiếp, không 429).
      * Tín hiệu luôn nhất quán giữa mọi user (cùng 1 nguồn sự thật).

Cache 2 tầng:
    1. RAM (TTL ngắn, ~20s) — chặn nhiều thread gọi cùng lúc trong 1 vòng quét.
    2. Đĩa (CSV parquet/csv) — dùng lại nếu FireAnt lỗi tạm, để bot không chết.
"""
import os
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

# TTL cache RAM (giây). Bot poll mỗi 10s nên 8s giúp mỗi vòng quét lấy nến mới.
CACHE_TTL = float(os.getenv("DATA_FEED_TTL", "8"))
# Số lần thử lại khi FireAnt trả rỗng (bị throttle) + nghỉ giữa các lần thử.
# FireAnt giới hạn tần suất khá chặt: gọi liên tiếp sẽ bị trả rỗng.
# Nghỉ tăng dần (RETRY_BACKOFF * attempt) cho mỗi lần thử.
MAX_ATTEMPTS = int(os.getenv("DATA_FEED_MAX_ATTEMPTS", "4"))
RETRY_BACKOFF = float(os.getenv("DATA_FEED_RETRY_BACKOFF", "20"))
# Số ngày lịch sử lấy từ FireAnt. Phải >= 3 vì FireAnt trả 0 nến nếu window quá ngắn,
# và cần ~30 ngày để đủ >= 105 nến sau khi gộp khung 5m/15m/1h (warm-up ATR 100).
FETCH_DAYS = int(os.getenv("DATA_FEED_DAYS", "30"))
# Số ngày giữ lịch sử trên đĩa để warm-up + fallback.
KEEP_DAYS = int(os.getenv("DATA_FEED_KEEP_DAYS", "120"))

CACHE_FILE = ROOT / "data" / "vn30f1m_1m_cache.csv"

_lock = threading.Lock()
_cache_df = None          # DataFrame đã chuẩn hoá, index=time
_cache_at = 0.0           # timestamp lần cập nhật gần nhất
_last_error = None


def _to_vn_naive(series) -> pd.Series:
    """Chuyển thời gian về giờ Việt Nam naive (không timezone).

    Lưu ý: fireant_get_bars.fetch_bars() và cache đĩa đã trả về giờ VN naive
    (datetime64[ns] hoặc chuỗi 'YYYY-MM-DD HH:MM:SS' không hậu tố). Nếu ép utc=True
    hoặc gắn 'Z' cho mọi giá trị không hậu tố thì giờ VN bị dịch thêm +7h và
    bị _only_session() lọc bỏ toàn bộ.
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


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hoá về index=time (giờ VN naive), cột open/high/low/close/volume."""
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "time" in df.columns:
        ts = _to_vn_naive(df["time"])
    else:
        ts = _to_vn_naive(pd.Series(df.index, index=df.index))
    df.index = pd.DatetimeIndex(ts, name="time")
    for c in ("open", "high", "low", "close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if "volume" not in df.columns:
        df["volume"] = 0.0
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0)
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[["open", "high", "low", "close", "volume"]]
    return _only_session(df)


# Phiên giao dịch VN30: 09:00-11:25 và 13:00-14:25 (T2-T6).
SESSION_RANGES = ((9 * 60, 11 * 60 + 25), (13 * 60, 14 * 60 + 25))


def _only_session(df: pd.DataFrame) -> pd.DataFrame:
    """Chỉ giữ nến trong phiên giao dịch, bỏ nến rác (ATO/ATC/giờ nghỉ).

    VÌ SAO CẦN:
        Cache trên đĩa có thể chứa nến ngoài phiên do các phiên bản cũ ghi sai
        múi giờ (+7h). Nến ngoài phiên làm ATR/Supertrend tính sai hoàn toàn,
        vì chu kỳ tính (ATR 100) cần nến liên tục đúng nhịp giao dịch.
    """
    if df.empty:
        return df
    mins = df.index.hour * 60 + df.index.minute
    keep = np.zeros(len(df), bool)
    for a, b in SESSION_RANGES:
        keep |= (mins >= a) & (mins < b)
    # Loại luôn cuối tuần (T2-T6)
    keep &= df.index.dayofweek < 5
    return df[keep]


def _read_disk() -> pd.DataFrame:
    """Đọc cache trên đĩa (nếu có)."""
    if not CACHE_FILE.exists():
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    try:
        raw = pd.read_csv(CACHE_FILE)
        if "time" in raw.columns:
            return _normalize(raw)
        return _normalize(raw.set_index("time"))
    except Exception as e:
        print(f"[data_feed] Không đọc được cache đĩa: {e!r}", flush=True)
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])


def _write_disk(df: pd.DataFrame) -> None:
    """Ghi cache đĩa (best-effort, lỗi không được làm sập bot)."""
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        out = df.copy()
        out.index.name = "time"
        out.reset_index().to_csv(CACHE_FILE, index=False)
    except Exception as e:
        print(f"[data_feed] Không ghi được cache đĩa: {e!r}", flush=True)


def _merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Gộp dữ liệu mới vào cũ, ưu tiên nến mới nhất, cắt bớt lịch sử cũ."""
    if old.empty:
        merged = new
    elif new.empty:
        merged = old
    else:
        merged = pd.concat([old, new])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    if KEEP_DAYS > 0 and not merged.empty:
        cutoff = merged.index[-1] - pd.Timedelta(days=float(KEEP_DAYS))
        merged = merged[merged.index >= cutoff]
    return merged


def fetch_1m(force: bool = False, provider=None) -> pd.DataFrame:
    """Trả về DataFrame nến 1m (index=time, giờ VN). Dùng cache RAM nếu còn hạn.

    Args:
        force: bỏ qua cache RAM, ép gọi FireAnt.
        provider: object có hàm fetch_1m() (mặc định tự tạo FireAntProvider).

    Luôn trả về DataFrame (không raise) để bot không chết vì lỗi mạng:
    nếu FireAnt lỗi → dùng nến cũ trên đĩa và báo qua STATE meta.
    """
    global _cache_df, _cache_at, _last_error

    now = time.time()
    with _lock:
        if (not force and _cache_df is not None
                and not _cache_df.empty
                and (now - _cache_at) < CACHE_TTL):
            return _cache_df.copy()

        # --- gọi FireAnt (có retry + backoff: FireAnt hay trả rỗng khi bị throttle) ---
        disk = _read_disk()
        # Khi khởi động lạnh (chưa có cache đĩa), fail nhanh để UI sớm thấy lỗi thay vì treo 2+ phút.
        attempts = 2 if disk.empty else MAX_ATTEMPTS
        backoff = 3.0 if disk.empty else RETRY_BACKOFF
        last_exc = None
        token_override = None
        for attempt in range(attempts):
            try:
                if provider is None:
                    import fireant_get_bars as fg
                    raw = fg.fetch_bars("VN30F1M", days=FETCH_DAYS, token=token_override)
                else:
                    raw = provider.fetch_1m()
                new = _normalize(raw)
                if new.empty:
                    raise RuntimeError("FireAnt trả về 0 nến")
                merged = _merge(disk, new)
                _write_disk(merged)
                _cache_df = merged
                _cache_at = time.time()
                _last_error = None
                return merged.copy()
            except Exception as e:
                last_exc = e
                _last_error = repr(e)
                print(f"[data_feed] Lần thử {attempt + 1}/{attempts} lỗi: {e!r}", flush=True)
                if provider is None and attempt == 0:
                    try:
                        from fireant_get_token import get_token
                        token_override = get_token()
                    except Exception:
                        pass
                if attempt < attempts - 1:
                    # FireAnt giới hạn tần suất: nghỉ luỹ thử, không spam.
                    time.sleep(backoff * (attempt + 1))
                    continue
                break
        print(f"[data_feed] FireAnt lỗi: {last_exc!r}", flush=True)
        # Fallback: nến cũ trên đĩa (không dùng nến rỗng để tránh hiển thị sai)
        if not disk.empty:
            if _cache_df is None or len(disk) > len(_cache_df):
                _cache_df = disk
            return disk.copy()
        raise last_exc


def last_error():
    """Trả về lỗi FireAnt gần nhất (None nếu ổn)."""
    return _last_error


def cache_info():
    """Thông tin cache để hiển thị/ghi log."""
    with _lock:
        return {
            "rows": 0 if _cache_df is None else len(_cache_df),
            "age": round(time.time() - _cache_at, 1) if _cache_at else None,
            "last_error": _last_error,
        }


if __name__ == "__main__":
    df = fetch_1m(force=True)
    print("rows:", len(df))
    if len(df):
        print(df.tail(5).to_string())
        print("first:", df.index[0], "last:", df.index[-1])
    print("cache:", cache_info())
