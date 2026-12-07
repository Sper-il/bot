#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test luồng Telegram deep-link: tạo link -> webhook /start -> lưu chat_id."""
import json
import sys
import urllib.request
import urllib.error

sys.path.insert(0, "src")
import db  # noqa: E402
import user_store as us  # noqa: E402
from notifiers.telegram import handle_update  # noqa: E402

BASE = "http://localhost:8901"


def post(path, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8", "replace"))
    except Exception as e:
        return 0, {"err": repr(e)}


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)


if __name__ == "__main__":
    us.migrate()
    user = us.ensure_user()
    uid = user["id"]
    print(f"user id = {uid}, name = {user.get('name')}")

    # 1. Tạo link liên kết
    token = us.create_link(uid, ttl_minutes=30)
    print(f"token = {token}")
    link = us.get_link(token)
    print(f"link in db: {bool(link)} -> user_id={link['user_id'] if link else None}")

    # 2. Mô phỏng webhook Telegram
    update = {"update_id": 1, "message": {
        "message_id": 1, "chat": {"id": 987654321, "type": "private"},
        "date": 1700000000, "text": f"/start {token}"}}
    res = handle_update(update, db)
    print(f"handle_update -> {res}")

    # 3. Kiểm tra chat_id đã lưu
    chans = us.list_channels(uid)
    print(f"channels: {json.dumps(chans, ensure_ascii=False, default=str)}")
    prefs = us.get_prefs(uid)
    print(f"telegram_chat_id pref = {prefs.get('telegram_chat_id')}")

    # 4. Token phải bị consume (không dùng lại được)
    print(f"token còn dùng được? {bool(us.get_link(token))}  (mong đợi False)")

    # 5. Webhook qua HTTP (nếu server đang chạy)
    code, body = post("/telegram/webhook", {
        "update_id": 2, "message": {"message_id": 2,
                                    "chat": {"id": 111222333, "type": "private"},
                                    "date": 1700000001, "text": "/id"}})
    print(f"POST /telegram/webhook -> {code} {json.dumps(body, ensure_ascii=False)[:200]}")

    code, body = post("/telegram/poll", {})
    print(f"POST /telegram/poll -> {code} {json.dumps(body, ensure_ascii=False)[:200]}")
