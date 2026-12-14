# Deploy Oracle Cloud Always Free — 0 đồng, 24/7, URL cố định

> **Mục tiêu:** bot chạy realtime 24/7, có đường link HTTPS cố định, **không mất phí**.
>
> **Kiến trúc được khuyến nghị:**
> ```
> Trình duyệt user
>      │  https://vn30-bot.<account>.workers.dev   (URL cố định, MIỄN PHÍ)
>      ▼
> Cloudflare Worker (proxy, terminate TLS, SSE/WebSocket OK)
>      │  http://<IP-ORACLE>:8000
>      ▼
> Oracle VM Always Free (2 OCPU / 12GB, chạy mãi, không ngủ)
>      └── nginx → app (web/API/SSE) + bot + notify → postgres + redis
> ```
>
> **Tại sao không dùng Render/Railway/Koyeb free?:** đều ngủ khi idle (15p/5p/1h),
> filesystem tạm thời mất DB, hoặc worker tính tiền. Oracle Always Free là option duy nhất
> cho đủ 3 tiêu chí: **free vĩnh viễn + realtime + link cố định**.

---

## 0. Chi phí

| Hạng mục | Chi phí |
|---|---|
| Oracle VM A1.Flex 2 OCPU / 12GB RAM | **0đ vĩnh viễn** (Always Free) |
| Cloudflare Workers (100k request/ngày) | **0đ** (Free plan) |
| URL `*.workers.dev` | **0đ**, cố định |
| SSL | **0đ** (Cloudflare terminate) |
| Postgres + Redis | **0đ** (chạy trong VM) |
| Telegram / Email (SMTP thường) | **0đ** |
| **Tổng** | **0đ/tháng** |

> ⚠️ Oracle yêu cầu thẻ Visa/Master khi đăng ký để xác minh danh tính,
> nhưng **không trừ tiền** nếu bạn chỉ dùng resource Always Free.
> region phải chọn đúng **Home Region** (không đổi sau): chọn **Singapore** hoặc **Japan East**.

---

## 1. Tạo VM Oracle Always Free

1. Đăng ký / đăng nhập: https://www.oracle.com/cloud/free/
2. Console → **Compute** → **Instances** → **Create instance**
3. Điền:
   - **Name**: `vn30-bot`
   - **Image**: `Canonical Ubuntu 24.04` (ARM64)
   - **Shape**: `VM.Standard.A1.Flex`
   - **OCPU**: `2`, **Memory**: `12 GB` ⚠️ **không vượt** (Oracle tự tắt máy nếu vượt hạn mức)
   - **Boot volume**: 100 GB (trong 200GB free)
   - **SSH keys**: tạo mới, tải file private key về máy (`oci_key.key`)
   - **Network**: để default VCN; **không cần** public IP riêng (dùng ephemeral IP là được)
4. Create. Nếu báo `Out of host capacity` → đổi Availability Domain hoặc thử lại sáng sớm.
   (Alternative: `VM.Standard.E2.1.Micro` — 1 vCPU/1GB, chạy được nhưng chật.)
5. Lưu lại **Public IP** của instance (ví dụ `123.45.67.89`).

### 1.1 Reserve IP tĩnh (khuyến nghị — vẫn 0đ)

Ephemeral IP giữ nguyên qua reboot/stop-start, nhưng **đổi nếu bạn xóa và tạo lại VM**.
Để URL cố định tuyệt đối, reserve IP (miễn phí trên Always Free):

Console → **Networking** → **IP Addresses** → **Reserve Public IP Address**
→ scope **Regional**, compartment đúng → Reserve. Sau đó:
Instance → **Attached VNICs** → VNIC primary → **IP Addresses** → ⋯ → **Edit**
→ Public IP Type: **Reserved public IP** → chọn IP vừa reserve → Save.

> IP này thuộc về tài khoản, không đổi dù recreate VM. Cập nhật `ORIGIN` trong Worker nếu IP đổi.

### 1.2 Mở firewall (Security List)

Console → Instance → **Subnet** → **Default Security List** → **Ingress Rules** → Add:

| Source | Protocol | Port | Mục đích |
|---|---|---|---|
| `0.0.0.0/0` | TCP | 22 | SSH (nên restrict về IP nhà bạn) |
| `0.0.0.0/0` | TCP | 8000 | nginx origin ← Cloudflare Worker |

> ⚠️ **Không cần mở 80/443** nếu dùng Worker (Worker forward tới cổng 8000).
> Nếu dùng domain riêng + Let's Encrypt thì mở thêm 80/443.

### 1.3 Kết nối SSH

Windows (PowerShell):
```powershell
# Đổi quyền private key (bắt buộc trên Windows)
icacls .\oci_key.key /inheritance:r
icacls .\oci_key.key /grant:r "$($env:USERNAME):(R)"

ssh -i .\oci_key.key ubuntu@123.45.67.89
```

---

## 2. Deploy bot (1 lệnh)

Trên VM, sau khi SSH vào:

```bash
sudo bash -c "$(curl -fsSL https://raw.githubusercontent.com/Sper-il/bot/main/deploy/oci_setup.sh)"
```

Hoặc clone trước để sửa `.env`:
```bash
git clone https://github.com/Sper-il/bot.git /opt/vn30-bot
cd /opt/vn30-bot
sudo nano .env     # điền TELEGRAM_BOT_TOKEN, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, SMTP
sudo bash deploy/oci_setup.sh
```

Script tự động:
- Cài Docker + Compose
- Sinh `POSTGRES_PASSWORD`, `SECRET_KEY`, `TELEGRAM_WEBHOOK_SECRET` ngẫu nhiên
- Set `NGINX_MODE=http` (chế độ Worker proxy, bỏ qua certbot)
- Build + start 8 container
- Đăng ký webhook Telegram
- Cài cron healthcheck (tự restart container lỗi)

Kiểm tra:
```bash
docker compose ps
curl -s http://localhost:8000/healthz
docker compose logs -f bot
```

---

## 3. Tạo URL HTTPS cố định miễn phí (Cloudflare Workers)

### 3.1 Tạo Worker

1. Đăng nhập https://dash.cloudflare.com → **Workers & Pages** → **Create** → **Create Worker**
2. Đặt tên (cố định): `vn30-bot` → URL sẽ là `https://vn30-bot.<your-account>.workers.dev`
3. Paste nội dung [`deploy/cloudflare/worker.js`](../deploy/cloudflare/worker.js) vào editor
4. **Sửa dòng `ORIGIN`** thành IP VM của bạn:
   ```js
   const ORIGIN = "http://123.45.67.89:8000";
   ```
5. **Deploy**

> Cloudflare SEO (Workers.dev) đã terminate TLS — origin chỉ cần HTTP.
> Worker proxy SSE (`/api/stream`) bằng cách trả response stream nguyên vẹn,
> **không buffer** → dashboard realtime hoạt động bình thường.
> WebSocket upgrade cũng được pass-through nếu sau này bạn thêm WS.

### 3.2 Cập nhật bot dùng URL mới

Trên VM:
```bash
cd /opt/vn30-bot
sudo PUBLIC_URL=https://vn30-bot.<your-account>.workers.dev bash deploy/oci_setup.sh
```

Script sẽ tự:
- `BASE_URL` = URL Worker
- `GOOGLE_REDIRECT_URI` = `<URL>/auth/google/callback`
- `NGINX_MODE=http`
- Re-register webhook Telegram với URL mới

Kiểm tra từ máy bạn:
```powershell
curl https://vn30-bot.<your-account>.workers.dev/healthz
```

---

## 4. Google OAuth

Vào https://console.cloud.google.com/apis/credentials → chọn OAuth client (ID `100649299688-...`) →
**Authorized redirect URIs** → thêm:

```
https://vn30-bot.<your-account>.workers.dev/auth/google/callback
```

Kiểm tra trên VM:
```bash
cd /opt/vn30-bot
docker compose exec -T app python scripts/oauth_setup.py --check
```

> OAuth client secret đã có trong `.env` (điền lúc setup).
> Redirect URI **phải khớp chính xác** `BASE_URL` trong `.env`.

---

## 5. Telegram

Bot: `@VOLSUPERTREND_VN30F1M_BOT`

Sau khi chạy script với `PUBLIC_URL`, webhook là:
`https://vn30-bot.<account>.workers.dev/telegram/webhook`

Kiểm tra:
```bash
docker compose exec -T app python src/setup_telegram.py --check
```

---

## 6. Email ( SMTP )

Oracle **không chặn** port 25/465/587 (khác Render). Điền vào `.env`:
```ini
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your@gmail.com
SMTP_PASS=your-16-char-app-password
SMTP_SECURITY=starttls
SMTP_FROM=your@gmail.com
```
```bash
docker compose up -d --force-recreate
```

---

## 7. Vận hành hàng ngày

```bash
cd /opt/vn30-bot

# Trạng thái
docker compose ps

# Log realtime
docker compose logs -f bot          # tín hiệu FireAnt
docker compose logs -f app          # web/SSE
docker compose logs -f notify       # gửi Telegram/Email

# Restart / update code
git pull && sudo bash deploy/oci_setup.sh

# DB backup (đã có sẵn)
sudo bash deploy/backup.sh

# Health
curl -s http://localhost:8000/healthz | python3 -m json.tool
```

---

## 8. Phòng sự cố

| Triệu chứng | Nguyên nhân | Fix |
|---|---|---|
| Worker trả `502` | Sai IP `ORIGIN` hoặc VM tắt | Sửa `ORIGIN`, kiểm tra `curl http://IP:8000/healthz` trên VM |
| Dashboard không cập nhật SSE | Worker buffer response | Đảm bảo用了 worker.js bản mới (`return upstream` thẳng) |
| OAuth `redirect_uri_mismatch` | Redirect URI khác BASE_URL | Đồng bộ Google Console + `.env` + chạy lại script với PUBLIC_URL |
| Telegram không nhận lệnh | Webhook trỏ URL cũ | `python src/setup_telegram.py --url <PUBLIC_URL>` |
| Oracle tự tắt VM | Vượt hạn mức Always Free | Kiểm tra OCPU/RAM ≤ 2/12GB; không tạo thêm instance |
| `Out of host capacity` | Hết slot A1 | Đổi AD / thử lại / dùng E2.1.Micro |
| Hết dung lượng | >200GB | `docker system prune -a`, xóa log cũ |

---

## 9. Phụ lục: tại sao không dùng các option khác

| Option | Lý do loại |
|---|---|
| Render Free | Ngủ sau 15p; worker $7/tháng; DB hết hạn 30 ngày; SMTP bị chặn |
| Railway Free | $5 credit/tháng, app+DB chạy 24/7 vượt ngân sách; ngủ 5-10p nếu không outbound |
| Koyeb Free | Scale to zero sau 1h idle, không disable được; 0.1 vCPU quá yếu |
| Cloudflare Quick Tunnel (`trycloudflare.com`) | URL **đổi mỗi restart** → không cố định; không hỗ trợ SSE |
| Cloudflare Named Tunnel | URL cố định nhưng **bắt buộc có domain riêng** (~200-500k/năm) → không 0đ |
| Mua domain + VPS | Có chi phí → không đúng yêu cầu 0 đồng |

> **Kết luận:** Oracle Always Free + Cloudflare Worker (`*.workers.dev`) là tổ hợp
> duy nhất cho **0đ + chạy 24/7 + HTTPS cố định + realtime SSE**.
