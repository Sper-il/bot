#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Xác thực người dùng: Google OAuth + session cookie.

Luồng đăng nhập:
    1. Người dùng bấm "Đăng nhập bằng Google" -> GET /auth/google
    2. Server sinh `state` (lưu vào DB để chống CSRF) rồi redirect tới
       https://accounts.google.com/o/oauth2/v2/auth?...&state=...
    3. Google redirect về GET /auth/google/callback?code=...&state=...
    4. Server đổi `code` lấy token, verify ID token, tạo session, set cookie,
       redirect về /.

Session:
    * Cookie `sid` — httpOnly, SameSite=Lax, Secure (khi chạy qua HTTPS).
    * DB chỉ lưu SHA-256 của token, không lưu token gốc.
    * Hết hạn sau 30 ngày (SESSION_TTL_DAYS).

Cấu hình (biến môi trường):
    GOOGLE_CLIENT_ID      - Bắt buộc để bật OAuth
    GOOGLE_CLIENT_SECRET  - Bắt buộc để bật OAuth
    GOOGLE_REDIRECT_URI  - mặc định: <BASE_URL>/auth/google/callback
    BASE_URL              - mặc định: http://localhost:8000
    OAUTH_DISABLED=1      - tắt OAuth (chạy local 1 người dùng, dùng user mặc định)

Nếu thiếu cấu hình, `oauth_enabled()` trả False và app chạy ở chế độ
"local single-user" (tự tạo user mặc định) — thuận tiện cho dev.
"""
import json
import os
import secrets
import time
import urllib.parse
import urllib.request
from http.cookies import SimpleCookie

import db as _db

COOKIE_NAME = "sid"
SESSION_TTL_DAYS = 30

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

SCOPES = "openid email profile"


def base_url():
    return (os.getenv("BASE_URL") or "http://localhost:8000").rstrip("/")


def redirect_uri():
    return (os.getenv("GOOGLE_REDIRECT_URI") or (base_url() + "/auth/google/callback")).strip()


def client_id():
    return (os.getenv("GOOGLE_CLIENT_ID") or "").strip()


def client_secret():
    return (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()


def oauth_enabled():
    """True nếu đã cấu hình đủ để chạy OAuth."""
    if (os.getenv("OAUTH_DISABLED") or "").strip() in ("1", "true", "yes"):
        return False
    return bool(client_id() and client_secret())


# =====================================================================
# Đọc cookie / tạo header
# =====================================================================
def parse_cookies(header_value):
    """Parse header Cookie -> dict {name: value}."""
    out = {}
    if not header_value:
        return out
    try:
        sc = SimpleCookie()
        sc.load(header_value)
        for k, morsel in sc.items():
            out[k] = morsel.value
    except Exception:
        # Fallback thủ công cho header lạ
        for part in header_value.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def session_token_from(handler):
    """Lấy token session từ request (cookie `sid`)."""
    cookies = parse_cookies(handler.headers.get("Cookie"))
    return cookies.get(COOKIE_NAME)


def set_session_cookie(token, secure=True, max_age=None):
    """Tạo header Set-Cookie cho session."""
    max_age = max_age if max_age is not None else SESSION_TTL_DAYS * 86400
    parts = [
        f"{COOKIE_NAME}={token}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={max_age}",
    ]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def clear_session_cookie(secure=True):
    parts = [f"{COOKIE_NAME}=", "Path=/", "HttpOnly", "SameSite=Lax", "Max-Age=0"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def is_secure_request(handler):
    """HTTPS không? (Nginx sẽ set header X-Forwarded-Proto)"""
    if handler.headers.get("X-Forwarded-Proto", "").lower() == "https":
        return True
    return base_url().startswith("https://")


# =====================================================================
# Session
# =====================================================================
def current_user(handler):
    """Trả về dict user đang đăng nhập, hoặc None.

    Nếu OAuth chưa bật (chạy local), trả về user mặc định để app vẫn dùng được.
    """
    token = session_token_from(handler)
    if token:
        sess = _db.get_session(token)
        if sess:
            user = _db.get_user(sess["user_id"])
            if user and user.get("is_active", 1):
                return user
    if not oauth_enabled():
        # Chế độ local: dùng user mặc định
        return _db.ensure_user()
    return None


def require_user(handler):
    """Trả (user, error_response). Nếu chưa đăng nhập thì error_response là dict JSON."""
    user = current_user(handler)
    if user:
        return user, None
    return None, dict(ok=False, error="Chưa đăng nhập", code="unauthorized")


def login(user_id, handler=None):
    """Tạo session cho user, trả (token, session)."""
    ua = None
    ip = None
    if handler is not None:
        ua = handler.headers.get("User-Agent")
        ip = handler.client_address[0] if getattr(handler, "client_address", None) else None
    return _db.create_session(user_id, user_agent=ua, ip_address=ip)


def logout(handler):
    """Xoá session hiện tại. Trả header Set-Cookie để xoá cookie."""
    token = session_token_from(handler)
    if token:
        _db.delete_session(token)
    return clear_session_cookie(secure=is_secure_request(handler))


# =====================================================================
# Google OAuth
# =====================================================================
def build_authorize_url(state=None):
    """Tạo URL redirect tới Google."""
    if state is None:
        state = _db.put_state()
    params = {
        "client_id": client_id(),
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",
        "prompt": "select_account",
        "state": state,
    }
    return GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params), state


def exchange_code(code):
    """Đổi authorization code lấy access token + id token."""
    data = urllib.parse.urlencode({
        "code": code,
        "client_id": client_id(),
        "client_secret": client_secret(),
        "redirect_uri": redirect_uri(),
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(
        GOOGLE_TOKEN_URL, data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_userinfo(access_token):
    """Lấy thông tin user từ Google (dùng access token)."""
    req = urllib.request.Request(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def verify_id_token(id_token):
    """Verify và decode ID token của Google.

    Ưu tiên dùng `google.oauth2.id_token` nếu cài (verify chữ ký + issuer).
    Nếu không có, trả None để caller fallback sang userinfo endpoint
    (vẫn an toàn vì access token đã được đổi bằng client_secret).
    """
    try:
        import requests
        from google.oauth2 import id_token as g_id_token
        return g_id_token.verify_oauth2_token(
            id_token, requests, client_id(), clock_skew_in_seconds=60)
    except ImportError:
        return None
    except Exception:
        # Token sai/chữ ký hỏng -> caller sẽ fallback sang userinfo
        return None


def complete_login(code, state, handler=None):
    """Xử lý callback: trả (user, error_message).

    - Kiểm tra `state` (chống CSRF) — state phải tồn tại trong DB và chưa dùng.
    - Đổi code -> token.
    - Lấy thông tin user -> upsert vào DB.
    """
    if not code:
        return None, "Thiếu mã xác thực"
    if not _db.pop_state(state or ""):
        return None, "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng thử lại."

    try:
        tok = exchange_code(code)
    except Exception as e:
        return None, f"Không đổi được mã xác thực: {e}"

    info = None
    id_token = tok.get("id_token")
    if id_token:
        info = verify_id_token(id_token)
    if not info and tok.get("access_token"):
        try:
            info = fetch_userinfo(tok["access_token"])
        except Exception as e:
            return None, f"Không lấy được thông tin tài khoản: {e}"
    if not info:
        return None, "Không xác thực được thông tin tài khoản Google"

    sub = info.get("sub")
    if not sub:
        return None, "Google không trả về định danh người dùng (sub)"

    user = _db.upsert_user(
        google_sub=sub,
        email=info.get("email"),
        name=info.get("name") or info.get("email"),
        avatar_url=info.get("picture"),
        email_verified=bool(info.get("email_verified")),
    )
    _db.touch_login(user["id"])
    # Xoá session cũ (nếu có) để tránh tích tụ session
    if handler is not None:
        old = session_token_from(handler)
        if old:
            _db.delete_session(old)
    return user, None


if __name__ == "__main__":
    print("oauth_enabled:", oauth_enabled())
    print("redirect_uri:", redirect_uri())
    if oauth_enabled():
        url, st = build_authorize_url()
        print("authorize url:", url[:120], "...")
