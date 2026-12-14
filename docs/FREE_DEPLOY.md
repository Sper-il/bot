# =====================================================================
# Deploy miễn phí — so sánh các lựa chọn (cập nhật 12/2026)
#
# Tóm tắt: KHÔNG có nền tảng nào cho bạn đủ 3 thứ cùng lúc
# (web + worker 24/7 + Postgres lâu dài) với $0.
#
# Với bot tín hiệu này, yêu cầu thật sự là:
#   1. Bot chạy 24/7 trong giờ giao dịch VN (T2-T6, 09:00-11:25 & 13:00-14:25)
#   2. Web + API + SSE cho user
#   3. DB lâu dài (user, signals, kênh thông báo)
#   4. Gửi Telegram (đã có token) + Email (SMTP)
#
# ==> Với 3 yêu cầu đầu: **Oracle Cloud Always Free** là lựa chọn tốt nhất.
# ==> Nếu chỉ demo / ít user: **Render free web service** là 0 đồng.
#
# ⭐ CÁCH LÀM ĐẦY ĐỦ (0đ + 24/7 + URL HTTPS cố định + realtime SSE):
#    Xem docs/ORACLE_DEPLOY.md — Oracle VM + Cloudflare Worker (*.workers.dev).
# =====================================================================

## 1. Bảng so sánh nhanh

| Nền tảng | Web | Worker 24/7 | DB lâu dài | SMTP | Card | Ghi chú |
|---|---|---|---|---|---|---|
| **Oracle Cloud Always Free** | ✅ | ✅ | ✅ (self-host) | ✅ | ❌ | **2 OCPU / 12GB RAM, vĩnh viễn** |
| **Render Free** | ✅ | ❌ ($7/tháng) | ⚠️ hết hạn 30 ngày | ❌ port bị chặn | ❌ | Web ngủ sau 15 phút |
| **Railway Free** | ✅ (ngủ 5-10p) | ✅ (gửi traffic → không ngủ) | ✅ (Postgres, ngủ) | ✅ | ❌ | $5 credit/tháng |
| **Fly.io** | ❌ | ❌ | ❌ | — | ✅ | Hết free tier cho tài khoản mới |
| **Hetzner / VPS giá rẻ** | ✅ | ✅ | ✅ | ✅ | ✅ | ~€4-6/tháng, ổn định nhất |
| **VPS Việt Nam (VPS giá rẻ)** | ✅ | ✅ | ✅ | ✅ | ✅ | Ping thấp hơn tới VN |

---

## 2. ⭐ Oracle Cloud Always Free — KHUYẾN NGHỊ

**Free vĩnh viễn, không cần thẻ tín dụng, không ngủ.**

| Tài nguyên | Hạn mức |
|---|---|
| VM.Standard.A1.Flex (ARM) | **2 OCPU / 12 GB RAM** (tương đương 4 vCPU / 12GB x86) |
| VM.Standard.E2.1.Micro | 2 instance (1 vCPU, 1GB) |
| Block storage | 200 GB |
| Outbound data | 10 TB/tháng |
| **Thời hạn** | **Vĩnh viễn** (Always Free) |

> ⚠ Oracle đã **giảm** hạn mức từ 4 OCPU/24GB xuống 2 OCPU/12GB vào 15/06/2026.
> Tài khoản Free Tier bị **tắt máy** nếu vượt quá. Hãy cấu hình đúng 2 OCPU / 12GB.

### 2.1 Tạo instance

1. Đăng ký: https://www.oracle.com/cloud/free/
   - Chọn region **gần Việt Nam**: `Singapore` hoặc `Japan East`
     (region phải là **home region** — không đổi được sau)
   - Cần thẻ Visa/Master **không bị charge** (Oracle chỉ xác minh, $0 với Always Free)
2. Console → **Compute** → **Instances** → **Create instance**
   - Image: **Canonical Ubuntu 24.04** (khuyến nghị cho ARM)
   - Shape: **VM.Standard.A1.Flex**
   - OCPU: **2**, RAM: **12 GB** (không vượt!)
   - Boot volume: 100 GB
   - **SSH key**: tạo key pair hoặc dán public key của bạn
   - Shape có sẵn: `VM.Standard.A1.Flex` — nếu báo "out of host capacity"
     → thử availability domain khác, hoặc đổi shape `VM.Standard.E2.1.Micro` (x86)
3. Mở port trong **Security List** (Ingress Rules):
   ```
   0.0.0.0/0   TCP 22     (SSH)
   0.0.0.0/0   TCP 80     (HTTP)
   0.0.0.0/0   TCP 443    (HTTPS)
   ```

### 2.2 Cài đặt bot

```bash
# --- Kết nối ---
ssh -i ~/.ssh/oci_key ubuntu@<IP_INSTANCE>

# --- Cài Docker ---
sudo apt update && sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker $USER && newgrp docker

# --- Clone + cấu hình ---
git clone https://github.com/Sper-il/bot.git && cd bot
cp .env.example .env && nano .env
#   Bắt buộc: POSTGRES_PASSWORD, SECRET_KEY, TELEGRAM_BOT_TOKEN,
#              GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, DOMAIN, BASE_URL
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # SECRET_KEY

# --- Deploy ---
sudo bash deploy/install.sh
docker compose ps
curl -s http://localhost:8000/healthz | python3 -m json.tool
```

### 2.3 Miễn phí 100% — không cần domain

Không có domain? Dùng **Cloudflare Tunnel** (miễn phí, cần domain Cloudflare) hoặc
**nip.io** / **sslip.io** — IP trực tiếp làm domain:

```bash
# Đổi DOMAIN trong .env thành IP của instance:
DOMAIN=123.45.67.89
BASE_URL=https://123.45.67.89
```

Nhưng **Google OAuth cần HTTPS** → IP thô không đăng nhập được.

**Giải pháp free 100%: Cloudflare Tunnel**
```bash
# Trên máy local (hoặc máy trong VM)
cloudflared tunnel --url http://localhost:8000
# -> ra URL dạng https://xxx-yyy-zzz.trycloudflare.com
```
Dùng URL đó cho `BASE_URL` + OAuth redirect URI. URL này **đổi mỗi lần restart**
→ không ổn định cho production, nhưng OK để test.

**Cách ổn định free:** dùng `sslip.io`:
```bash
# Domain tự động trỏ về IP: 123-45-67-89.sslip.io
DOMAIN=123-45-67-89.sslip.io
BASE_URL=https://123-45-67-89.sslip.io
```
→ Cần SSL cho domain này. Dùng **Let's Encrypt** qua nginx + certbot (đã có sẵn
trong `deploy/`). Let's Encrypt cấp cert cho `sslip.io`? **Không** — chỉ cấp cho
domain bạn sở hữu.

**⇒ Kết luận: muốn OAuth hoạt động, cần domain thật (~200-500k/năm) hoặc Cloudflare
Tunnel với domain của bạn trên Cloudflare (free tier).**

---

## 3. Render Free — 0 đồng, nhưng có giới hạn lớn

### 3.1 Giới hạn

| Hạn mục | Free |
|---|---|
| Instance | 0.1 CPU / 512 MB RAM |
| Số giờ | 750 giờ/tháng/workspace (≈ 1 service 24/7) |
| Ngủ | Sau **15 phút** không có HTTP request **hoặc WebSocket message** |
| Cold start | ~50 giây |
| Filesystem | **Ephemeral** → mất hết khi restart/spindown |
| **Background worker** | **❌ KHÔNG có free tier** (từ $7/tháng) |
| **Free Postgres** | 1 DB, 1GB, **hết hạn 30 ngày** |
| **SMTP port 25/465/587** | **❌ bị chặn** → không gửi email được |
| Bandwidth | Giới hạn, vượt → tính phí hoặc suspend |

### 3.2 Kịch bản dùng được (0 đồng)

Chạy **1 web service duy nhất** chứa cả 3 tiến trình:

```
Dockerfile CMD  →  python src/vn30_supertrend_bot.py ui ...
                     ├── web server (port $PORT)
                     ├── bot loop (FireAnt)
                     └── notify worker (queue)
```

Cần chỉnh 3 thứ:
1. `BOT_RUN_IN_WEB=1` (mặc định — đã hỗ trợ)
2. `DATABASE_URL` **không set** → SQLite trong container → **mất dữ liệu mỗi lần deploy**
   - Chấp nhận được nếu chỉ demo
3. **Không dùng email** (SMTP bị chặn) → chỉ dùng Telegram

### 3.3 Giữ service không bị ngủ

Render cho phép giữ free instance sống bằng **cron ping** (uptime monitor):
- UptimeRobot (free): ping `https://bot-2bwx.onrender.com/healthz` mỗi 5 phút
- Hoặc GitHub Actions cron mỗi 10 phút gọi `/healthz`

> ⚠ Vẫn có **cold start 50s** sau khi ngủ. Người dùng mở web có thể phải chờ.

### 3.4 Kịch bản "1 đồng/tháng" — dùng Render nhưng có DB thật

Thay vì free Postgres (hết hạn 30 ngày), dùng **Neon** (free tier PostgreSQL):
- https://neon.tech — free tier: 0.5 GB storage, **không hết hạn**
- Dùng cho: `users`, `signals`, `alert_channels`

```bash
# .env
DATABASE_URL=postgresql://user:pass@ep-xxx.region.aws.neon.tech/vn30bot?sslmode=require
```

Khi đó Render free web service + Neon free = **0 đồng, DB lâu dài**.

---

## 4. Railway Free — $5 credit/tháng, không cần card

| Hạn mục | Free |
|---|---|
| Credit | **$5/tháng** (reset mỗi chu kỳ, không cộng dồn) |
| Services | 1 project, tối đa 3 services, mỗi service 1 vCPU / 0.5 GB RAM |
| Postgres + Redis | ✅ có (single-node) |
| Volume | 0.5 GB |
| Ngủ | Sau 5-10 phút **không có outbound traffic** |
| SMTP | ✅ không chặn |

### 4.1 ⭐ Mẹo quan trọng — bot tự giữ service không ngủ

Railway ngủ service khi **không có outbound traffic**. Bot của bạn:
- liên tục gọi FireAnt (outbound) → **không bao giờ ngủ** ✅
- worker Redis polling → không ngủ ✅

Nên kiến trúc 3 service của bạn **chạy được** trên Railway Free:

```
railway up --service vn30-bot      # bot: gọi FireAnt liên tục -> không ngủ
railway up --service vn30-notify   # worker: poll Redis -> không ngủ
railway up --service vn30-web      # web: ngủ được, chấp nhận
```

**Cảnh báo**: `$5` là credit cho **CPU + RAM + egress + volume** cùng lúc.
$5 ≈ 500 MB RAM 24/7 + 0.25 vCPU 24/7 + 100GB egress.
3 service Python + Postgres + Redis sẽ **dùng hết $5 trong ~2-3 tuần** → hết credit
→ dừng đến kỳ sau. Cần theo dõi.

### 4.2 Filesystem có thật

Railay cho volume 0.5 GB → có thể lưu SQLite + cache nến → **không mất dữ liệu**
khi restart. Nhưng Postgres của Railway cũng có → dùng Postgres vẫn tốt hơn.

---

## 5. VPS giá rẻ — ổn định nhất, ~$4-6/tháng

| Nhà cung cấp | Giá | Ghi chú |
|---|---|---|
| **Hetzner CX22** | €3.79/tháng | 2 vCPU / 4GB, **rẻ nhất**, EU |
| Hetzner Singapore | €4-5/tháng | Ping thấp hơn tới VN |
| **VPS Việt Nam** (VPS không tên, 128share...) | 100-200k/tháng | Ping ~10-30ms, **nhanh nhất tới VN** |
| DigitalOcean | $6/tháng | 1 vCPU / 1GB |
| AWS Lightsail | $5/tháng | 1GB |

> Với bot tín hiệu, **ping thấp tới VN** quan trọng hơn cấu hình cao → VPS Việt Nam
> là lựa chọn tốt nhất về mặt kỹ thuật.

---

## 6. So sánh theo nhu cầu thực tế

### Kịch bản A — Demo / test (0 đồng, chấp nhận giới hạn)
```
Render Free (1 web service) + Neon PostgreSQL (free) + Telegram
→ 0 đồng. Mất dữ liệu nếu không dùng Neon. Không gửi email.
```

### Kịch bản B — Production nhiều user, 0 đồng (Oracle Cloud)
```
Oracle Cloud Always Free (2 OCPU / 12GB) + docker compose (đủ cho cả stack)
+ domain (~$3/năm) hoặc Cloudflare Tunnel
→ 0 đồng/tháng + domain. Ổn định, không ngủ, SMTP OK, Postgres OK.
```

### Kịch bản C — Production, ít tiền, ít rủi ro (Railway Free → Hobby)
```
Railway Free tháng đầu ($5) → nếu đủ dùng thì giữ, không thì Hobby $5/tháng
→ $5/tháng. Đơn giản nhất, deploy bằng 1 lệnh.
```

### Kịch bản D — Production chuẩn ($4-6/tháng)
```
Hetzner / VPS Việt Nam + docker compose + Cloudflare DNS + Let's Encrypt
→ Ổn định nhất, kiểm soát hoàn toàn.
```

---

## 7. Tổng kết — khuyến nghị theo giai đoạn

| Giai đoạn | Khuyến nghị | Chi phí |
|---|---|---|
| Test hiện tại | Render Free (đang chạy) | $0 |
| Có user thật, muốn 0 đồng | **Oracle Cloud Always Free** | $0 + domain |
| Muốn đơn giản, chấp nhận $5 | Railway Free/Hobby | $0-5/tháng |
| Có tiền, muốn chắc chắn | VPS Việt Nam / Hetzner | $4-6/tháng |

**Khuyến nghị cuối: Oracle Cloud Always Free** — vì:
1. Vĩnh viễn free, không giới hạn tháng
2. Đủ RAM (12GB) cho cả 5 container + Postgres + Redis
3. **SMTP không bị chặn** → email hoạt động
4. **Worker free** → tách bot khỏi web, deploy web không gián đoạn tín hiệu
5. Postgres self-host → không mất dữ liệu
6. Chạy ARM → tiết kiệm vượt mức free

**Rào cản duy nhất:** cần thẻ Visa/Master để xác minh (không bị charge) và
tìm được shape ARM (thường hết capacity — thử region khác hoặc AD khác).

---

## 8. Script hỗ trợ

```bash
# Kiểm tra cấu hình hiện tại cho deploy
python scripts/render_env_list.py     # env vars cần cho Render
python scripts/oauth_setup.py        # hướng dẫn + kiểm tra OAuth

# Deploy lên VPS chuẩn (Oracle/Hetzner/VPS VN)
sudo bash deploy/install.sh
```
