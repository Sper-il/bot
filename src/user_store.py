#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lớp dữ liệu người dùng — lớp tương thích ngược với API cũ.

Từ bản đa người dùng, toàn bộ truy cận DB đã chuyển sang `src/db.py`
(hỗ trợ cả PostgreSQL lẫn SQLite). Module này giữ lại đúng các hàm cũ
(`get_prefs`, `set_pref`, `add_journal_entry`, ...) để không phải sửa
toàn bộ code gọi cũ, và bổ sung các hàm mới cho luồng OAuth/session.

QUAN TRỌNG:
    * `user_id` giờ là BẮT BUỘC cho mọi thao tác dữ liệu theo user.
    * Với app chạy local 1 người dùng, các hàm cũ vẫn gọi được không cần
      truyền user_id — chúng tự dùng user mặc định (user đầu tiên).
    * DB có thể là PostgreSQL (production) hoặc SQLite (local dev) —
      xem `src/db.py`.

Bảng (xem `migrations/001_init.sql` cho bản Postgres):
    users, user_sessions, user_prefs, alert_channels,
    signals, signal_deliveries, user_journal, bot_health,
    telegram_links, oauth_states
"""
import db as _db

# ---- Re-export các hàm nền tảng ----
backend = _db.backend
is_postgres = _db.is_postgres
database_url = _db.database_url
migrate = _db.migrate
now_iso = _db.now_iso

# ---- users ----
upsert_user = _db.upsert_user
get_user = _db.get_user
get_user_by_sub = _db.get_user_by_sub
get_user_by_email = _db.get_user_by_email
list_users = _db.list_users
count_users = _db.count_users
touch_login = _db.touch_login

# ---- sessions ----
create_session = _db.create_session
get_session = _db.get_session
delete_session = _db.delete_session
delete_sessions_for_user = _db.delete_sessions_for_user
purge_expired_sessions = _db.purge_expired_sessions

# ---- prefs ----
get_prefs = _db.get_prefs
set_pref = _db.set_pref
set_prefs = _db.set_prefs
delete_pref = _db.delete_pref

# ---- alert channels ----
list_channels = _db.list_channels
add_channel = _db.add_channel
update_channel = _db.update_channel
get_channel = _db.get_channel
remove_channel = _db.remove_channel

# ---- signals ----
record_signal = _db.record_signal
get_signal = _db.get_signal
list_signals = _db.list_signals
count_signals = _db.count_signals

# ---- deliveries ----
record_delivery = _db.record_delivery
mark_delivery = _db.mark_delivery
mark_delivery_by_key = _db.mark_delivery_by_key
delivery_exists = _db.delivery_exists
list_deliveries = _db.list_deliveries
pending_deliveries = _db.pending_deliveries

# ---- journal ----
add_journal_entry = _db.add_journal_entry
list_journal = _db.list_journal
get_journal_entry = _db.get_journal_entry
delete_journal_entry = _db.delete_journal_entry

# ---- health / telegram / oauth ----
record_health = _db.record_health
latest_health = _db.latest_health
create_link = _db.create_link
get_link = _db.get_link
consume_link = _db.consume_link
put_state = _db.put_state
pop_state = _db.pop_state

# ---- tương thích cũ ----
create_user = _db.create_user
ensure_user = _db.ensure_user
current_user_id = _db.current_user_id


def db_path():
    """Đường dẫn file SQLite (dùng bởi MCP sqlite server). Chuỗi rỗng nếu đang dùng Postgres."""
    return str(_db.DB_PATH) if not _db.is_postgres() else ""


def get_conn():
    """Tương thích cũ: trả về connection gốc (chỉ có ý nghĩa với SQLite)."""
    return _db._sqlite()


def reset_conn():
    """Đóng lại kết nối (dùng khi test / sau khi file DB bị xoá bên ngoài)."""
    with _db._lock:
        if _db._sqlite_conn is not None:
            try:
                _db._sqlite_conn.close()
            except Exception:
                pass
            _db._sqlite_conn = None


# ------------------------------------------------------------------
# Hàm bọc giữ tương thích với API cũ (user_id tuỳ chọn)
# ------------------------------------------------------------------
def get_prefs_for(user_id):
    """Lấy prefs của 1 user cụ thể (bắt buộc user_id)."""
    return get_prefs(user_id)


def set_prefs_for(mapping, user_id):
    """Lưu nhiều prefs cho 1 user cụ thể."""
    return set_prefs(mapping, user_id)


def add_journal(user_id, opened_at, side, entry=None, exit=None, points=None, note=None):
    """Thêm dòng nhật ký cho user cụ thể."""
    return add_journal_entry(user_id, opened_at, side, entry, exit, points, note)


if __name__ == "__main__":
    # Kiểm tra nhanh: python src/user_store.py
    print("backend:", backend())
    migrate()
    u = ensure_user()
    print("User mặc định:", u)
    set_pref("theme", "dark")
    print("Prefs:", get_prefs())
    print("Users:", count_users(), "| Signals:", count_signals())
