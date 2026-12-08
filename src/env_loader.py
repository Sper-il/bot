#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Nạp biến môi trường từ file `.env` vào `os.environ`.

Không phụ thuộc `python-dotenv` (để deploy image nhẹ, không cần package ngoài).
Ưu tiên biến đã có sẵn trong môi trường (Docker/CI truyền trực tiếp) — chỉ ghi đè
khi biến chưa tồn tại.

Dùng:
    import env_loader
    env_loader.load_env()
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def env_file() -> Path:
    """File .env sẽ nạp.

    Ưu tiên biến môi trường ``ENV_FILE`` (vd ``ENV_FILE=.env.local``) để chạy
    local với cấu hình khác mà không sửa file `.env` chính.
    """
    override = (os.getenv("ENV_FILE") or "").strip()
    if override:
        p = Path(override)
        if not p.is_absolute():
            p = ROOT / p
        return p
    return ENV_FILE


def _parse(text):
    """Parse nội dung .env -> dict. Bỏ qua comment và dòng trống."""
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if not key:
            continue
        val = val.strip()
        # Bỏ dấu nháy bao ngoài nếu có
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        out[key] = val
    return out


def load_env(path=None):
    """Nạp .env vào os.environ. Biến đã có trong môi trường được giữ nguyên.

    Trả về dict các biến vừa được nạp.
    """
    f = Path(path) if path else env_file()
    if not f.exists():
        return {}
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    loaded = {}
    for key, val in _parse(text).items():
        if key not in os.environ:
            os.environ[key] = val
            loaded[key] = val
    return loaded


def get(key, default=""):
    """Đọc 1 biến môi trường (đã nạp .env nếu cần)."""
    val = os.getenv(key)
    if val is None:
        load_env()
        val = os.getenv(key)
    return val if val is not None else default


if __name__ == "__main__":
    import json
    loaded = load_env()
    # Không in giá trị bí mật ra log
    secret_keys = {"TELEGRAM_BOT_TOKEN", "GOOGLE_CLIENT_SECRET", "SMTP_PASS",
                   "POSTGRES_PASSWORD", "SECRET_KEY", "TELEGRAM_WEBHOOK_SECRET"}
    print(json.dumps({k: ("***" if k in secret_keys else v)
                      for k, v in loaded.items()}, ensure_ascii=False, indent=2))
