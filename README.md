# Bot VN30F1M Supertrend — Đa người dùng, chạy 24/7

Bot tín hiệu Supertrend cho **VN30F1M** — 4 đường ATR (10/20/50/100), công thức
**SuperTrend V.1** (DieciTrader / Rajandran R, Pine v2), khung chính **M5**.

Đây là bản **sản phẩm đa người dùng**: một tiến trình bot duy nhất quét nến, tính
tín hiệu, rồi gửi cảnh báo cho **mọi người đăng ký** qua **Telegram** và **Email**.

> 💡 **Điểm khác biệt chính — tiền cảnh báo (PRE):**
> Tín hiệu vào lệnh chỉ xuất hiện **sau khi nến đóng**. Bot tính sẵn **khoảng cách
> từ giá hiện tại tới đường Supertrend đang giữ giá** và báo trước cho bạn:
>
> ```
> ⚠️ Sắp có điểm vào lệnh — SHORT
> Còn cách đường Supertrend: 0.8 điểm
> 👉 Chuẩn bị vào lệnh — tín hiệu thật sắp tới.
> ```

---

## Mục lục

- [Tính năng](#tính-năng)
- [Kiến trúc](#kiến-trúc)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Chạy nhanh (local)](#chạy-nhanh-local)
- [Triển khai production (24/7)](#triển-khai-production-247)
- [Cấu hình](#cấu-hình)
- [API](#api)
- [Chiến lược](#chiến-lược)
- [Tài liệu](#tài-liệu)

---

## Tính năng

| Nhóm | Chi tiết |
|---|---|
| **Chiến lược** | 4 đường Supertrend (ATR 10/20/50/100), 2 mode (A: 4/4 đồng thuận, B: đường gần nhất bị phá) |
| **Chốt lời (TP)** | Bot tự tính sẵn **3 mức TP** (RR · đỉnh/đáy gần nhất · chu kỳ ST trước) gửi kèm trong cảnh báo — người dùng tự chọn, không cần cài đặt trước |
| **Tiền cảnh báo** | Mức `PRE` — đo distance-to-ST, chống spam bằng `AlertGate` |
| **Đa người dùng** | Google OAuth, session cookie, mỗi user có prefs + kênh thông báo riêng |
| **Thông báo** | Telegram (1 bot chung cho mọi user, deep-link) + Email (SMTP, template HTML responsive) |
| **Không bị nghẽn** | Queue worker (Redis) — bot loop không bao giờ bị chặn bởi mạng chậm |
| **Giao diện** | Dashboard realtime (SSE), trang Login / Cài đặt / Lịch sử, theme sáng/tối |
| **Lịch sử** | Mọi tín hiệu được lưu trong DB → user mới vào vẫn xem được lịch sử |
| **Vận hành** | Docker Compose, PostgreSQL, Redis, nginx + SSL Let's Encrypt, healthcheck, auto-restart |

---

## Kiến trúc

```mermaid
flowchart LR
    FA["FireAnt SignalR<br/>nến 1m"] --> BOT["bot<br/>quét 15s"]
    BOT --> DB[("PostgreSQL")]
    BOT --> REDIS[("Redis queue")]
    REDIS --> NOTIFY["notify worker"]
    NOTIFY --> DB
    NOTIFY --> TG["Telegram"]
    NOTIFY --> ML["Email SMTP"]
    USR["Người dùng"] -->|"HTTPS"| NGX["nginx + SSL"]
    NGX --> APP["app: web + API"]
    APP --> DB
    APP -->|"SSE realtime"| USR
```

**Quyết định cốt lõi:** chỉ **1 tiến trình bot** gọi FireAnt → chi phí nguồn dữ liệu
= 1 lần cho tất cả user, không đụng quota, không nhân đôi RAM.

Chi tiết: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

---

## Cấu trúc thư mục

```
.
├── src/
│   ├── vn30_supertrend_bot.py     # Chiến lược, backtest, live loop, HTTP server
│   ├── bot_worker.py              # Tiến trình bot 24/7 (tách khỏi web app)
│   ├── data_feed.py               # Nguồn nến dùng chung + cache 2 tầng
│   ├── pre_alert.py               # Logic tiền cảnh báo distance-to-ST + chống spam
│   ├── db.py                      # Lớp dữ liệu: PostgreSQL / SQLite tự chuyển
│   ├── user_store.py              # API cấp cao cho webapi (dùng db.py)
│   ├── auth.py                    # Google OAuth + session cookie
│   ├── webapi.py                  # REST API đa người dùng + SSE
│   ├── setup_telegram.py          # CLI đăng ký webhook Telegram
│   ├── fireant_get_bars.py        # Lấy nến 1m qua FireAnt SignalR
│   └── notifiers/
│       ├── base.py                # Interface + format nội dung tín hiệu
│       ├── telegram.py            # Bot API, deep-link, webhook, retry
│       ├── email.py               # SMTP + template HTML responsive
│       └── worker.py              # Hàng đợi Redis + gửi + ghi delivery
│
├── web/
│   ├── index.html                 # Dashboard (biểu đồ, panel PRE, nhật ký)
│   ├── landing.html               # Trang giới thiệu (marketing)
│   ├── login.html                 # Đăng nhập Google
│   ├── settings.html              # Cài đặt: Telegram, Email, ngưỡng, theme
│   ├── history.html               # Lịch sử tín hiệu (lọc theo mức/khung)
│   ├── app.js  styles.css         # Logic + design tokens
│   └── logo.svg  favicon.svg
│
├── migrations/001_init.sql        # Schema PostgreSQL
├── deploy/
│   ├── install.sh                 # Cài đặt 1 lệnh trên VPS
│   ├── Dockerfile  entrypoint.sh  # nginx + Let's Encrypt
│   ├── nginx/default.conf.template
│   └── certbot/renew-hook.sh
│
├── tests/                         # Smoke test + test luồng Telegram/SSE + test 3 TP
├── scripts/render_deploy.py       # Deploy lên Render qua API (tu dong env vars)
├── docs/                          # ARCHITECTURE, OPERATIONS, ROADMAP, UI_IMPROVEMENTS
├── Dockerfile  docker-compose.yml
├── render.yaml                    # Render Blueprint (web + bot + notify + PG + Redis)
├── .env.example
└── requirements.txt
```

---

## Chạy nhanh (local)

### 1. Cài đặt

```bash
git clone <URL_REPO> bot && cd bot
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Chạy

```bash
# Dashboard + bot realtime (mở trình duyệt tự động)
python src/vn30_supertrend_bot.py ui --source fireant --port 8765

# Backtest từ CSV mẫu
python src/vn30_supertrend_bot.py backtest --csv data/vn30f1m_1m_quantvn_2018-2023.csv

# Backtest từ nguồn FireAnt
python src/vn30_supertrend_bot.py backtest --source fireant
```

### 3. Trang web

| URL | Nội dung |
|---|---|
| `http://localhost:8765/` | Dashboard — biểu đồ, panel tín hiệu sắp tới, nhật ký lệnh |
| `/landing.html` | Trang giới thiệu |
| `/login.html` | Đăng nhập Google |
| `/settings.html` | Cài đặt tài khoản + kênh thông báo |
| `/history.html` | Lịch sử tín hiệu |

> **Local không cần cấu hình gì** — bot chạy ở chế độ single-user, dữ liệu lưu
> SQLite tại `data/user.db`. OAuth tự bật khi có `GOOGLE_CLIENT_ID`.

### 4. Bật thông báo Telegram (tuỳ chọn)

```bash
# 1. Tạo bot tại @BotFather -> /newbot -> lấy token
# 2. Đặt biến môi trường (hoặc ghi vào .env — bot tự nạp file này)
export TELEGRAM_BOT_TOKEN=123456789:AAxxxxx
export TELEGRAM_BOT_USERNAME=vn30_st_bot
export TELEGRAM_WEBHOOK_SECRET=<chuỗi-ngẫu-nhiên>

# 3. Đăng ký webhook (cần domain + HTTPS, hoặc dùng polling)
python src/setup_telegram.py --url https://bot.example.com

# Kiểm tra trạng thái
python src/setup_telegram.py --check
```

Sau đó vào **Cài đặt** → bấm **Kết nối Telegram** → mở link → bấm **Start** trong Telegram.

> `.env` được tự động nạp bởi mọi entry point (`src/env_loader.py`) — không cần
> `export` thủ công khi chạy local. Biến đã có sẵn trong môi trường luôn được ưu tiên
> (nên Docker/CI vẫn override được).

### 5. Bật Email (tuỳ chọn)

```bash
export SMTP_HOST=smtp.gmail.com SMTP_PORT=587
export SMTP_USER=bot@gmail.com SMTP_PASS=<app-password-16-ky-tu>
```

> Gmail cần **App Password** (bật 2-Step Verification trước).

---

## Triển khai production (24/7)

### Yêu cầu
- VPS Ubuntu 22.04 / Debian 12, **1 vCPU / 2GB RAM** là đủ
- Domain trỏ A record về IP VPS
- Port 80 + 443 mở inbound

### Cài đặt 1 lệnh

```bash
sudo bash deploy/install.sh
```

Script sẽ cài Docker, tạo `.env`, build & start toàn bộ stack, đăng ký webhook
Telegram và cài cron tự phục hồi.

### Sau khi cài

```bash
nano .env          # điền DOMAIN, POSTGRES_PASSWORD, OAuth, Telegram, SMTP
docker compose up -d
docker compose ps
curl -s https://bot.example.com/healthz | python -m json.tool
```

### Các service

| Service | Vai trò | Restart |
|---|---|---|
| `nginx` | Reverse proxy + SSL Let's Encrypt | `unless-stopped` |
| `app` | Web + API + webhook Telegram | `unless-stopped` |
| `bot` | **1 tiến trình bot duy nhất** quét nến | `unless-stopped` |
| `notify` | Worker gửi Telegram/Email | `unless-stopped` |
| `db` | PostgreSQL 16 | `unless-stopped` |
| `redis` | Redis 7 (queue) | `unless-stopped` |
| `certbot` | Gia hạn SSL mỗi 12h | `unless-stopped` |
| `migrate` | Chạy 1 lần, migrate schema | `no` |

> ⚠ **Deploy không gián đoạn:** `bot` và `notify` là container riêng → restart web
> không ảnh hưởng tín hiệu. Xem [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

### Hoặc: deploy lên Render (PaaS, không cần VPS)

Repo có sẵn [`render.yaml`](render.yaml) — Render đọc và tự tạo toàn bộ stack:

```
vn30-postgres   ← Postgres, DATABASE_URL tự động
vn30-redis      ← Redis, REDIS_URL tự động
vn30-web        ← Web + API + SSE          (BOT_RUN_IN_WEB=0)
vn30-bot        ← Worker quét FireAnt 24/7
vn30-notify     ← Worker gửi Telegram/Email
```

**Cách 1 — Blueprint (khuyến nghị):**
Render → **New → Blueprint** → chọn repo → điền các biến `sync: false`
(`TELEGRAM_BOT_TOKEN`, `GOOGLE_CLIENT_ID/SECRET`, `SMTP_*`) trong Dashboard.

**Cách 2 — script tự động:**
```bash
export RENDER_API_KEY=rnd_xxx
export RENDER_REPO_URL=https://github.com/<user>/<repo>
python scripts/render_deploy.py --check    # kiểm tra trước
python scripts/render_deploy.py            # tạo/cập nhật service + env vars
```

**Cách 3 — 1 web service đơn giản (demo):**
Runtime = Docker, Health check path = `/healthz`. Nhưng **không set
`DATABASE_URL`** → dùng SQLite → *mất sạch dữ liệu mỗi lần deploy*.

> ⚠ Service miễn phí của Render **ngủ sau 15 phút** không có request → cold start
> ~50s. Cần 24/7 thật sự thì dùng plan `starter` hoặc VPS.

### 💰 Deploy miễn phí — so sánh các lựa chọn

Xem **[`docs/FREE_DEPLOY.md`](docs/FREE_DEPLOY.md)** để so sánh đầy đủ.

| Nền tảng | Web | Worker 24/7 | DB lâu dài | SMTP | Chi phí |
|---|---|---|---|---|---|
| **Oracle Cloud Always Free** | ✅ | ✅ | ✅ | ✅ | **$0 vĩnh viễn** |
| Render Free | ✅ (ngủ 15p) | ❌ | ⚠️ hết hạn 30 ngày | ❌ bị chặn | $0 |
| Railway Free | ✅ | ✅ | ✅ | ✅ | $0 ($5 credit) |
| VPS (Hetzner/VPS VN) | ✅ | ✅ | ✅ | ✅ | $4-6/tháng |

**Khuyến nghị 0 đồng: Oracle Cloud Always Free** — 2 OCPU / 12 GB RAM, đủ cho cả
stack (app + bot + notify + Postgres + Redis + nginx), không ngủ, SMTP không bị chặn.
Rào cản duy nhất: cần Visa/Master để xác minh (không bị charge) và tìm được
shape ARM.

Kết hợp Render Free + [Neon](https://neon.tech) (PostgreSQL free, **không hết hạn**)
cũng được 0 đồng nhưng không có worker 24/7.

### Google OAuth (bắt buộc cho đa người dùng)

Thiếu `GOOGLE_CLIENT_ID`/`SECRET` → **mọi người dùng chung 1 tài khoản mặc định**,
không tách được kênh Telegram/Email riêng.

```bash
python scripts/oauth_setup.py          # in hướng dẫn từng bước + kiểm tra
python scripts/oauth_setup.py --check  # chỉ kiểm tra
```

Tóm tắt: Google Cloud Console → tạo project → bật **People API** +
**Google+ API** → Credentials → OAuth client ID (**Web application**) →
2 URI cần đúng domain deploy:

```
Authorized redirect URIs    : https://<domain>/auth/google/callback
Authorized JavaScript origins: https://<domain>
```

Chi tiết từng bước: [`docs/OPERATIONS.md` §4](docs/OPERATIONS.md).

---

## Cấu hình

Tất cả biến môi trường nằm trong `.env` (xem `.env.example` để có mẫu đầy đủ).

### Nguồn dữ liệu
```bash
BOT_SOURCE=fireant          # fireant | quantvn | custom
```

### Database
```bash
POSTGRES_DB=vn30bot
POSTGRES_USER=vn30
POSTGRES_PASSWORD=<mật khẩu>
DATABASE_URL=postgresql://vn30:<mật khẩu>@db:5432/vn30bot
```
> Bỏ trống `DATABASE_URL` → dùng SQLite tại `data/user.db` (cho local).

### Google OAuth
```bash
GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=xxxxx
GOOGLE_REDIRECT_URI=https://bot.example.com/auth/google/callback
```
> Redirect URI phải khớp **chính xác** với Google Cloud Console.

### Telegram
```bash
TELEGRAM_BOT_TOKEN=123456789:AAxxxxx
TELEGRAM_BOT_USERNAME=vn30_st_bot
TELEGRAM_WEBHOOK_SECRET=<chuỗi ngẫu nhiên>
```

### Email
```bash
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls       # starttls | ssl | none
SMTP_USER=bot@gmail.com
SMTP_PASS=<app-password>
SMTP_FROM=bot@gmail.com
```

### Bot
```bash
BOT_TP_MODE=rr               # rr | swing | prev_st — chỉ dùng cho BACKTEST
BOT_MAIN_TF=5
BOT_ALERT_ALL=0              # 1 = gửi cả khung tham chiều
```

> **Chốt lời (TP) — người dùng KHÔNG cần chọn:**
> Mỗi tín hiệu vào lệnh, bot tự tính sẵn **3 mức TP** và gửi kèm trong cảnh báo:
> `Theo RR` · `Đỉnh/đáy gần nhất` · `Chu kỳ ST trước`.
> Người dùng tự chọn mức nào khi vào lệnh. `BOT_TP_MODE` chỉ ảnh hưởng
> phần **backtest** (để so sánh hiệu quả từng phương án).

---

## API

### Công khai (không cần đăng nhập)
| Method | Path | Mô tả |
|---|---|---|
| GET | `/healthz`, `/api/health` | Trạng thái bot (healthcheck Docker) |
| GET | `/api/state` | Dashboard data (biểu đồ, nến, panel PRE) |
| GET | `/api/stream` | **SSE** — đẩy tín hiệu realtime |
| POST | `/telegram/webhook` | Webhook Telegram (xác thực bằng secret token) |

### Cần đăng nhập
| Method | Path | Mô tả |
|---|---|---|
| GET | `/api/me` | User + prefs + kênh thông báo |
| GET | `/api/signals` | Lịch sử tín hiệu (`?level=pre\|entry\|fill`, `?tf=5`) |
| GET | `/api/journal` | Nhật ký lệnh của user |
| POST | `/api/prefs` | Lưu cài đặt |
| POST | `/api/channels` | Thêm / sửa / xoá kênh thông báo |
| POST | `/api/telegram/link` | Tạo deep-link kết nối Telegram |
| POST | `/api/journal`, `/api/journal/delete` | Ghi / xoá nhật ký |

### OAuth
| Method | Path | Mô tả |
|---|---|---|
| GET | `/auth/google` | Bắt đầu đăng nhập Google |
| GET | `/auth/google/callback` | Callback (set cookie `sid`) |
| GET | `/auth/logout` | Đăng xuất |

---

## Chiến lược

### Công thức SuperTrend V.1
```
basic_upper = hl2 + mult × ATR
basic_lower = hl2 - mult × ATR
final_upper = (basic_upper < prev_final_upper) OR (prev_close > prev_final_upper) ? basic_upper : prev_final_upper
final_lower = (basic_lower > prev_final_lower) OR (prev_close < prev_final_lower) ? basic_lower : prev_final_lower
```
- ATR Wilder, chu kỳ 10 / 20 / 50 / 100
- `hl2 = (high + low) / 2`

### 2 mode vào lệnh
| Mode | Điều kiện |
|---|---|
| **A** | Cả 4 đường cùng hướng (đồng thuận tuyệt đối) |
| **B** | Đường gần nhất bị phá (tín hiệu sớm hơn) |

### 3 mức cảnh báo
| Mức | Điều kiện | Nội dung |
|---|---|---|
| `PRE` | `distance_to_st <= ngưỡng` (mặc định 2.0 điểm) | "Sắp có điểm vào lệnh" |
| `ENTRY` | `ENTRY_SIGNAL` — nến đóng phá đường ST | "Tín hiệu vào lệnh" + giá + SL + **3 mức TP** |
| `FILL` | `FILLED` — vào lệnh tại giá mở nến kế tiếp | "Đã khớp lệnh" |

### 3 mức chốt lời (TP) gợi ý — không cần chọn trước
Mỗi tín hiệu vào lệnh, bot tính sẵn **3 phương án TP** rồi gửi kèm trong cảnh báo.
Người dùng tự chọn mức nào khi vào lệnh — không cần cài đặt trước.

| Phương án | Cách tính |
|---|---|
| **Theo RR** | `TP = giá vào ± (SL × RR)`, RR mặc định 1.5 |
| **Đỉnh/đáy gần nhất** | Đỉnh/đáy trong 40 nến gần nhất (mode `swing`) |
| **Chu kỳ ST trước** | Đỉnh/đáy của chu kỳ Supertrend liền trước (mode `prev_st`) |

Điểm TP tính theo **giá đóng nến báo hiệu**; vào lệnh thật ở **giá mở nến kế tiếp**
nên điểm thực tế lệch nhẹ. Mức nào quá gần (< 1 điểm) sẽ được bỏ khỏi danh sách.

### Chống spam
- `AlertGate` nhớ trạng thái theo `(tf, mode, side)` → chỉ báo lại khi giá rời xa
  > `ngưỡng × 2` rồi quay lại, hoặc khi giá áp sát hơn đáng kể.
- `signal_deliveries` unique `(signal_id, user_id, channel_id)` → 1 user 1 kênh
  nhận 1 tín hiệu đúng 1 lần.
- Mỗi kênh có `min_level` riêng → user chọn chỉ nhận `entry` trở lên.

### Múi giờ
Tất cả tín hiệu dùng giờ Việt Nam (UTC+7). Giờ giao dịch: T2–T6, 09:00–11:30 và
13:00–14:30.

---

## Tài liệu

| File | Nội dung |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Kiến trúc, luồng dữ liệu, cách thêm kênh thông báo mới |
| [`docs/OPERATIONS.md`](docs/OPERATIONS.md) | Deploy, monitor, backup, xử lý sự cố, bảo mật |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Lộ trình kỹ thuật + mô hình kinh doanh, gói giá |
| [`docs/UI_IMPROVEMENTS.md`](docs/UI_IMPROVEMENTS.md) | Toàn bộ điểm cần cải thiện giao diện |
| [`docs/DESIGN_SYSTEM_RULES.md`](docs/DESIGN_SYSTEM_RULES.md) | Quy tắc design system |

---

## Rủi ro đã biết

| Rủi ro | Giảm thiểu |
|---|---|
| FireAnt chặn IP VPS | 1 tiến trình bot duy nhất + cache đĩa; sẵn sàng provider dự phòng |
| Google OAuth bắt buộc HTTPS | nginx + Let's Encrypt tự động |
| Rate-limit email | Queue + retry + backoff |

---

## Tuyên bố miễn trừ trách nhiệm

Các tín hiệu là **thông tin tham khảo dựa trên phương pháp kỹ thuật**, **không phải
lời khuyên đầu tư**. Giao dịch phái sinh VN30F1M rủi ro rất cao. Người dùng tự
chịu trách nhiệm về mọi quyết định giao dịch của mình.

---

## License

Proprietary — mọi quyền được bảo lưu.
