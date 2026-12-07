#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kênh Telegram — MỘT bot dùng chung cho tất cả user.

Luồng kết nối (deep-link):
    1. User bấm "Kết nối Telegram" trên trang cài đặt.
    2. Server tạo token 1 lần (bảng `telegram_links`) và trả về deep-link:
       https://t.me/<bot>?start=<token>
    3. User bấm link -> Telegram mở bot -> gửi lệnh `/start <token>`.
    4. Telegram gửi webhook POST về /telegram/webhook với chat_id.
    5. Server đối chiếu token -> lưu chat_id vào `alert_channels` + prefs ->
       trả lời "Đã kết nối".

Gửi tin:
    * Dùng Telegram Bot API (`sendMessage`).
    * Retry 3 lần với backoff luỹ tiến khi gặp lỗi mạng / 429 (rate limit).
    * Rate limit nội bộ: tối đa ~25 tin/giây cho cả bot (Telegram cho phép 30).

Cấu hình (biến môi trường):
    TELEGRAM_BOT_TOKEN   - token do @BotFather cấp (bắt buộc)
    TELEGRAM_BOT_USERNAME- username bot, vd: vn30_st_bot (dùng cho deep-link)
    TELEGRAM_WEBHOOK_SECRET - khoá bí mật để xác thực webhook (khuyến nghị)
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .base import Notifier, render_signal_text

# Nạp .env (biến đã có sẵn trong môi trường được ưu tiên)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass

API_BASE = "https://api.telegram.org/bot{token}/{method}"

# Khoảng cách tối thiểu giữa 2 tin nhắn (giây) -> ~25 msg/s
_MIN_INTERVAL = 0.04
_MAX_RETRIES = 3
_RETRY_BACKOFF = (1.5, 3.0, 6.0)


def bot_token():
    return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()


def bot_username():
    return (os.getenv("TELEGRAM_BOT_USERNAME") or "").strip().lstrip("@")


def webhook_secret():
    return (os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()


def telegram_enabled():
    """True nếu đã cấu hình đủ token bot."""
    return bool(bot_token())


# =====================================================================
# Rate limiter toàn cục (dùng chung cho mọi thread gửi tin)
# =====================================================================
class _RateLimiter:
    """Giới hạn tốc độ gửi: không quá 1 tin mỗi `_MIN_INTERVAL` giây."""

    def __init__(self, min_interval=_MIN_INTERVAL):
        self._min = min_interval
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self):
        with self._lock:
            now = time.monotonic()
            delta = now - self._last
            if delta < self._min:
                time.sleep(self._min - delta)
            self._last = time.monotonic()


_limiter = _RateLimiter()


# =====================================================================
# Gọi Bot API
# =====================================================================
def api_call(method, payload=None, timeout=20, retries=_MAX_RETRIES):
    """Gọi 1 method của Telegram Bot API.

    Trả dict kết quả. Ném exception sau khi hết số lần retry.
    """
    token = bot_token()
    if not token:
        raise RuntimeError("Chưa cấu hình TELEGRAM_BOT_TOKEN")
    url = API_BASE.format(token=token, method=method)
    data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
    last_err = None

    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if body.get("ok"):
                return body.get("result")
            desc = body.get("description") or "unknown"
            last_err = RuntimeError(f"Telegram API lỗi: {desc}")
            # Lỗi không retry được (chat không tồn tại, bot bị chặn...)
            if "chat not found" in desc.lower() or "bot was blocked" in desc.lower():
                raise last_err
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                desc = json.loads(raw).get("description", raw)
            except Exception:
                desc = raw
            last_err = RuntimeError(f"Telegram HTTP {e.code}: {desc}")
            if e.code not in (429, 500, 502, 503, 504):
                raise last_err
            # 429 -> chờ theo retry_after nếu có
            if e.code == 429:
                try:
                    retry_after = json.loads(raw).get("parameters", {}).get("retry_after", 0)
                except Exception:
                    retry_after = 0
                time.sleep(max(float(retry_after or 0), _RETRY_BACKOFF[min(attempt, len(_RETRY_BACKOFF) - 1)]))
                continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = RuntimeError(f"Không gọi được Telegram: {e}")

        if attempt < retries - 1:
            time.sleep(_RETRY_BACKOFF[min(attempt, len(_RETRY_BACKOFF) - 1)])

    raise last_err or RuntimeError("Gửi Telegram thất bại")


def send_message(chat_id, text, parse_mode="HTML", disable_notification=False):
    """Gửi 1 tin nhắn tới chat_id. Trả True nếu thành công."""
    if not chat_id:
        return False
    _limiter.wait()
    api_call("sendMessage", {
        "chat_id": str(chat_id),
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
        "disable_notification": bool(disable_notification),
    })
    return True


def set_webhook(url, secret=None):
    """Đăng ký webhook nhận update từ Telegram."""
    payload = {"url": url, "drop_pending_updates": False}
    if secret:
        payload["secret_token"] = secret
    return api_call("setWebhook", payload)


def delete_webhook():
    """Gỡ webhook (chuyển về polling)."""
    return api_call("deleteWebhook", {"drop_pending_updates": False})


def get_updates(offset=-1, timeout=25):
    """Lấy update từ Telegram (dùng khi chạy polling thay webhook)."""
    return api_call("getUpdates", {"offset": offset, "timeout": timeout,
                                   "allowed_updates": ["message"]}) or []


# =====================================================================
# Notifier
# =====================================================================
class TelegramNotifier(Notifier):
    """Gửi tín hiệu qua Telegram Bot API."""

    type = "telegram"

    def enabled(self):
        return telegram_enabled()

    def send(self, signal, user, channel):
        """Gửi tín hiệu tới chat_id của kênh. Trả True nếu thành công."""
        target = (channel or {}).get("target") or ""
        if not target:
            return False
        text = render_signal_text(signal, user)
        try:
            return send_message(target, text)
        except Exception as e:
            # Không ném ra ngoài — worker sẽ ghi log & đánh dấu delivery failed
            print(f"[telegram] gửi thất bại tới {target}: {e}")
            return False


# =====================================================================
# Xử lý webhook (deep-link /start <token>)
# =====================================================================
def parse_start_payload(text):
    """Lấy token trong lệnh `/start <token>`. Trả None nếu không có."""
    if not text:
        return None
    parts = str(text).strip().split()
    if len(parts) >= 2 and parts[0].split("@")[0] == "/start":
        return parts[1].strip()
    return None


def _safe_send(chat_id, text):
    """Gửi tin nhắn, nuốt lỗi (không làm hỏng luồng xử lý update)."""
    try:
        send_message(chat_id, text)
        return True
    except Exception as e:
        print(f"[telegram] không gửi được tin tới {chat_id}: {e}")
        return False


def handle_update(update, db):
    """Xử lý 1 update từ Telegram.

    Args:
        update: dict update của Telegram Bot API.
        db: module `src/db.py` (truyền vào để test được).

    Trả dict kết quả: {"ok": bool, "chat_id": str, "text": str, "error": str}
    """
    result = dict(ok=False, chat_id=None, text=None, error=None)
    if not isinstance(update, dict):
        result["error"] = "update không hợp lệ"
        return result

    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = msg.get("text") or ""
    result["chat_id"] = chat_id or None
    result["text"] = text

    if not chat_id:
        result["error"] = "Không có chat_id"
        return result

    # /start <token> -> liên kết chat_id với user
    token = parse_start_payload(text)
    if token:
        link = db.get_link(token)
        if not link:
            reply = "Liên kết không hợp lệ hoặc đã hết hạn. Vui lòng bấm lại nút Kết nối Telegram."
            _safe_send(chat_id, reply)
            result["error"] = "token không hợp lệ"
            return result

        user_id = link["user_id"]
        db.consume_link(token)

        # Lưu chat_id vào kênh thông báo + prefs
        try:
            db.add_channel(user_id, "telegram", chat_id, enabled=True, min_level="entry")
        except Exception:
            pass
        try:
            db.set_pref("telegram_chat_id", chat_id, user_id=user_id)
        except Exception:
            pass

        user = db.get_user(user_id)
        name = (user or {}).get("name") or "bạn"
        _safe_send(
            chat_id,
            f"✅ <b>Đã kết nối Telegram!</b>\n\n"
            f"Chào {name} — từ giờ bạn sẽ nhận cảnh báo tín hiệu VN30F1M tại đây.\n\n"
            "· <b>PRE</b> — sắp có điểm vào lệnh\n"
            "· <b>ENTRY</b> — tín hiệu vào lệnh (kèm SL, TP)\n"
            "· <b>FILL</b> — đã khớp lệnh\n\n"
            "Bạn có thể đổi mức cảnh báo trong trang Cài đặt."
        )
        result["ok"] = True
        return result

    # /start (không token) -> hướng dẫn
    cmd = text.strip().split()[0].split("@")[0] if text.strip() else ""
    if cmd == "/start":
        _safe_send(
            chat_id,
            "👋 Chào bạn! Để kết nối, hãy mở trang <b>Cài đặt</b> trên website và bấm "
            "<b>Kết nối Telegram</b> — hệ thống sẽ mở lại bot này với đúng mã liên kết."
        )
        result["ok"] = True
        return result

    # Lệnh /id -> hiện chat_id (hỗ trợ chẩn đoán)
    if cmd == "/id":
        _safe_send(chat_id, f"Chat ID của bạn: <code>{chat_id}</code>")
        result["ok"] = True
        return result

    _safe_send(chat_id, "🤖 Bot VN30F1M Supertrend.\nDùng /id để xem chat ID của bạn.")
    result["ok"] = True
    return result
