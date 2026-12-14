# Railway Free — 0 đồng, không cần thẻ, URL cố định

> **Dùng khi:** bạn không có thẻ tín dụng và không muốn nhập thông tin thanh toán.
>
> **Kết quả:** `https://vn30-bot.up.railway.app` — URL **cố định**, HTTPS, miễn phí.
> Bot chạy realtime quét FireAnt liên tục (chính traffic này giữ service không ngủ).

---

## 1. Sự thật cần biết trước (đừng bị bất ngờ)

| Tiêu chí | Railway Free |
|---|---|
| Giá | **0đ/tháng**, **không cần thẻ** ✅ |
| URL | `*.up.railway.app` cố định, HTTPS ✅ |
| Ngủ | ⚠️ **Có cơ chế ngủ sau 5-10 phút KHÔNG có outbound traffic** |
| Cách chống ngủ | Bot gọi FireAnt `wss://tradestation.fireant.vn/quote` liên tục → **có outbound → không ngủ** ✅ |
| Credit | $5/tháng, đủ cho **1 service gộp** (web+bot+worker, SQLite) ✅ |
| DB | SQLite trên volume 0.5GB free (không mất khi deploy lại) ✅ |
| SMTP | ✅ gửi email bình thường (khác Render) |
| Card | ❌ **không cần** |

> ⚠️ Railway **tự động ngủ nếu bot không gửi traffic ra ngoài**.
> Bot của bạn luôn có kết nối tới FireAnt và heartbeat DB → giữ sống.
> Nếu FireAnt bảo trì, service có thể ngủ → tự thức khi có request vào URL.
> Đây là điểm khác biệt lớn nhất so với Oracle (luôn bật 100%).

---

## 2. Cấu hình trong repo (đã chuẩn bị sẵn)

- `railway.json` — start command chạy **duy nhất 1 container**: web + bot + notify worker
  (`BOT_RUN_IN_WEB=1`, `WORKER_ENABLED=1`, `WORKER_SEPARATE=0`, không Redis)
- `scripts/railway_setup.py` — in ra các lệnh set biến môi trường, tránh gõ tay

---

## 3. Deploy từng bước (dashboard — dễ nhất)

### 3.1 Tạo tài khoản + project

1. Vào https://railway.com → **Sign up with GitHub** (không hỏi thẻ)
2. Dashboard → **New Project** → **Empty Project**
3. **Deploy from GitHub repo** → chọn `Sper-il/bot` → branch `main`
   - Railway tự đọc `railway.json` + `Dockerfile`

### 3.2 Thêm volume (QUAN TRỌNG — tránh mất DB)

Trong project → **New** → **Volume** → mount path:

```
/app/data
```

> SQLite của app nằm ở `/app/data/user.db` (xem `src/db.py`).
> Không có volume → **mất toàn bộ user/signals mỗi lần redeploy**.

### 3.3 Đặt biến môi trường

Vào service → tab **Variables** → **Raw Editor**, paste (điền secret của bạn):

```ini
BASE_URL=https://vn30-bot.up.railway.app
GOOGLE_REDIRECT_URI=https://vn30-bot.up.railway.app/auth/google/callback
GOOGLE_CLIENT_ID=100649299688-....apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-...
TELEGRAM_BOT_TOKEN=9234739560:...
TELEGRAM_BOT_USERNAME=VOLSUPERTREND_VN30F1M_BOT
TELEGRAM_WEBHOOK_SECRET=<chuoi-ngau-nhien>
SECRET_KEY=<chuoi-ngau-nhien-48-ky-tu>
BOT_SOURCE=fireant
BOT_RUN_IN_WEB=1
WORKER_ENABLED=1
WORKER_SEPARATE=0
TZ=Asia/Ho_Chi_Minh
```

**Không set** `DATABASE_URL` và `REDIS_URL` → app tự dùng SQLite + queue bộ nhớ.

> Tạo URL public: tab **Settings** → **Networking** → **Generate Domain**
> → Railway cho `https://vn30-bot-production.up.railway.app`. Dùng URL **đó** thay vì ví dụ ở trên.

### 3.4 Deploy + lấy URL thật

Railway tự deploy khi push code. Sau khi xong:
- Copy URL thật từ **Settings → Networking → Public Domain**
- Sửa lại `BASE_URL` + `GOOGLE_REDIRECT_URI` trong Variables cho khớp URL thật
- Deploy lại (hoặc đợi auto-redeploy)

### 3.5 Cập nhật Google OAuth + Telegram

Google Console → OAuth client → Authorized redirect URIs:
```
https://<url-thật>.up.railway.app/auth/google/callback
```

Webhook Telegram tự động đăng ký qua app (khi `BASE_URL` đúng). Kiểm tra trong logs:
```
$ railway logs
```

---

## 4. Cách làm bằng CLI (nếu thích)

Windows PowerShell:
```powershell
# Cài Railway CLI (1 lần)
powershell -ExecutionPolicy ByPass -c "irm https://railway.com/install.ps1 | iex"

railway login                          # mở browser, đăng nhập GitHub
railway init                           # tạo project mới
railway volume add -m /app/data        # volume SQLite
python scripts/railway_setup.py        # xem các lệnh set biến
railway up                             # deploy
railway logs                           # xem log realtime
```

---

## 5. Kiểm tra sau deploy

```powershell
curl https://<url-thật>.up.railway.app/healthz
railway logs
```

Trong log phải thấy:
```
[bot] Khởi động bot: source=fireant ...
DB sẵn sàng (backend=sqlite)
```

Mở URL → đăng nhập Google → Dashboard hiện tín hiệu realtime qua SSE.

---

## 6. Xử lý sự cố

| Triệu chứng | Fix |
|---|---|
| Service ngủ, web chậm lần đầu | Đợi ~10-30s cold start; kiểm tra bot log có chạy không |
| Mất dữ liệu sau redeploy | Chưa mount volume `/app/data` → làm mục 3.2 |
| `redirect_uri_mismatch` | `BASE_URL`, `GOOGLE_REDIRECT_URI`, Google Console phải **giống hệt** |
| Hết $5 credit giữa tháng | Giảm tần suất quét (tăng interval bot), hoặc chuyển sang Oracle khi có thẻ |
| Telegram không nhận | `railway logs` xem lỗi webhook; set lại `BASE_URL` rồi redeploy |
| Build lỗi Docker | Đảm bảo repo có `Dockerfile` + `railway.json` ở root |

---

## 7. So sánh nhanh: Railway vs Oracle

| | Railway Free | Oracle Always Free |
|---|---|---|
| Thẻ | ❌ không cần | ✅ bắt buộc nhập |
| URL cố định | ✅ `*.up.railway.app` | ⚠️ cần Worker/domain |
| 24/7 tuyệt đối | ⚠️ ngủ nếu hết outbound | ✅ luôn bật |
| RAM | 512MB | 12GB |
| DB | SQLite 0.5GB volume | Postgres full |
| Độ khó | ⭐ dễ | ⭐⭐⭐ khó |

> **Khuyến nghị:** dùng Railway ngay (không thẻ, đơn giản).
> Nếu sau này bạn có thẻ và muốn 24/7 tuyệt đối → chuyển sang
> [`docs/ORACLE_DEPLOY.md`](ORACLE_DEPLOY.md).

---

## 8. Lưu ý quan trọng về "miễn phí"

- Railway Free là $0 **vĩnh viễn** (không phải trial 30 ngày), **không cần thẻ**.
- $5 credit là **hạn mức dùng tài nguyên**, không phải tiền bị trừ. Hết credit → service dừng đến đầu tháng sau.
- 1 service gộp (web+bot+worker + SQLite) dùng ~ $2-4/tháng → **nằm trong hạn mức**.
- Không tạo thêm Postgres/Redis riêng (mỗi cái tốn thêm RAM/credit).
