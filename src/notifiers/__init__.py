#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Các kênh thông báo cho bot VN30F1M Supertrend.

Kiến trúc:
    notifier (interface)
        ├── telegram.TelegramNotifier  — Bot API, 1 bot cho mọi user
        ├── email.EmailNotifier        — SMTP + template HTML responsive
        └── (thêm kênh mới: Slack, Zalo, Push...)

Mỗi notifier:
    * `send(signal, user, channel)` -> bool : gửi 1 tin nhắn cho 1 kênh.
    * `enabled()` -> bool : kênh có được cấu hình hay không.
    * Không được ném exception ra ngoài — lỗi gửi được worker bắt và ghi log.

Giao diện chuẩn: xem `src/notifiers/base.py`.
"""
try:
    from .base import LEVEL_ORDER, Notifier, level_at_least, render_signal_text
    from .telegram import TelegramNotifier, telegram_enabled
except ImportError:                                    # pragma: no cover
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from base import LEVEL_ORDER, Notifier, level_at_least, render_signal_text
    from telegram import TelegramNotifier, telegram_enabled

__all__ = [
    "LEVEL_ORDER",
    "Notifier",
    "level_at_least",
    "render_signal_text",
    "TelegramNotifier",
    "telegram_enabled",
]
