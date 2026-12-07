-- =====================================================================
-- Bot VN30F1M Supertrend — schema PostgreSQL cho bản đa người dùng
-- =====================================================================
-- Dùng:  psql "$DATABASE_URL" -f migrations/001_init.sql
-- Hoặc:  python -m src.db migrate   (tự chạy file này)
--
-- Quy ước chung:
--   * Mọi mốc thời gian lưu dạng TIMESTAMPTZ theo UTC.
--   * Giá: DOUBLE PRECISION (điểm index VN30F1M).
--   * user_id trỏ tới users.id, ON DELETE CASCADE để xoá sạch khi user bị xoá.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 1. users — hồ sơ tài khoản (đăng nhập bằng Google)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id             BIGSERIAL PRIMARY KEY,
    google_sub     TEXT        NOT NULL UNIQUE,   -- sub của Google ID token
    email          TEXT,
    name           TEXT,
    avatar_url     TEXT,
    email_verified BOOLEAN     NOT NULL DEFAULT FALSE,
    is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at  TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);

COMMENT ON TABLE users IS 'Tai khoan nguoi dung, dinh danh duy nhat bang google_sub';

-- ---------------------------------------------------------------------
-- 2. user_sessions — phiên đăng nhập (cookie httpOnly)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_sessions (
    id           BIGSERIAL PRIMARY KEY,
    user_id      BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash   TEXT        NOT NULL UNIQUE,     -- SHA-256 của token gốc
    user_agent   TEXT,
    ip_address   TEXT,
    expires_at   TIMESTAMPTZ NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_exp  ON user_sessions (expires_at);

-- ---------------------------------------------------------------------
-- 3. user_prefs — cai dat dang key/value
--    key: theme | main_tf | tp_mode | alert_distance | alert_other_tfs
--         | email_address | ...
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_prefs (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key        TEXT        NOT NULL,
    value      TEXT        NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, key)
);

COMMENT ON TABLE user_prefs IS 'Cai dat rieng cua tung user, luu dang text';

-- ---------------------------------------------------------------------
-- 4. alert_channels — kenh thong bao (Telegram / Email)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alert_channels (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type       TEXT        NOT NULL CHECK (type IN ('telegram', 'email')),
    target     TEXT        NOT NULL,   -- chat_id (telegram) hoac email
    enabled    BOOLEAN     NOT NULL DEFAULT TRUE,
    min_level  TEXT        NOT NULL DEFAULT 'entry'
                CHECK (min_level IN ('pre', 'entry', 'fill', 'exit')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, type, target)
);

CREATE INDEX IF NOT EXISTS idx_channels_user ON alert_channels (user_id, enabled);

COMMENT ON COLUMN alert_channels.min_level IS 'Muc thap nhat duoc gui qua kenh nay';

-- ---------------------------------------------------------------------
-- 5. signals — MOI tin hieu bot phat ra (dung chung cho moi user)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS signals (
    id         BIGSERIAL PRIMARY KEY,
    tf         SMALLINT    NOT NULL,          -- khung phut (5, 15, 60)
    mode       TEXT        NOT NULL CHECK (mode IN ('A', 'B')),
    side       SMALLINT    NOT NULL CHECK (side IN (-1, 1)),
    level      TEXT        NOT NULL CHECK (level IN ('pre', 'entry', 'fill', 'exit')),
    price      DOUBLE PRECISION NOT NULL,
    sl_st      DOUBLE PRECISION,              -- gia duong ST bi pha (entry)
    tp         DOUBLE PRECISION,
    distance   DOUBLE PRECISION,              -- khoang cach toi ST (diem)
    tp_options JSONB,                       -- 3 muc TP goi y (rr / swing / prev_st)
    bar_time   TIMESTAMPTZ NOT NULL,          -- thoi diem nen dong
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Khong gui trung cung 1 muc/tin hieu
    UNIQUE (tf, mode, side, level, bar_time)
);

CREATE INDEX IF NOT EXISTS idx_signals_created ON signals (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_signals_level   ON signals (level, created_at DESC);

COMMENT ON TABLE signals IS 'Tin hieu bot phat ra - dung chung, khong theo user';

-- ---------------------------------------------------------------------
-- 6. signal_deliveries — da gui cho user nao, qua kenh nao
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS signal_deliveries (
    id         BIGSERIAL PRIMARY KEY,
    signal_id  BIGINT      NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    channel_id BIGINT      NOT NULL REFERENCES alert_channels(id) ON DELETE CASCADE,
    status     TEXT        NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'sent', 'failed', 'skipped')),
    error      TEXT,
    sent_at    TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (signal_id, user_id, channel_id)
);

CREATE INDEX IF NOT EXISTS idx_deliveries_status ON signal_deliveries (status, created_at);
CREATE INDEX IF NOT EXISTS idx_deliveries_user   ON signal_deliveries (user_id, created_at DESC);

-- ---------------------------------------------------------------------
-- 7. user_journal — nhat ky lenh do user TU ghi (khong phai lenh bot)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_journal (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    opened_at  TEXT        NOT NULL,           -- giu dang text nhu ban cu (dd/mm HH:MM)
    closed_at  TEXT,
    side       TEXT        NOT NULL CHECK (side IN ('LONG', 'SHORT')),
    entry      DOUBLE PRECISION,
    exit       DOUBLE PRECISION,
    points     DOUBLE PRECISION,
    note       TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_journal_user ON user_journal (user_id, opened_at DESC);

-- ---------------------------------------------------------------------
-- 8. bot_health — theo doi bot worker chay 24/7
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bot_health (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_bar_time  TIMESTAMPTZ,
    lag_minutes    DOUBLE PRECISION,
    fireant_status TEXT,
    user_count     INTEGER,
    signal_count   INTEGER
);

CREATE INDEX IF NOT EXISTS idx_health_ts ON bot_health (ts DESC);

COMMENT ON TABLE bot_health IS 'Heartbeat cua bot worker, dung cho watchdog va dashboard';

-- ---------------------------------------------------------------------
-- 9. telegram_links — token lien ket de ket noi Telegram bang deep-link
--    Nguoi dung bam link https://t.me/<bot>?start=<token>;
--    bot webhook nhan /start va luu chat_id vao alert_channels.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS telegram_links (
    token      TEXT        PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    used_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_tg_links_user ON telegram_links (user_id);

-- ---------------------------------------------------------------------
-- 10. oauth_states — chong CSRF trong luong Google OAuth
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS oauth_states (
    state      TEXT        PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);

COMMIT;
