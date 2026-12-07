#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Đăng ký webhook Telegram cho bot + kiểm tra cấu hình.

Dùng:
    python src/setup_telegram.py --url https://bot.example.com
    python src/setup_telegram.py --url https://bot.example.com --check

Yêu cầu biến môi trường:
    TELEGRAM_BOT_TOKEN     - token bot (bắt buộc)
    TELEGRAM_WEBHOOK_SECRET - khoá xác thực webhook (khuyến nghị)

Webhook URL = <BASE_URL>/telegram/webhook
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Nạp .env (biến đã có sẵn trong môi trường được ưu tiên)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass

from notifiers.telegram import (  # noqa: E402
    api_call, bot_token, bot_username, delete_webhook, get_updates,
    set_webhook, webhook_secret,
)


def main():
    ap = argparse.ArgumentParser(description="Cấu hình webhook Telegram cho bot VN30F1M")
    ap.add_argument("--url", help="BASE_URL của website, vd https://bot.example.com")
    ap.add_argument("--check", action="store_true", help="Chỉ kiểm tra cấu hình, không đăng ký")
    ap.add_argument("--remove", action="store_true", help="Gỡ webhook (chuyển về polling)")
    args = ap.parse_args()

    if not bot_token():
        print("✗ Chưa đặt TELEGRAM_BOT_TOKEN trong môi trường.")
        print("  Lấy token tại @BotFather -> /newbot -> copy token.")
        return 1

    base = (args.url or os.getenv("BASE_URL") or "http://localhost:8000").rstrip("/")
    webhook_url = base + "/telegram/webhook"

    print(f"Bot token  : {bot_token()[:10]}…")
    print(f"Username   : {bot_username() or '(chưa đặt TELEGRAM_BOT_USERNAME)'}")
    print(f"Webhook URL: {webhook_url}")
    print(f"Secret     : {'đã đặt' if webhook_secret() else '(không đặt — nên đặt!)'}")

    try:
        me = api_call("getMe")
        print(f"\nBot: @{me.get('username')} — {me.get('first_name')}")
        if not bot_username():
            print("→ Hãy đặt TELEGRAM_BOT_USERNAME=%s để tạo deep-link." % me.get("username"))
    except Exception as e:
        print(f"✗ Không gọi được getMe: {e}")
        return 1

    if args.remove:
        delete_webhook()
        print("\n✓ Đã gỡ webhook. Bot sẽ dùng polling.")
        return 0

    if args.check:
        try:
            info = api_call("getWebhookInfo")
            print(f"\nWebhook hiện tại: {info.get('url')}")
            print(f"Pending updates  : {info.get('pending_update_count')}")
            if info.get("last_error_message"):
                print(f"Lỗi gần nhất    : {info['last_error_message']}")
        except Exception as e:
            print(f"✗ Không đọc được webhook info: {e}")
        return 0

    try:
        res = set_webhook(webhook_url, secret=webhook_secret() or None)
    except Exception as e:
        print(f"✗ Đăng ký webhook thất bại: {e}")
        return 1

    if res is True or (isinstance(res, dict) and res.get("ok", True)):
        print(f"\n✓ Đã đăng ký webhook: {webhook_url}")
        print("  Telegram sẽ POST update tới endpoint này khi user gõ /start <token>.")
    else:
        print(f"\n✗ Telegram trả về: {res}")
        return 1

    # Thử lấy update để chắc chắn webhook hoạt động
    try:
        ups = get_updates(timeout=1)
        print(f"  Update đang chờ: {len(ups)}")
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
