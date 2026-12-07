#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lớp truy cập cơ sở dữ liệu cho bản đa người dùng.

Hỗ trợ HAI backend, chọn tự động theo biến môi trường:

    DATABASE_URL=postgresql://user:pass@host:5432/db   -> PostgreSQL (production)
    (không set)                                          -> SQLite file (local dev)

Lý do hỗ trợ cả hai:
    * Chạy local/lập trình không cần dựng Postgres.
    * Deploy production dùng Postgres để nhiều user + nhiều tiến trình cùng truy cập.

API công khai dùng chung cho cả 2 backend (không phụ thuộc SQL dialect):
    users:    upsert_user, get_user, get_user_by_sub, list_users, touch_login
    sessions: create_session, get_session, delete_session, purge_expired
    prefs:    get_prefs, set_pref, set_prefs, delete_pref
    channels: list_channels, add_channel, update_channel, remove_channel
    signals:  record_signal, list_signals, get_signal
    deliveries: record_delivery, mark_delivery, list_deliveries, pending_deliveries
    journal:  add_journal_entry, list_journal, delete_journal_entry
    health:   record_health, latest_health
    telegram: create_link, get_link, consume_link
    oauth:    put_state, pop_state

Cài đặt Postgres:  pip install "psycopg[binary]>=3.1"
"""
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Nạp .env (biến đã có sẵn trong môi trường được ưu tiên)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "user.db"
MIGRATIONS_DIR = ROOT / "migrations"

_lock = threading.RLock()
_pg_pool = None
_sqlite_conn = None
_backend = None


# =====================================================================
# Backend detection
# =====================================================================
def database_url():
    return (os.getenv("DATABASE_URL") or "").strip()


def backend():
    """'postgres' hoặc 'sqlite'."""
    global _backend
    if _backend is None:
        url = database_url()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        _backend = "postgres" if url.startswith("postgresql://") else "sqlite"
    return _backend


def is_postgres():
    return backend() == "postgres"


# =====================================================================
# Thời gian
# =====================================================================
def now_utc():
    """Thời gian hiện tại (UTC, tz-aware)."""
    return datetime.now(timezone.utc)


def now_iso():
    """Giờ Việt Nam (UTC+7) dạng ISO, giống hàm vn_now() của bot."""
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None).isoformat(timespec="seconds")


def _iso(dt):
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _hash_token(token):
    """SHA-256 của session token (lưu hash, không lưu token gốc)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# =====================================================================
# Kết nối
# =====================================================================
def _pg_conn():
    """Lấy kết nối Postgres (psycopg3)."""
    global _pg_pool
    if _pg_pool is None:
        try:
            import psycopg
            from psycopg_pool import ConnectionPool
        except ImportError as e:
            raise RuntimeError(
                "Thiếu thư viện psycopg. Cài bằng: pip install \"psycopg[binary,pool]>=3.1\""
            ) from e
        url = database_url()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        _pg_pool = ConnectionPool(url, min_size=1, max_size=10, open=True, timeout=10)
    return _pg_pool.connection()


def _sqlite():
    global _sqlite_conn
    if _sqlite_conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _sqlite_conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=15)
        _sqlite_conn.row_factory = sqlite3.Row
        _sqlite_conn.execute("PRAGMA foreign_keys = ON")
        _sqlite_conn.execute("PRAGMA journal_mode = WAL")
        _sqlite_conn.executescript(SQLITE_SCHEMA)
        _sqlite_conn.commit()
        _sqlite_migrate_legacy()
    return _sqlite_conn


def _sqlite_migrate_legacy():
    """Nâng cấp DB SQLite cũ (từ user_store.py) sang schema đa người dùng.

    DB cũ có bảng `users` (id, name, email, created_at, onboarded_at) và
    `preferences` (user_id, key, value). Bảng `users` xung đột cột `google_sub`
    nên phải tạo lại bảng và chuyển dữ liệu sang.

    Lưu ý: SQLite không đổi được FK target khi RENAME TABLE, nên các bảng
    con (user_prefs, user_sessions...) có thể vẫn trỏ tới bảng legacy.
    Vì vậy ta dọn sạch các bảng con trước rồi tạo lại từ đầu.
    """
    conn = _sqlite_conn
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    # Tắt FK trong lúc migrate: bảng mới đã có FK tới users, bảng cũ thì không.
    conn.execute("PRAGMA foreign_keys = OFF")

    # --- Bước 0: dọn bảng con nếu đang trỏ tới bảng legacy ---
    for child in ("user_sessions", "user_prefs", "alert_channels",
                  "signal_deliveries", "user_journal", "telegram_links"):
        if child in tables:
            fk = conn.execute(f"PRAGMA foreign_key_list({child})").fetchall()
            if any(str(r[2]).endswith("_legacy") for r in fk):
                conn.execute(f"DROP TABLE {child}")
                tables.discard(child)

    # --- users: nếu thiếu cột google_sub thì tạo lại bảng ---
    if "users" in tables:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "google_sub" not in cols:
            conn.execute("ALTER TABLE users RENAME TO users_legacy")
            conn.executescript(SQLITE_SCHEMA)
            old_cols = {r[1] for r in conn.execute("PRAGMA table_info(users_legacy)").fetchall()}
            keep = [c for c in ("id", "name", "email", "created_at") if c in old_cols]
            if keep:
                collist = ", ".join(keep)
                rows = conn.execute(f"SELECT {collist} FROM users_legacy").fetchall()
                for r in rows:
                    sub = "legacy:" + hashlib.sha256(
                        f"{r['id'] if 'id' in r.keys() else ''}:{r['name']}".encode()).hexdigest()[:24]
                    try:
                        conn.execute(
                            "INSERT INTO users (google_sub, email, name, created_at, last_login_at) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (sub, r["email"] if "email" in old_cols else None,
                             r["name"] if "name" in old_cols else None,
                             r["created_at"] if "created_at" in old_cols else _iso(now_utc()),
                             _iso(now_utc())))
                    except sqlite3.IntegrityError:
                        pass
            conn.execute("DROP TABLE users_legacy")
            conn.commit()
            tables.discard("users_legacy")

    # --- preferences (cũ) -> user_prefs (mới) ---
    if "preferences" in tables:
        conn.execute("ALTER TABLE preferences RENAME TO preferences_legacy")
        conn.executescript(SQLITE_SCHEMA)
        old_cols = {r[1] for r in conn.execute("PRAGMA table_info(preferences_legacy)").fetchall()}
        if {"user_id", "key", "value"} <= old_cols:
            rows = conn.execute("SELECT user_id, key, value FROM preferences_legacy").fetchall()
            for r in rows:
                try:
                    conn.execute(
                        "INSERT INTO user_prefs (user_id, key, value, updated_at) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value",
                        (r["user_id"], r["key"], r["value"], _iso(now_utc())))
                except sqlite3.IntegrityError:
                    pass
        conn.execute("DROP TABLE preferences_legacy")
        conn.commit()

    # --- trade_journal (cũ) -> user_journal (mới) ---
    if "trade_journal" in tables:
        conn.execute("ALTER TABLE trade_journal RENAME TO trade_journal_legacy")
        conn.executescript(SQLITE_SCHEMA)
        old_cols = {r[1] for r in conn.execute("PRAGMA table_info(trade_journal_legacy)").fetchall()}
        keep = [c for c in ("user_id", "opened_at", "closed_at", "side", "entry", "exit",
                            "points", "note", "created_at") if c in old_cols]
        if keep:
            collist = ", ".join(keep)
            rows = conn.execute(f"SELECT {collist} FROM trade_journal_legacy").fetchall()
            for r in rows:
                try:
                    conn.execute(
                        f"INSERT INTO user_journal ({collist}) VALUES ({', '.join('?' * len(keep))})",
                        tuple(r[c] for c in keep))
                except sqlite3.IntegrityError:
                    pass
        conn.execute("DROP TABLE trade_journal_legacy")
        conn.commit()

    # --- Luôn đảm bảo đủ bảng + index (idempotent) ---
    conn.executescript(SQLITE_SCHEMA)
    conn.commit()

    conn.execute("PRAGMA foreign_keys = ON")


# =====================================================================
# Thực thi truy vấn (abstract hoá dialect)
# =====================================================================
def _q(sql_pg, sql_sqlite=None, args=None):
    """Chạy 1 câu lệnh, trả về list[dict].

    Dùng ? cho Postgres và ? cho SQLite để dùng chung 1 dạng placeholder —
    psycopg3 hỗ trợ cả hai? Không: psycopg3 dùng %s.
    Vì vậy ta dùng qmark -> psycopg3 KHÔNG hỗ trợ, nên ta dịch thủ công.
    """
    args = tuple(args or ())
    if is_postgres():
        sql = sql_pg
        if "%s" not in sql and "?" in sql:
            sql = sql.replace("?", "%s")
        with _lock:
            with _pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, args)
                    if cur.description:
                        cols = [c[0] for c in cur.description]
                        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                    else:
                        rows = []
                    conn.commit()
                    return rows
    sql = sql_sqlite if sql_sqlite is not None else sql_pg
    sql = sql.replace("%s", "?")
    with _lock:
        conn = _sqlite()
        cur = conn.execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()
        return rows


def _exec(sql_pg, sql_sqlite=None, args=None):
    """Chạy lệnh ghi, trả về số hàng bị ảnh hưởng."""
    return len(_q(sql_pg, sql_sqlite, args))


def _last_id(sql_pg, sql_sqlite=None, args=None):
    """Chạy lệnh INSERT và trả về id của bản ghi mới."""
    if is_postgres():
        with _lock:
            with _pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql_pg, tuple(args or ()))
                    conn.commit()
                    if cur.description:
                        row = cur.fetchone()
                        return row[0] if row else None
                    return None
    with _lock:
        conn = _sqlite()
        cur = conn.execute(sql_sqlite or sql_pg, tuple(args or ()))
        conn.commit()
        return cur.lastrowid


# =====================================================================
# Schema
# =====================================================================
SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  google_sub TEXT NOT NULL UNIQUE,
  email TEXT, name TEXT, avatar_url TEXT,
  email_verified INTEGER NOT NULL DEFAULT 0,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS user_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL UNIQUE, user_agent TEXT, ip_address TEXT,
  expires_at TEXT NOT NULL, created_at TEXT NOT NULL, last_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS user_prefs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key TEXT NOT NULL, value TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(user_id, key)
);
CREATE TABLE IF NOT EXISTS alert_channels (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL, target TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1, min_level TEXT NOT NULL DEFAULT 'entry',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(user_id, type, target)
);
CREATE TABLE IF NOT EXISTS signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tf INTEGER NOT NULL, mode TEXT NOT NULL, side INTEGER NOT NULL, level TEXT NOT NULL,
  price REAL NOT NULL, sl_st REAL, tp REAL, distance REAL,
  tp_options TEXT,                    -- JSON: 3 muc TP goi y (rr / swing / prev_st)
  bar_time TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE(tf, mode, side, level, bar_time)
);
CREATE TABLE IF NOT EXISTS signal_deliveries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  signal_id INTEGER NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel_id INTEGER NOT NULL REFERENCES alert_channels(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'pending', error TEXT, sent_at TEXT, created_at TEXT NOT NULL,
  UNIQUE(signal_id, user_id, channel_id)
);
CREATE TABLE IF NOT EXISTS user_journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  opened_at TEXT NOT NULL, closed_at TEXT, side TEXT NOT NULL,
  entry REAL, exit REAL, points REAL, note TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bot_health (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL, last_bar_time TEXT, lag_minutes REAL,
  fireant_status TEXT, user_count INTEGER, signal_count INTEGER
);
CREATE TABLE IF NOT EXISTS telegram_links (
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT
);
CREATE TABLE IF NOT EXISTS oauth_states (
  state TEXT PRIMARY KEY, created_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_prefs_user ON user_prefs(user_id);
CREATE INDEX IF NOT EXISTS idx_channels_user ON alert_channels(user_id, enabled);
CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_deliveries_user ON signal_deliveries(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_journal_user ON user_journal(user_id, opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_health_ts ON bot_health(ts DESC);
"""


# Cột được thêm sau này (idempotent) — SQLite không có "ADD COLUMN IF NOT EXISTS"
# nên phải kiểm tra thủ công trước khi ALTER.
SQLITE_ADD_COLUMNS = [
    # (bảng, cột, định nghĩa kiểu)
    ("signals", "tp_options", "TEXT"),
]


def _sqlite_add_missing_columns():
    """Thêm các cột mới vào bảng SQLite đã tồn tại (idempotent).

    `CREATE TABLE IF NOT EXISTS` không thêm cột cho bảng cũ, nên cần ALTER.
    """
    added = []
    with _lock:
        conn = _sqlite()
        for table, column, decl in SQLITE_ADD_COLUMNS:
            try:
                cur = conn.execute(f"PRAGMA table_info({table})")
                cols = {r[1] for r in cur.fetchall()}
                if not cols or column in cols:
                    continue
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                added.append(f"{table}.{column}")
            except Exception:
                pass
        if added:
            conn.commit()
    return added


def migrate():
    """Chạy migration.

    - PostgreSQL: chạy các file trong migrations/*.sql theo thứ tự tên.
    - SQLite: tạo schema từ SQLITE_SCHEMA (idempotent) + thêm cột mới.
   """
    if not is_postgres():
        _sqlite()
        added = _sqlite_add_missing_columns()
        return {"backend": "sqlite", "applied": ["sqlite_schema"] + added}

    applied = []
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        return {"backend": "postgres", "applied": []}
    with _lock:
        with _pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        filename TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """)
                conn.commit()
                cur.execute("SELECT filename FROM schema_migrations")
                done = {r[0] for r in cur.fetchall()}
                for f in files:
                    if f.name in done:
                        continue
                    sql = f.read_text(encoding="utf-8")
                    cur.execute(sql)
                    cur.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (f.name,))
                    conn.commit()
                    applied.append(f.name)
    return {"backend": "postgres", "applied": applied}


# =====================================================================
# users
# =====================================================================
def upsert_user(google_sub, email=None, name=None, avatar_url=None, email_verified=False):
    """Tạo hoặc cập nhật user theo google_sub. Trả về dict user."""
    if not google_sub:
        raise ValueError("Thiếu google_sub")
    sub = str(google_sub).strip()
    ts = _iso(now_utc())
    existing = get_user_by_sub(sub)
    if existing:
        sets, args = [], []
        for col, val in (("email", email), ("name", name), ("avatar_url", avatar_url)):
            if val is not None:
                sets.append(f"{col} = ?")
                args.append(val)
        sets.append("last_login_at = ?")
        args.append(ts)
        args.append(existing["id"])
        _q(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", args=args)
        return get_user(existing["id"])
    uid = _last_id(
        "INSERT INTO users (google_sub, email, name, avatar_url, email_verified, created_at, last_login_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
        "INSERT INTO users (google_sub, email, name, avatar_url, email_verified, created_at, last_login_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sub, email, name, avatar_url, 1 if email_verified else 0, ts, ts),
    )
    return get_user(uid)


def get_user(user_id):
    rows = _q("SELECT * FROM users WHERE id = ?", args=(user_id,))
    return rows[0] if rows else None


def get_user_by_sub(google_sub):
    rows = _q("SELECT * FROM users WHERE google_sub = ?", args=(str(google_sub).strip(),))
    return rows[0] if rows else None


def get_user_by_email(email):
    if not email:
        return None
    rows = _q("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", args=(email,))
    return rows[0] if rows else None


def list_users(limit=500):
    return _q("SELECT * FROM users ORDER BY id LIMIT ?", args=(int(limit),))


def count_users():
    rows = _q("SELECT COUNT(*) AS n FROM users")
    return int(rows[0]["n"]) if rows else 0


def touch_login(user_id):
    _q("UPDATE users SET last_login_at = ? WHERE id = ?", args=(_iso(now_utc()), user_id))


# =====================================================================
# sessions
# =====================================================================
SESSION_TTL_DAYS = 30


def create_session(user_id, user_agent=None, ip_address=None, ttl_days=SESSION_TTL_DAYS):
    """Tạo session, trả về (token, dict session)."""
    token = secrets.token_urlsafe(32)
    th = _hash_token(token)
    ts = _iso(now_utc())
    exp = _iso(now_utc() + timedelta(days=ttl_days))
    sid = _last_id(
        "INSERT INTO user_sessions (user_id, token_hash, user_agent, ip_address, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
        "INSERT INTO user_sessions (user_id, token_hash, user_agent, ip_address, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, th, user_agent, ip_address, exp, ts),
    )
    return token, dict(id=sid, user_id=user_id, token_hash=th, expires_at=exp, created_at=ts)


def get_session(token):
    """Tra session theo token gốc. Trả None nếu không tồn tại hoặc đã hết hạn."""
    if not token:
        return None
    th = _hash_token(token)
    rows = _q("SELECT * FROM user_sessions WHERE token_hash = ?", args=(th,))
    if not rows:
        return None
    s = rows[0]
    try:
        exp = datetime.fromisoformat(str(s["expires_at"]))
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now_utc():
            return None
    except (ValueError, TypeError):
        return None
    _q("UPDATE user_sessions SET last_seen_at = ? WHERE id = ?", args=(_iso(now_utc()), s["id"]))
    return s


def delete_session(token):
    if not token:
        return 0
    return _exec("DELETE FROM user_sessions WHERE token_hash = ?", args=(_hash_token(token),))


def delete_sessions_for_user(user_id):
    return _exec("DELETE FROM user_sessions WHERE user_id = ?", args=(user_id,))


def purge_expired_sessions():
    return _exec("DELETE FROM user_sessions WHERE expires_at < ?", args=(_iso(now_utc()),))


# =====================================================================
# prefs
# =====================================================================
def get_prefs(user_id):
    rows = _q("SELECT key, value FROM user_prefs WHERE user_id = ?", args=(user_id,))
    return {r["key"]: r["value"] for r in rows}


def set_pref(key, value, user_id):
    if not key:
        raise ValueError("Thiếu khoá preference")
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    ts = _iso(now_utc())
    if is_postgres():
        _q("INSERT INTO user_prefs (user_id, key, value, updated_at) VALUES (?, ?, ?, ?) "
           "ON CONFLICT (user_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at",
           args=(user_id, key, value, ts))
    else:
        _q("INSERT INTO user_prefs (user_id, key, value, updated_at) VALUES (?, ?, ?, ?) "
           "ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
           args=(user_id, key, value, ts))
    return value


def set_prefs(mapping, user_id):
    out = {}
    for k, v in (mapping or {}).items():
        out[k] = set_pref(k, v, user_id)
    return out


def delete_pref(key, user_id):
    return _exec("DELETE FROM user_prefs WHERE user_id = ? AND key = ?", args=(user_id, key))


# =====================================================================
# alert channels
# =====================================================================
def list_channels(user_id, only_enabled=False):
    sql = "SELECT * FROM alert_channels WHERE user_id = ?"
    if only_enabled:
        sql += " AND enabled = " + ("TRUE" if is_postgres() else "1")
    sql += " ORDER BY id"
    return _q(sql, args=(user_id,))


def add_channel(user_id, ctype, target, enabled=True, min_level="entry"):
    ctype = (ctype or "").strip().lower()
    target = (target or "").strip()
    if ctype not in ("telegram", "email"):
        raise ValueError("type phải là 'telegram' hoặc 'email'")
    if not target:
        raise ValueError("Thiếu target")
    ts = _iso(now_utc())
    # ON CONFLICT (user_id, type, target) -> bật lại nếu đã tồn tại
    if is_postgres():
        _q("INSERT INTO alert_channels (user_id, type, target, enabled, min_level, created_at, updated_at) "
           "VALUES (?, ?, ?, ?, ?, ?, ?) "
           "ON CONFLICT (user_id, type, target) DO UPDATE SET enabled = EXCLUDED.enabled, "
           "min_level = EXCLUDED.min_level, updated_at = EXCLUDED.updated_at",
           args=(user_id, ctype, target, enabled, min_level, ts, ts))
    else:
        _q("INSERT INTO alert_channels (user_id, type, target, enabled, min_level, created_at, updated_at) "
           "VALUES (?, ?, ?, ?, ?, ?, ?) "
           "ON CONFLICT(user_id, type, target) DO UPDATE SET enabled=excluded.enabled, "
           "min_level=excluded.min_level, updated_at=excluded.updated_at",
           args=(user_id, ctype, target, 1 if enabled else 0, min_level, ts, ts))
    rows = _q("SELECT * FROM alert_channels WHERE user_id = ? AND type = ? AND target = ?",
               args=(user_id, ctype, target))
    return rows[0] if rows else None


def update_channel(channel_id, enabled=None, min_level=None, target=None):
    sets, args = [], []
    if enabled is not None:
        sets.append("enabled = ?")
        args.append(1 if enabled else 0 if not is_postgres() else enabled)
    if min_level is not None:
        sets.append("min_level = ?")
        args.append(min_level)
    if target is not None:
        sets.append("target = ?")
        args.append(target)
    if not sets:
        return get_channel(channel_id)
    sets.append("updated_at = ?")
    args.append(_iso(now_utc()))
    args.append(channel_id)
    _q(f"UPDATE alert_channels SET {', '.join(sets)} WHERE id = ?", args=args)
    return get_channel(channel_id)


def get_channel(channel_id):
    rows = _q("SELECT * FROM alert_channels WHERE id = ?", args=(channel_id,))
    return rows[0] if rows else None


def remove_channel(channel_id, user_id=None):
    if user_id is None:
        return _exec("DELETE FROM alert_channels WHERE id = ?", args=(channel_id,))
    return _exec("DELETE FROM alert_channels WHERE id = ? AND user_id = ?", args=(channel_id, user_id))


# =====================================================================
# signals
# =====================================================================
def record_signal(tf, mode, side, level, price, sl_st=None, tp=None, distance=None,
                  bar_time=None, tp_options=None):
    """Ghi 1 tín hiệu vào DB (dùng chung cho mọi user). Trả id hoặc None nếu trùng.

    `tp_options`: list dict {"mode","label","price","points"} — 3 mức TP gợi ý
    (lưu dạng JSON). Có thể None.
    """
    bt = _iso(bar_time) if isinstance(bar_time, datetime) else (bar_time or _iso(now_utc()))
    ts = _iso(now_utc())
    opts_json = None
    if tp_options:
        try:
            opts_json = json.dumps(tp_options, ensure_ascii=False)
        except (TypeError, ValueError):
            opts_json = None
    try:
        return _last_id(
            "INSERT INTO signals (tf, mode, side, level, price, sl_st, tp, distance, tp_options, bar_time, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            "INSERT INTO signals (tf, mode, side, level, price, sl_st, tp, distance, tp_options, bar_time, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (int(tf), mode, int(side), level, float(price),
             None if sl_st is None else float(sl_st),
             None if tp is None else float(tp),
             None if distance is None else float(distance), opts_json, bt, ts),
        )
    except Exception as e:
        # Trùng UNIQUE -> đã ghi rồi, trả None
        if "unique" in str(e).lower() or "duplicate" in str(e).lower():
            return None
        raise


def _decode_tp_options(row):
    """Giải mã cột `tp_options` (JSON string / dict) thành list dict."""
    if not row:
        return row
    raw = row.get("tp_options") if hasattr(row, "get") else None
    if not raw:
        return row
    if isinstance(raw, (list, tuple)):
        return row
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return row
    if isinstance(parsed, dict):
        parsed = [parsed]
    try:
        row["tp_options"] = parsed if isinstance(parsed, list) else []
    except TypeError:
        pass
    return row


def get_signal(signal_id):
    rows = _q("SELECT * FROM signals WHERE id = ?", args=(signal_id,))
    return _decode_tp_options(rows[0]) if rows else None


def list_signals(level=None, limit=100, since=None):
    sql = "SELECT * FROM signals WHERE 1=1"
    args = []
    if level:
        sql += " AND level = ?"
        args.append(level)
    if since:
        sql += " AND created_at >= ?"
        args.append(_iso(since))
    sql += " ORDER BY created_at DESC LIMIT ?"
    args.append(int(limit))
    return [_decode_tp_options(r) for r in _q(sql, args=tuple(args))]


def count_signals(level=None, since=None):
    sql = "SELECT COUNT(*) AS n FROM signals WHERE 1=1"
    args = []
    if level:
        sql += " AND level = ?"
        args.append(level)
    if since:
        sql += " AND created_at >= ?"
        args.append(_iso(since))
    rows = _q(sql, args=tuple(args))
    return int(rows[0]["n"]) if rows else 0


# =====================================================================
# signal_deliveries
# =====================================================================
def record_delivery(signal_id, user_id, channel_id):
    """Đánh dấu (signal, user, channel) cần gửi. Trả False nếu đã gửi rồi."""
    ts = _iso(now_utc())
    try:
        _last_id(
            "INSERT INTO signal_deliveries (signal_id, user_id, channel_id, status, created_at) "
            "VALUES (?, ?, ?, 'pending', ?) RETURNING id",
            "INSERT INTO signal_deliveries (signal_id, user_id, channel_id, status, created_at) "
            "VALUES (?, ?, ?, 'pending', ?)",
            (signal_id, user_id, channel_id, ts),
        )
        return True
    except Exception as e:
        msg = str(e).lower()
        if "unique" in msg or "duplicate" in msg:
            return False
        raise


def mark_delivery(delivery_id, status, error=None):
    _q("UPDATE signal_deliveries SET status = ?, error = ?, sent_at = ? WHERE id = ?",
       args=(status, error, _iso(now_utc()) if status == "sent" else None, delivery_id))


def mark_delivery_by_key(signal_id, user_id, channel_id, status="sent", error=None):
    """Cập nhật trạng thái delivery theo (signal_id, user_id, channel_id)."""
    _q("UPDATE signal_deliveries SET status = ?, error = ?, sent_at = ? "
       "WHERE signal_id = ? AND user_id = ? AND channel_id = ?",
       args=(status, error, _iso(now_utc()) if status == "sent" else None,
             signal_id, user_id, channel_id))


def delivery_exists(signal_id, user_id, channel_id):
    """True nếu đã có bản ghi delivery cho (signal_id, user_id, channel_id)."""
    rows = _q("SELECT id FROM signal_deliveries "
              "WHERE signal_id = ? AND user_id = ? AND channel_id = ? LIMIT 1",
              args=(signal_id, user_id, channel_id))
    return bool(rows)


def list_deliveries(user_id, limit=200):
    return _q("SELECT * FROM signal_deliveries WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
              args=(user_id, int(limit)))


def pending_deliveries(limit=100):
    return _q("SELECT * FROM signal_deliveries WHERE status = 'pending' ORDER BY created_at LIMIT ?",
              args=(int(limit),))


# =====================================================================
# journal
# =====================================================================
def add_journal_entry(user_id, opened_at, side, entry=None, exit=None, points=None,
                      note=None, closed_at=None):
    side = (side or "").strip().upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("Hướng phải là LONG hoặc SHORT")
    if not opened_at:
        raise ValueError("Thiếu thời điểm mở lệnh")
    jid = _last_id(
        "INSERT INTO user_journal (user_id, opened_at, closed_at, side, entry, exit, points, note, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        "INSERT INTO user_journal (user_id, opened_at, closed_at, side, entry, exit, points, note, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, str(opened_at), closed_at or None, side,
         _num(entry), _num(exit), _num(points), note or None, _iso(now_utc())),
    )
    rows = _q("SELECT * FROM user_journal WHERE id = ?", args=(jid,))
    return rows[0] if rows else None


def list_journal(user_id, limit=200):
    return _q("SELECT * FROM user_journal WHERE user_id = ? ORDER BY opened_at DESC, id DESC LIMIT ?",
              args=(user_id, int(limit)))


def get_journal_entry(entry_id, user_id=None):
    if user_id is None:
        rows = _q("SELECT * FROM user_journal WHERE id = ?", args=(entry_id,))
    else:
        rows = _q("SELECT * FROM user_journal WHERE id = ? AND user_id = ?", args=(entry_id, user_id))
    return rows[0] if rows else None


def delete_journal_entry(entry_id, user_id):
    return _exec("DELETE FROM user_journal WHERE id = ? AND user_id = ?", args=(entry_id, user_id))


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# =====================================================================
# bot_health
# =====================================================================
def record_health(last_bar_time=None, lag_minutes=None, fireant_status=None,
                  user_count=None, signal_count=None):
    ts = _iso(now_utc())
    _q("INSERT INTO bot_health (ts, last_bar_time, lag_minutes, fireant_status, user_count, signal_count) "
       "VALUES (?, ?, ?, ?, ?, ?)",
       args=(ts, last_bar_time, lag_minutes, fireant_status, user_count, signal_count))
    # Giữ bảng gọn: chỉ giữ 2000 bản ghi gần nhất
    _exec("DELETE FROM bot_health WHERE id NOT IN "
           "(SELECT id FROM bot_health ORDER BY ts DESC LIMIT 2000)")


def latest_health():
    rows = _q("SELECT * FROM bot_health ORDER BY ts DESC LIMIT 1")
    return rows[0] if rows else None


# =====================================================================
# telegram links
# =====================================================================
def create_link(user_id, ttl_minutes=30):
    token = secrets.token_urlsafe(24)
    ts = now_utc()
    exp = ts + timedelta(minutes=ttl_minutes)
    _q("INSERT INTO telegram_links (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
       args=(token, user_id, _iso(ts), _iso(exp)))
    return token


def get_link(token, include_used=False):
    """Lấy link theo token. Mặc định bỏ qua link đã dùng hoặc hết hạn."""
    if not token:
        return None
    rows = _q("SELECT * FROM telegram_links WHERE token = ?", args=(token,))
    if not rows:
        return None
    row = rows[0]
    if not include_used:
        try:
            if row.get("used_at"):
                return None
        except AttributeError:
            pass
        # Kiểm tra hạn
        try:
            exp = datetime.fromisoformat(str(row["expires_at"]))
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= now_utc():
                return None
        except (ValueError, TypeError, KeyError):
            pass
    return row


def consume_link(token):
    """Đánh dấu link đã dùng, trả về row nếu còn hiệu lực."""
    row = get_link(token)
    if not row:
        return None
    try:
        exp = datetime.fromisoformat(str(row["expires_at"]))
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now_utc():
            return None
    except (ValueError, TypeError):
        pass
    _q("UPDATE telegram_links SET used_at = ? WHERE token = ?", args=(_iso(now_utc()), token))
    return row


# =====================================================================
# oauth states
# =====================================================================
def put_state(ttl_minutes=15):
    state = secrets.token_urlsafe(24)
    ts = now_utc()
    _q("INSERT INTO oauth_states (state, created_at, expires_at) VALUES (?, ?, ?)",
       args=(state, _iso(ts), _iso(ts + timedelta(minutes=ttl_minutes))))
    return state


def pop_state(state):
    """Kiểm tra và xoá state (chống CSRF + chống dùng lại)."""
    if not state:
        return False
    rows = _q("SELECT * FROM oauth_states WHERE state = ?", args=(state,))
    if not rows:
        return False
    _exec("DELETE FROM oauth_states WHERE state = ?", args=(state,))
    try:
        exp = datetime.fromisoformat(str(rows[0]["expires_at"]))
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return exp > now_utc()
    except (ValueError, TypeError):
        return False


def purge_expired():
    now = _iso(now_utc())
    purge_expired_sessions()
    _exec("DELETE FROM oauth_states WHERE expires_at < ?", args=(now,))
    _exec("DELETE FROM telegram_links WHERE expires_at < ?", args=(now,))


# =====================================================================
# Tương thích ngược: các hàm API cũ của user_store.py
# =====================================================================
def create_user(name, email=None):
    """Tạo user không qua OAuth (dùng cho dev local / test)."""
    sub = "local:" + secrets.token_hex(8)
    return upsert_user(sub, email=email, name=name, email_verified=False)


def ensure_user():
    """Lấy user đầu tiên (cho dev local 1 người dùng)."""
    users = list_users(limit=1)
    if users:
        return users[0]
    try:
        return create_user("Người dùng")
    except Exception:
        return None


def current_user_id():
    u = ensure_user()
    return u["id"] if u else None


if __name__ == "__main__":
    import sys
    print("backend:", backend())
    if "migrate" in sys.argv:
        print(migrate())
    if "stats" in sys.argv:
        print("users:", count_users(), "| signals:", count_signals())
