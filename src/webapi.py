#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Các API HTTP phục vụ giao diện đa người dùng.

Tách riêng khỏi `src/vn30_supertrend_bot.py` để file chính không bị phình to.

Bảng API:
    GET  /api/me             -> thông tin user + prefs + kênh thông báo
    GET  /api/journal        -> nhật ký giao dịch của user
    GET  /api/signals        -> lịch sử tín hiệu chung của bot
    GET  /api/health         -> trạng thái bot (health check)
    POST /api/prefs          -> lưu prefs
    POST /api/channels       -> thêm / sửa / xoá kênh thông báo
    POST /api/journal        -> thêm dòng nhật ký
    POST /api/journal/delete -> xoá dòng nhật ký
    POST /api/telegram/link  -> tạo deep-link để nối Telegram
"""
import json
import os
import urllib.parse

import db as _db
import user_store as us
import auth

# Nạp .env (biến đã có sẵn trong môi trường được ưu tiên)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass


# =====================================================================
# Helper
# =====================================================================
def safe_json(payload):
    try:
        return json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    except Exception as e:
        return json.dumps(dict(ok=False, error=repr(e))).encode("utf-8")


def json_body(handler):
    """Đọc và parse JSON body của request."""
    n = int(handler.headers.get("Content-Length") or 0)
    raw = handler.rfile.read(n) if n else b"{}"
    if not raw.strip():
        return {}
    return json.loads(raw.decode("utf-8"))


def current_user_or_401(handler):
    """Trả (user, error_payload)."""
    user = auth.current_user(handler)
    if user is None:
        return None, dict(ok=False, error="Chưa đăng nhập", code="unauthorized")
    return user, None


def telegram_bot_username():
    """Username bot Telegram (không có @)."""
    return (os.getenv("TELEGRAM_BOT_USERNAME") or "").strip().lstrip("@")


def telegram_webhook_secret():
    """Khoá bí mật xác thực webhook Telegram (nếu có đặt)."""
    return (os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()


def telegram_deep_link(token):
    """Tạo link deep-link Telegram kèm token liên kết."""
    user = telegram_bot_username()
    if not user:
        return None
    return f"https://t.me/{user}?start={urllib.parse.quote(token)}"


# =====================================================================
# GET
# =====================================================================
def get_me(handler):
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err)
    return safe_json(dict(
        ok=True,
        user=user,
        prefs=us.get_prefs(user["id"]),
        channels=us.list_channels(user["id"]),
        oauth_enabled=auth.oauth_enabled(),
    ))


def get_journal(handler):
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err)
    return safe_json(dict(ok=True, rows=us.list_journal(user_id=user["id"])))


def get_signals(handler, query):
    """Lịch sử tín hiệu (dùng chung cho mọi user)."""
    try:
        limit = int((query.get("limit") or ["100"])[0] or 100)
    except (TypeError, ValueError):
        limit = 100
    level = (query.get("level") or [None])[0]
    tf = (query.get("tf") or [None])[0]
    try:
        rows = us.list_signals(level=level, limit=limit)
    except Exception as e:
        return safe_json(dict(ok=False, error=repr(e)))
    if tf:
        try:
            rows = [r for r in rows if str(r.get("tf")) == str(tf)]
        except Exception:
            pass
    return safe_json(dict(ok=True, rows=rows))


def get_health(handler):
    """Trạng thái bot — dùng cho monitor + healthcheck của Docker."""
    try:
        h = us.latest_health() or {}
    except Exception as e:
        h = dict(error=repr(e))
    try:
        counts = dict(
            users=us.count_users(),
            signals=us.count_signals(),
        )
    except Exception:
        counts = {}
    payload = dict(ok=True, health=h, counts=counts, backend=us.backend())
    return safe_json(payload)


def stream_sse(handler):
    """Server-Sent Events: đẩy tín hiệu mới tới client đang mở trang.

    Giao thức:
        event: signal     -> 1 tín hiệu mới
        event: pre        -> cập nhật danh sách tiền cảnh báo đang nóng
        event: ping       -> giữ kết nối sống (mỗi 20s)

    Client dùng `EventSource('/api/stream')` — không cần poll 3s.
    """
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-cache, no-transform")
    handler.send_header("Connection", "keep-alive")
    handler.send_header("X-Accel-Buffering", "no")     # nginx không buffer
    handler.end_headers()

    import time as _t
    last_event_id = None
    last_ping = 0.0

    try:
        while True:
            try:
                import vn30_supertrend_bot as bot
                state = bot.STATE
            except Exception:
                state = {"lock": None, "events": [], "pre": {}}

            # --- Tín hiệu mới ---
            try:
                with state["lock"]:
                    events = list(state["events"])
            except Exception:
                events = []
            if events:
                newest = events[-1]
                nid = f"{newest.get('time')}|{newest.get('type')}|{newest.get('tf')}"
                if nid != last_event_id:
                    last_event_id = nid
                    payload = json.dumps(newest, ensure_ascii=False, default=str)
                    handler.wfile.write(f"event: signal\ndata: {payload}\n\n".encode("utf-8"))
                    handler.wfile.flush()

            # --- Panel tiền cảnh báo ---
            try:
                with state["lock"]:
                    pre = dict(state.get("pre") or {})
            except Exception:
                pre = {}
            pre_payload = json.dumps(pre, ensure_ascii=False, default=str)
            if pre_payload != getattr(stream_sse, "_last_pre", None):
                stream_sse._last_pre = pre_payload
                handler.wfile.write(f"event: pre\ndata: {pre_payload}\n\n".encode("utf-8"))
                handler.wfile.flush()

            # --- Ping giữ kết nối ---
            now = _t.time()
            if now - last_ping > 20:
                last_ping = now
                handler.wfile.write(b"event: ping\ndata: {}\n\n")
                handler.wfile.flush()

            _t.sleep(1.0)
    except (BrokenPipeError, ConnectionResetError):
        pass
    except Exception:
        pass


# =====================================================================
# POST
# =====================================================================
def post_prefs(handler, data):
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err), 401
    items = data.get("prefs")
    if items is None:
        key, value = data.get("key"), data.get("value")
        if not key:
            return safe_json(dict(ok=False, error="Thiếu khoá preference")), 400
        us.set_pref(key, value, user_id=user["id"])
    else:
        if not isinstance(items, dict):
            return safe_json(dict(ok=False, error="'prefs' phải là object")), 400
        us.set_prefs(items, user_id=user["id"])
    return safe_json(dict(ok=True, prefs=us.get_prefs(user["id"]))), 200


def post_channels(handler, data):
    """Thêm / sửa / xoá kênh thông báo."""
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err), 401
    uid = user["id"]

    # --- Xoá ---
    if data.get("remove"):
        try:
            cid = int(data.get("id"))
        except (TypeError, ValueError):
            return safe_json(dict(ok=False, error="Thiếu id kênh")), 400
        ch = us.get_channel(cid)
        if not ch or int(ch.get("user_id")) != int(uid):
            return safe_json(dict(ok=False, error="Không tìm thấy kênh")), 404
        us.remove_channel(cid, user_id=uid)
        return safe_json(dict(ok=True)), 200

    # --- Sửa ---
    if data.get("id") is not None:
        try:
            cid = int(data.get("id"))
        except (TypeError, ValueError):
            return safe_json(dict(ok=False, error="id kênh không hợp lệ")), 400
        ch = us.get_channel(cid)
        if not ch or int(ch.get("user_id")) != int(uid):
            return safe_json(dict(ok=False, error="Không tìm thấy kênh")), 404
        min_level = data.get("min_level")
        if min_level and min_level not in ("pre", "entry", "fill"):
            return safe_json(dict(ok=False, error="Mức cảnh báo không hợp lệ")), 400
        updated = us.update_channel(cid, enabled=data.get("enabled"),
                                    min_level=min_level, target=data.get("target"))
        return safe_json(dict(ok=True, channel=updated)), 200

    # --- Thêm mới ---
    ctype = (data.get("type") or "").strip().lower()
    target = (data.get("target") or "").strip()
    if ctype not in ("telegram", "email"):
        return safe_json(dict(ok=False, error="type phải là 'telegram' hoặc 'email'")), 400
    if not target:
        return safe_json(dict(ok=False, error="Thiếu target")), 400
    if ctype == "email" and "@" not in target:
        return safe_json(dict(ok=False, error="Địa chỉ email không hợp lệ")), 400
    min_level = data.get("min_level") or "entry"
    if min_level not in ("pre", "entry", "fill"):
        min_level = "entry"
    try:
        ch = us.add_channel(uid, ctype, target, enabled=True, min_level=min_level)
    except ValueError as e:
        return safe_json(dict(ok=False, error=str(e))), 400
    return safe_json(dict(ok=True, channel=ch)), 200


def post_journal(handler, data):
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err), 401
    row = us.add_journal_entry(
        opened_at=data.get("opened_at"), side=data.get("side"),
        entry=data.get("entry"), exit=data.get("exit"),
        points=data.get("points"), note=data.get("note"),
        closed_at=data.get("closed_at"), user_id=user["id"])
    return safe_json(dict(ok=True, entry=row)), 200


def post_journal_delete(handler, data):
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err), 401
    try:
        eid = int(data.get("id"))
    except (TypeError, ValueError):
        return safe_json(dict(ok=False, error="Thiếu id lệnh")), 400
    us.delete_journal_entry(eid, user_id=user["id"])
    return safe_json(dict(ok=True)), 200


def post_telegram_link(handler, data):
    """Tạo token liên kết 1 lần + deep-link Telegram.

    Người dùng bấm link -> mở Telegram -> gõ /start <token>
    -> webhook của bot gửi chat_id về -> server lưu chat_id vào DB.
    """
    user, err = current_user_or_401(handler)
    if err:
        return safe_json(err), 401
    token = us.create_link(user["id"], ttl_minutes=30)
    url = telegram_deep_link(token)
    if not url:
        return safe_json(dict(
            ok=False,
            error="Chưa cấu hình TELEGRAM_BOT_USERNAME (hoặc TELEGRAM_BOT_TOKEN). "
                  "Quản trị viên cần đặt biến môi trường này.",
        )), 503
    return safe_json(dict(ok=True, url=url, token=token)), 200


# =====================================================================
# Telegram webhook
# =====================================================================
def post_telegram_webhook(handler, data):
    """Nhận update từ Telegram Bot API (deep-link /start <token>).

    Xác thực bằng `X-Telegram-Bot-Api-Secret-Token` nếu có đặt.
    """
    secret = telegram_webhook_secret()
    if secret:
        got = handler.headers.get("X-Telegram-Bot-Api-Secret-Token") or ""
        if got != secret:
            return safe_json(dict(ok=False, error="Secret token không hợp lệ")), 403

    if not isinstance(data, dict):
        return safe_json(dict(ok=False, error="Payload không hợp lệ")), 400

    try:
        from notifiers.telegram import handle_update
        res = handle_update(data, _db)
    except Exception as e:
        return safe_json(dict(ok=False, error=repr(e))), 500
    return safe_json(dict(ok=True, result=res)), 200


def post_telegram_poll(handler, data):
    """Poll các update chưa xử lý (dùng khi không chạy webhook)."""
    try:
        from notifiers.telegram import get_updates
        updates = get_updates()
    except Exception as e:
        return safe_json(dict(ok=False, error=repr(e))), 502
    handled = []
    for u in updates:
        try:
            from notifiers.telegram import handle_update
            handled.append(handle_update(u, _db))
        except Exception as e:
            handled.append(dict(ok=False, error=repr(e)))
    return safe_json(dict(ok=True, count=len(handled), results=handled)), 200
