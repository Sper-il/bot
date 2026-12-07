# Vận hành 24/7 — Bot VN30F1M Supertrend

Hướng dẫn cài đặt, triển khai, giám sát, sao lưu và xử lý sự cố.

> Kiến trúc chi tiết: [`ARCHITECTURE.md`](ARCHITECTURE.md)

---

## 1. Yêu cầu

| Hạng mục | Tối thiểu | Khuyến nghị |
|---|---|---|
| VPS | 1 vCPU, 2GB RAM, 25GB SSD | 2 vCPU, 4GB RAM |
| OS | Ubuntu 22.04 / Debian 12 | Ubuntu 22.04 LTS |
| Domain | 1 domain trỏ A record về IP VPS | + `www` trỏ cùng |
| Ports | 80, 443 mở inbound | + 22 (SSH) |

Yêu cầu phía dịch vụ (miễn phí hoặc rất rẻ):
- **Google OAuth** — tạo OAuth client ID (xem §4).
- **Telegram Bot** — tạo qua [@BotFather](https://t.me/BotFather) (xem §5).
- **SMTP** — Gmail App Password hoặc Mailgun/SES (xem §6).

---

## 2. Cài đặt lần đầu

### 2.1 Chuẩn bị DNS
Trỏ domain về IP VPS:
```
A     @     <IP_VPS>
A     www   <IP_VPS>
```
Chờ DNS lan truyền (kiểm tra: `dig +short bot.example.com`).

### 2.2 Chạy script cài đặt

```bash
# Clone repo lên VPS
sudo mkdir -p /opt/vn30-bot
sudo chown $USER /opt/vn30-bot
cd /opt/vn30-bot
git clone <URL_REPO> .

# Chạy cài đặt
sudo bash deploy/install.sh
```

Script sẽ:
1. Cài Docker + compose plugin.
2. Copy `.env.example` → `.env` (nếu chưa có) và **dừng lại để bạn sửa**.
3. Build image + `docker compose up -d`.
4. Đăng ký webhook Telegram.
5. Cài cron healthcheck mỗi 5 phút.

### 2.3 Điền `.env`

```bash
nano .env
```

Các biến **bắt buộc**:

```bash
DOMAIN=bot.example.com
BASE_URL=https://bot.example.com
GOOGLE_REDIRECT_URI=https://bot.example.com/auth/google/callback

POSTGRES_PASSWORD=<chuỗi mạnh, ví dụ: openssl rand -base64 32>

GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=xxxxx

TELEGRAM_BOT_TOKEN=123456789:AAxxxxx
TELEGRAM_BOT_USERNAME=vn30_st_bot
TELEGRAM_WEBHOOK_SECRET=$(openssl rand -hex 24)

SMTP_USER=bot@gmail.com
SMTP_PASS=<app password 16 ký tự>
```

Sau khi sửa `.env`, khởi động lại:
```bash
docker compose up -d
docker compose ps
```

---

## 3. Kiểm tra sau cài đặt

```bash
# 1. Tất cả container đang chạy?
docker compose ps

# 2. App trả lời?
curl -s http://localhost:8000/healthz | python -m json.tool

# 3. Bot có đang quét nến?
docker compose logs -f bot | head -50

# 4. Web truy cập được qua HTTPS?
curl -I https://bot.example.com

# 5. Worker thông báo?
docker compose logs -f notify
```

Kết quả `/healthz` mong đợi:
```json
{
  "ok": true,
  "health": {
    "ts": "2026-12-06T03:00:00+00:00",
    "lag_minutes": 0.0,
    "fireant_status": "ok"
  },
  "counts": { "users": 0, "signals": 142 },
  "backend": "postgresql"
}
```

---

## 4. Thiết lập Google OAuth

1. Vào [Google Cloud Console](https://console.cloud.google.com/apis/credentials).
2. Tạo project (nếu chưa có) → bật **OAuth 2.0 Client IDs**.
3. **Credentials → Create Credentials → OAuth client ID → Web application**.
4. Điền:
   - **Authorized redirect URIs**: `https://bot.example.com/auth/google/callback`
   - **Authorized JavaScript origins**: `https://bot.example.com`
5. Copy **Client ID** + **Client Secret** vào `.env`.
6. `docker compose up -d app` để nạp lại env.

**Kiểm tra**: mở `https://bot.example.com/login.html` → bấm "Tiếp tục với Google".

> Google chỉ chấp nhận `http://localhost` hoặc `https://`. Với IP thô (không domain)
> OAuth sẽ không hoạt động — phải có domain + SSL.

---

## 5. Thiết lập Telegram

1. Mở [@BotFather](https://t.me/BotFather) → `/newbot` → đặt tên + username.
2. Copy token → `.env`:
   ```bash
   TELEGRAM_BOT_TOKEN=123456789:AAxxxxx
   TELEGRAM_BOT_USERNAME=vn30_st_bot
   ```
3. Đăng ký webhook (nếu `install.sh` chưa làm):
   ```bash
   docker compose exec app python src/setup_telegram.py --url https://bot.example.com
   ```
4. Kiểm tra:
   ```bash
   docker compose exec app python src/setup_telegram.py --check
   ```

**Luồng người dùng kết nối:**
1. Đăng nhập web → vào **Cài đặt**.
2. Bấm **Kết nối Telegram** → mở `https://t.me/<bot>?start=<token>`.
3. Bấm **Start** trong Telegram → server lưu `chat_id` → bắt đầu nhận cảnh báo.

**Lệnh trong bot:** `/id` (xem chat ID), `/start` (hướng dẫn).

---

## 6. Thiết lập Email (SMTP)

### Gmail (miễn phí, giới hạn ~500 email/ngày)
1. Bật **2-Step Verification** cho tài khoản Google.
2. Vào [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) →
   tạo App Password cho "Mail".
3. `.env`:
   ```bash
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_SECURITY=starttls
   SMTP_USER=bot@gmail.com
   SMTP_PASS=<app password 16 ký tự>
   SMTP_FROM=bot@gmail.com
   ```

### Mailgun / SES (production, nhiều user)
```bash
SMTP_HOST=smtp.mailgun.org
SMTP_PORT=587
SMTP_USER=postmaster@yourdomain.com
SMTP_PASS=<api key>
SMTP_SECURITY=starttls
```

---

## 7. Các lệnh vận hành thường dùng

```bash
# --- Trạng thái ---
docker compose ps                          # trạng thái container
docker compose logs -f bot                 # log bot (nến, tín hiệu)
docker compose logs -f notify              # log gửi thông báo
docker compose logs -f nginx               # log truy cập

# --- Restart ---
docker compose restart bot                 # restart riêng bot
docker compose restart app                 # restart riêng web
docker compose restart                     # restart tất cả

# --- Deploy code mới ---
git pull
docker compose build
docker compose up -d                       # recreate container
# Rollback nếu lỗi:
docker compose logs --tail=100 bot

# --- Xem tín hiệu đã ghi ---
docker compose exec db psql -U vn30 -d vn30bot \
  -c "SELECT id, tf, mode, side, level, price, bar_time FROM signals ORDER BY id DESC LIMIT 20;"

# --- Số user & kênh ---
docker compose exec db psql -U vn30 -d vn30bot \
  -c "SELECT u.email, c.type, c.target, c.min_level FROM users u JOIN alert_channels c ON c.user_id=u.id;"

# --- Queue thông báo còn tồn đọng? ---
docker compose exec redis redis-cli LLEN vn30:notify:queue
```

---

## 8. Sao lưu & khôi phục

### 8.1 Sao lưu PostgreSQL

Script có sẵn tại `deploy/backup.sh`:
```bash
cd /opt/vn30-bot
bash deploy/backup.sh            # dump + gọn 14 bản sao gần nhất
bash deploy/backup.sh --keep 30  # giữ 30 bản sao
```
Kết quả nằm trong `backups/vn30_<timestamp>.sql.gz`.

Cài cron (03:00 hằng ngày):
```bash
echo "0 3 * * * cd /opt/vn30-bot && bash deploy/backup.sh >> /var/log/vn30-backup.log 2>&1" \
  | sudo tee /etc/cron.d/vn30-backup
```

### 8.2 Khôi phục

```bash
cd /opt/vn30-bot
bash deploy/restore.sh backups/vn30_20261206_030000.sql.gz
```
Script sẽ **hỏi xác nhận** trước khi ghi đè dữ liệu hiện tại.

Hoặc thủ công:
```bash
gunzip -c backups/vn30_20261206_030000.sql.gz \
  | docker compose exec -T db psql -U vn30 -d vn30bot
```

### 8.3 Sao lưu toàn bộ stack (nhanh, ít chính xác hơn)

```bash
docker compose exec -T db pg_dumpall -U vn30 > backups/all_$(date +%F).sql
tar czf backups/volumes_$(date +%F).tar.gz \
  docker compose exec -T redis redis-cli --rdb /dev/stdout
```

---

## 9. Giám sát

### 9.1 Healthcheck nội bộ
Mỗi container có `HEALTHCHECK` gọi `/healthz`. Docker tự đánh dấu `unhealthy`
nếu endpoint lỗi liên tục. Kết hợp `restart: unless-stopped` → container
được khởi động lại.

### 9.2 Cron tự phục hồi
`/etc/cron.d/vn30-healthcheck` (do `install.sh` cài) — mỗi 5 phút kiểm tra
container đã exit → `docker compose up -d`.

### 9.3 Giám sát từ bên ngoài (miễn phí)
- **UptimeRobot** / **BetterStack**: ping `https://bot.example.com/healthz` mỗi 5 phút.
- **Grafana Cloud** (free tier): metric từ `bot_health`.

### 9.4 Cảnh báo bằng Telegram
```bash
# Kiểm tra bot còn sống không (crontab của bạn)
*/10 * * * * curl -sf https://bot.example.com/healthz | grep -q '"ok": true' || \
  curl -sf -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
  -d "chat_id=$ADMIN_CHAT" -d "text=⚠ Bot VN30 đang DOWN"
```

---

## 10. Xử lý sự cố

### 10.1 Bot không lấy được nến (FireAnt chặn IP)

**Triệu chứng:** `fireant_status != "ok"`, `lag_minutes` tăng, không có tín hiệu mới.

```bash
docker compose logs bot | grep -i fireant
docker compose exec bot python -c "
import sys; sys.path.insert(0,'src')
from fireant_get_bars import fetch_bars
print(len(fetch_bars(days=5)))"
```

**Cách xử lý:**
1. Chờ — FireAnt thường chặn tạm thời.
2. Kiểm tra cache đĩa còn nến cũ: `docker compose exec bot ls -la /app/data/`
3. Đổi IP VPS (hoặc dùng proxy).
4. Nếu FireAnt đổi API → xem `src/data_feed.py` để thêm provider dự phòng.

### 10.2 Không nhận được cảnh báo Telegram

```bash
# 1. Token đúng?
docker compose exec app python src/setup_telegram.py --check

# 2. Webhook còn còn hiệu lực?
docker compose exec app python -c "
import sys; sys.path.insert(0,'src')
from notifiers.telegram import api_call
print(api_call('getWebhookInfo'))"

# 3. User đã lưu chat_id?
docker compose exec db psql -U vn30 -d vn30bot \
  -c "SELECT user_id, target FROM alert_channels WHERE type='telegram';"

# 4. Queue còn tồn đọng (không gửi được)?
docker compose exec redis redis-cli LLEN vn30:notify:queue
docker compose logs notify | tail -50
```

**Thường gặp:**
- `409 Conflict` → có instance khác dùng cùng token (chạy 2 bot cùng token).
- `403 chat not found` → user đã chặn bot.
- Webhook sai → chạy lại `setup_telegram.py --url ...`.

### 10.3 Không đăng nhập được bằng Google

```bash
docker compose logs app | grep -i oauth
docker compose exec app python -c "
import sys; sys.path.insert(0,'src')
import auth
print('enabled:', auth.oauth_enabled())
print('redirect_uri:', auth.redirect_uri())"
```

**Kiểm tra:**
- `GOOGLE_REDIRECT_URI` khớp chính xác với URI đã đăng ký ở Google Console
  (khớp cả `https://` và dấu `/` cuối).
- `BASE_URL` dùng `https://` (không phải IP).
- Domain không bị proxy nhận diện sai → thêm `X-Forwarded-Proto` (nginx đã có).

### 10.4 SSL không cấp được

```bash
docker compose logs nginx | grep -i certbot
```

**Nguyên nhân thường gặp:**
- DNS chưa trỏ đúng → dùng staging trước:
  ```bash
  ACME_SERVER=https://acme-staging-v02.api.letsencrypt.org
  ```
- Port 80 bị chặn → mở firewall.
- Domain có `www` → thêm vào `--domain`.

### 10.5 Database đầy / chậm

```bash
docker compose exec db psql -U vn30 -d vn30bot -c "
SELECT relname, pg_size_pretty(pg_total_relation_size(relid)) AS size
FROM pg_catalog.pg_stpg_class
WHERE relname IN ('signals','signal_deliveries','bot_health')
ORDER BY pg_total_relation_size(relid) DESC;"
```

Dọn bản ghi cũ:
```bash
docker compose exec db psql -U vn30 -d vn30bot -c "
DELETE FROM bot_health WHERE ts < NOW() - INTERVAL '7 days';
DELETE FROM signals WHERE created_at < NOW() - INTERVAL '6 months';"
```

(`bot_health` đã tự giữ 2000 bản ghi gần nhất nhờ `src/db.py`.)

### 10.6 Container liên tục restart

```bash
docker compose ps                       # thấy container restart liên tục
docker compose logs --tail=200 bot     # xem lỗi cuối
docker inspect --format '{{.State.ExitCode}} {{.State.OOMKilled}}' vn30-bot
```

`OOMKilled=true` → tăng RAM VPS hoặc giảm `max_connections` của Postgres.

### 10.7 Reset toàn bộ (xóa sạch, cẩn thận)

```bash
docker compose down -v
docker compose up -d
```

> ⚠ `-v` xoá cả volume → **mất toàn bộ dữ liệu user**. Backup trước!

---

## 11. Nâng cấp không gián đoạn

```bash
cd /opt/vn30-bot
git pull

# 1. Build image MỚI (container cũ vẫn chạy)
docker compose build

# 2. Restart từng service (không cùng lúc)
docker compose up -d app       # web — vài giây gián đoạn
docker compose up -d notify    # worker
docker compose up -d bot       # bot — vài giây gián đoạn, chấp nhận được
```

Nếu bot lỗi sau khi nâng cấp:
```bash
git log --oneline -5
git checkout <commit-tốt> && docker compose build && docker compose up -d bot
```

---

## 12. Bảo mật

| Việc | Làm cách nào |
|---|---|
| Secret trong `.env` | File này KHÔNG commit git (đã có trong `.gitignore`) |
| Session cookie | `HttpOnly` + `SameSite=Lax` + `Secure` + TTL 30 ngày |
| Token lưu trong DB | Chỉ lưu SHA-256, không lưu token gốc |
| CSRF OAuth | `state` 1 lần trong DB, hết hạn 15 phút |
| SQL injection | Toàn bộ query dùng tham số (`?` / `%s`) |
| Webhook Telegram | `X-Telegram-Bot-Api-Secret-Token` |
| SSH | Chỉ key, tắt password login |
| Port DB | Postgres/Redis **không** publish ra host — chỉ trong network nội bộ |

Bật 2FA cho Google (bắt buộc nếu dùng Gmail App Password) và cho tài khoản Telegram bot.

---

## 13. Checklist vận hành hằng ngày

- [ ] `/healthz` trả `ok: true`
- [ ] `docker compose ps` — tất cả `running` / `healthy`
- [ ] `signals` tăng theo thời gian (trong giờ giao dịch)
- [ ] Backup DB đêm qua tồn tại (`ls -lh backups/`)
- [ ] Không có lỗi lặp lại trong `docker compose logs --since=24h`
- [ ] Còn hiệu lực SSL (`echo | openssl s_client -connect bot.example.com:443 2>/dev/null | openssl x509 -noout -dates`)

## 14. Checklist hằng tuần

- [ ] Cập nhật hệ điều hành: `sudo apt update && sudo apt upgrade -y`
- [ ] Xem lại `docker compose logs --since=7d | grep -i error`
- [ ] Dọn bản ghi cũ trong `signals` nếu DB > 5GB
- [ ] Kiểm tra quota FireAnt (số request/ngày)
- [ ] Xác nhận còn user hoạt động: `SELECT COUNT(*) FROM users`
