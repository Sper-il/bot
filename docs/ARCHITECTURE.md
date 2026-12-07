# Kiến trúc — Bot VN30F1M Supertrend (đa người dùng, 24/7)

Tài liệu này mô tả cách hệ thống hoạt động: các thành phần, luồng dữ liệu, và cách
thêm một kênh thông báo mới (ví dụ Slack, Zalo, Push).

> Xem [`OPERATIONS.md`](OPERATIONS.md) cho hướng dẫn vận hành/deploy thực tế.

---

## 1. Triết lý thiết kế

| Quyết định | Lý do |
|---|---|
| **1 tiến trình bot duy nhất** gọi FireAnt | FireAnt giới hạn số request/IP. Mỗi user một instance sẽ đụng quota và nhân đôi RAM. Mọi user dùng chung 1 nguồn nến. |
| **Tín hiệu ghi vào DB trước, gửi sau** | Tín hiệu là dữ liệu vĩnh viễn — user mới vào vẫn xem được lịch sử. Gửi thông báo là việc "best effort". |
| **Bot loop không bao giờ gọi network để gửi tin** | Telegram/SMTP có thể chậm 30s. Bot loop phải tiếp tục quét nến. |
| **Web app tách khỏi bot worker** | Deploy/restart web không làm gián đoạn tín hiệu. |
| **Provider là interface** | FireAnt có thể đổi API → thêm provider mới không đụng logic khác. |
| **Dual-backend DB (Postgres / SQLite)** | Local dev không cần cài Postgres. Production dùng Postgres. Cùng 1 codebase. |

---

## 2. Sơ đồ tổng thể

```mermaid
flowchart TB
    subgraph VPS["Docker Compose trên VPS"]
        direction TB
        NGINX["nginx<br/>SSL Let's Encrypt<br/>:443"]
        APP["app<br/>web + API + webhook<br/>:8000"]
        BOT["bot<br/>LiveRunner<br/>quét nến 15s"]
        NOTIFY["notify<br/>worker giao tin"]
        DB[("postgres:16<br/>10 bảng")]
        REDIS[("redis:7<br/>queue + cache")]
    end

    FA["FireAnt SignalR<br/>nến 1 phút"]
    TG["Telegram Bot API"]
    ML["SMTP (Gmail/Mailgun)"]
    GOOGLE["Google OAuth"]
    USR["Người dùng"]

    FA -->|"1 request / 15s"| BOT
    BOT -->|"ghi tín hiệu"| DB
    BOT -->|"đẩy task"| REDIS
    BOT -->|"ghi heartbeat"| DB
    REDIS -->|"pop task"| NOTIFY
    NOTIFY -->|"đọc user + kênh"| DB
    NOTIFY -->|"gửi"| TG
    NOTIFY -->|"gửi"| ML
    USR -->|"HTTPS"| NGINX
    NGINX --> APP
    APP --> DB
    APP -->|"SSE /api/stream"| USR
    TG -->|"webhook /start"| NGINX
    GOOGLE -->|"callback OAuth"| NGINX
```

---

## 3. Các thành phần

### 3.1 `src/data_feed.py` — nguồn nến dùng chung
- Singleton fetch nến 1 phút từ FireAnt.
- Cache 2 tầng: RAM (TTL 20s) + đĩa (`data/vn30f1m_1m_cache.csv`).
- Khi FireAnt lỗi tạm → trả nến cũ từ đĩa, bot không gián đoạn.
- Header browser (`User-Agent`, `Origin`, `Referer`) + `days=5` là bắt buộc — thiếu
  `Origin`/`Referer` thì FireAnt trả về 0 nến.

### 3.2 `src/vn30_supertrend_bot.py` — chiến lược & server
- `Strategy.on_bar()` — phát hiện `ENTRY_SIGNAL`, `FILLED`, `EXIT_SIGNAL`.
- `_pre_signal()` — tiền cảnh báo distance-to-ST (mức `PRE`).
- `_tp_options()` — tính sẵn **3 mức TP** cho mỗi tín hiệu vào lệnh:
  `rr` (theo RR) · `swing` (đỉnh/đáy gần nhất) · `prev_st` (chu kỳ ST trước).
  Người dùng **không cần chọn trước** — nhận cả 3 phương án rồi tự quyết lúc vào lệnh.
- `LiveRunner._emit()` → `_publish()`:
  1. Ghi vào bảng `signals` (unique theo `tf, mode, side, level, bar_time`),
     kèm cột `tp_options` (JSONB/JSON) chứa 3 mức TP.
  2. Đẩy task vào queue (không chặn).
- `DashHandler` — HTTP server: phục vụ web tĩnh + API + OAuth + webhook Telegram.

### 3.3 `src/pre_alert.py` — logic tiền cảnh báo
```
dr = +1  → đường ST nằm DƯỚI giá → giá sẽ đảo chiều XUỐNG (side = -1)
dr = -1  → đường ST nằm TRÊN giá → giá sẽ đảo chiều LÊN  (side = +1)

distance = |close - st_prev[k]|     (k = đường đang giữ giá gần nhất)
```
- Điều kiện PRE: `distance <= threshold` (mặc định 2.0 điểm) và nến chưa đảo chiều.
- `AlertGate` chống spam theo khóa `(tf, mode, side)`:
  - Báo lại khi giá rời xa > `threshold * 2.0` rồi quay lại, hoặc
  - giá áp sát hơn (`distance <= last_distance * 0.6`) — tránh bỏ lỡ lúc giá
    đang lao vào đường.

### 3.4 `src/db.py` — lớp truy cập dữ liệu
- Tự chọn backend theo `DATABASE_URL` (`postgres://` → Postgres, ngược lại SQLite).
- Dịch placeholder `?` ↔ `%s` để 1 codebase chạy được cả 2.
- Tự migrate schema SQLite cũ (chuyển `users` cũ → schema mới).

**Bảng:**

| Bảng | Vai trò |
|---|---|
| `users` | Tài khoản (`google_sub` unique) |
| `user_sessions` | Session cookie — chỉ lưu SHA-256 của token |
| `user_prefs` | Cài đặt per-user (theme, khung, ngưỡng cảnh báo…) |
| `alert_channels` | Kênh thông báo (telegram/email) + `min_level` |
| `signals` | **Mọi tín hiệu bot phát hiện** (dùng chung) + `tp_options` (3 mức TP gợi ý) |
| `signal_deliveries` | Chống gửi trùng (unique signal+user+channel) |
| `user_journal` | Nhật ký giao dịch thủ công của user |
| `bot_health` | Heartbeat + trạng thái nguồn dữ liệu |
| `telegram_links` | Token deep-link 1 lần (30 phút) |
| `oauth_states` | Chống CSRF trong luồng OAuth |

### 3.5 `src/auth.py` — Google OAuth + session
```
GET /auth/google          → sinh state (lưu DB) → redirect Google
GET /auth/google/callback → đổi code → verify ID token → tạo session → set cookie `sid`
GET /auth/logout          → xoá session → xoá cookie
```
- Cookie: `HttpOnly`, `SameSite=Lax`, `Secure` (khi qua HTTPS), TTL 30 ngày.
- `state` dùng 1 lần, hết hạn 15 phút → chống CSRF.
- ID token verify bằng `google.oauth2.id_token`; nếu thư viện không có → fallback
  sang Google UserInfo endpoint với access token đã đổi bằng client_secret.
- Nếu chưa cấu hình OAuth → chạy chế độ **local single-user** (user mặc định).

### 3.6 `src/notifiers/` — kênh thông báo

| Module | Vai trò |
|---|---|
| `base.py` | Interface `Notifier` + format nội dung (`render_signal_text`) + thứ tự mức |
| `telegram.py` | Bot API, deep-link, webhook, retry 3 lần, rate-limit 25 msg/s |
| `email.py` | SMTP + template HTML responsive inline (không cần thư viện ngoài) |
| `worker.py` | Hàng đợi (Redis nếu có, nếu không local file) + gửi + ghi delivery |

**Mức cảnh báo** (`LEVEL_ORDER`):

| Mức | Ý nghĩa | `min_level` của kênh cho phép nhận từ mức này |
|---|---|---|
| `pre` | Sắp có điểm vào lệnh | `pre`, `entry`, `fill` |
| `entry` | Tín hiệu vào lệnh | `entry`, `fill` |
| `fill` | Đã khớp lệnh | `fill` |

### 3.7 `src/webapi.py` — API cho giao diện

| Method | Path | Công dụng |
|---|---|---|
| GET | `/api/me` | User + prefs + kênh thông báo |
| GET | `/api/state` | Dashboard (biểu đồ, nến, panel PRE) |
| GET | `/api/stream` | **SSE** — đẩy tín hiệu realtime |
| GET | `/api/signals` | Lịch sử tín hiệu (filter level/tf) |
| GET | `/api/journal` | Nhật ký của user |
| GET | `/api/health`, `/healthz` | Trạng thái bot (healthcheck Docker) |
| POST | `/api/prefs` | Lưu prefs |
| POST | `/api/channels` | Thêm / sửa / xoá kênh |
| POST | `/api/telegram/link` | Tạo deep-link kết nối Telegram |
| POST | `/telegram/webhook` | Webhook Telegram (không cần đăng nhập) |

---

## 4. Luồng dữ liệu của một tín hiệu

```
1. FireAnt đẩy nến 1m mới
      │
2. data_feed cache (RAM 20s)  ← mọi user dùng chung
      │
3. LiveRunner.step() — resample theo khung (1/5/15/30/60m)
      │
4. Strategy.on_bar()  ──►  PRE_SIGNAL / ENTRY_SIGNAL / FILLED / EXIT_SIGNAL
      │
5. _publish()
      ├─► db.record_signal(...)          (ghi vào `signals`, kèm tp_options JSON)
      └─► queue.push(task)               (không chặn)
                │
5'. notify worker pop task
      │
6. Với mỗi user → với mỗi kênh:
      ├─ level >= channel.min_level ?     (không → bỏ qua)
      ├─ tf là khung chính, hoặc user bật alert_other_tfs ?
      ├─ đã gửi rồi ?                     (record_delivery trả False → bỏ qua)
      └─ notifier.send(...)  ──►  Telegram / SMTP
                │
7. ghi `signal_deliveries` (status=sent)
```

**Chống gửi trùng 3 lớp:**
1. `signals` unique `(tf, mode, side, level, bar_time)` — 1 nến chỉ tạo 1 tín hiệu.
2. `signal_deliveries` unique `(signal_id, user_id, channel_id)` — 1 user 1 kênh nhận 1 lần.
3. `AlertGate` — không phát PRE lặp lại khi giá đứng sát đường.

---

## 5. Kết nối Telegram (deep-link)

```
 [Trang Cài đặt]                          [Telegram]              [Server]
       │                                       │                      │
  POST /api/telegram/link                      │                      │
       │──────────────────────────────────────►│                      │
       │  db.create_link(user_id, ttl=30m)     │                      │
       │  → trả về https://t.me/<bot>?start=TOK│                      │
       │◄──────────────────────────────────────│                      │
       │ (mở tab mới)                         │                      │
       │                                       │  user bấm link       │
       │                                       │  gõ /start TOK       │
       │                                       │─────────────────────►│
       │                                       │                      │ webhook
       │                                       │                      │ validate TOK
       │                                       │                      │ db.add_channel(
       │                                       │                      │   user, "telegram",
       │                                       │                      │   chat_id)
       │                                       │◄─────────────────────│
       │                            "Đã kết nối!"│                      │
```

- Token lưu trong `telegram_links`, hết hạn 30 phút, **dùng 1 lần** (`used_at`).
- Webhook xác thực bằng header `X-Telegram-Bot-Api-Secret-Token` nếu đặt
  `TELEGRAM_WEBHOOK_SECRET`.

Đăng ký webhook:
```bash
python src/setup_telegram.py --url https://bot.example.com
python src/setup_telegram.py --check          # kiểm tra
python src/setup_telegram.py --remove         # gỡ (chuyển về polling)
```

---

## 6. Thêm một kênh thông báo mới

Ví dụ thêm Slack. **Không cần sửa bot loop hay worker.**

**Bước 1** — tạo `src/notifiers/slack.py`:

```python
from .base import Notifier, render_signal_text

class SlackNotifier(Notifier):
    type = "slack"

    def enabled(self):
        return bool(os.getenv("SLACK_WEBHOOK_URL"))

    def send(self, signal, user, channel):
        target = (channel or {}).get("target") or ""
        if not target:
            return False
        try:
            # ... gọi Slack Incoming Webhook ...
            return True
        except Exception as e:
            print(f"[slack] gửi thất bại tới {target}: {e}")
            return False
```

**Bước 2** — đăng ký trong `src/notifiers/worker.py`:

```python
from .slack import SlackNotifier

self.notifiers = {
    "telegram": TelegramNotifier(),
    "email": EmailNotifier(),
    "slack": SlackNotifier(),      # <- thêm
}
```

**Bước 3** — cho phép type mới trong `src/db.py::add_channel`:

```python
if ctype not in ("telegram", "email", "slack"):   # <- thêm
```

**Bước 4** — cập nhật `src/webapi.py::post_channels` (validate type) và
`migrations/001_init.sql` nếu bảng có ràng buộc CHECK.

Xong. Worker sẽ tự gửi qua Slack cho mọi user có kênh `type=slack`.

---

## 7. Ghi chú vận hành

### 7.1 FireAnt có thể chặn IP VPS
Rủi ro lớn nhất của hệ thống. Dấu hiệu: `fireant_status != "ok"` hoặc
`lag_minutes` tăng liên tục.

Giảm thiểu:
- Chỉ **1** tiến trình gọi FireAnt (đã thiết kế).
- Cache đĩa giữ nến cũ khi lỗi.
- Nếu bị chặn: đổi IP VPS, hoặc thêm provider dự phòng (xem `src/data_feed.py`).

### 7.2 Google OAuth cần HTTPS
Google chỉ chấp nhận `http://localhost` và `https://...`. Với domain thật bắt buộc
dùng HTTPS → đó là lý do nginx + Let's Encrypt là bắt buộc, không phải tuỳ chọn.

### 7.3 Đồng hồ & múi giờ
Toàn bộ tín hiệu dùng giờ Việt Nam (UTC+7). Container đặt `TZ=Asia/Ho_Chi_Minh`.
Nếu chạy ngoài Docker, đảm bảo máy chủ cũng dùng múi giờ này.

### 7.4 Chi phí vận hành
| Hạng mục | Chi phí |
|---|---|
| VPS 2GB (1 vCPU) | ~5–10 USD/tháng (Hetzner, DigitalOcean…) |
| PostgreSQL + Redis | 0 (chạy cùng VPS) |
| FireAnt data | 0 |
| Telegram Bot API | 0 |
| Google OAuth | 0 |
| SMTP | 0 (Gmail App Password) hoặc ~0.10 USD/1000 email (Mailgun) |
