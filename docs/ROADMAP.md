# Lộ trình sản phẩm — Bot VN30F1M Supertrend

Tài liệu này gồm lộ trình kỹ thuật và mô hình kinh doanh (gói giá, license,
thanh toán) cho giai đoạn tiếp theo.

---

## 1. Trạng thái hiện tại

| Hạng mục | Trạng thái |
|---|---|
| Nguồn dữ liệu FireAnt (browser headers, days=5, cache dùng chung) | ✅ |
| Tiền cảnh báo distance-to-ST (PRE / ENTRY / FILL) + chống spam | ✅ |
| Schema đa người dùng PostgreSQL + dual-backend SQLite | ✅ |
| Google OAuth + session (HttpOnly, CSRF state) | ✅ |
| Telegram notifier (1 bot chung, deep-link, webhook) | ✅ |
| Email notifier (SMTP + template HTML responsive) | ✅ |
| Queue worker (Redis) — bot loop không bị chặn | ✅ |
| Docker Compose + nginx + SSL Let's Encrypt | ✅ |
| Giao diện: login / settings / history + SSE realtime | ✅ |
| Tài liệu: README / ARCHITECTURE / OPERATIONS / ROADMAP | ✅ |

**Còn thiếu để bán thật** (xem §4).

---

## 2. Lộ trình kỹ thuật

### Phase A — Hoàn thiện sẵn sàng bán (1–2 tuần)

| # | Việc | Mô tả | Ưu tiên |
|---|---|---|---|
| A1 | **License key + hạn dùng** | Sinh key ký số (HMAC), gắn vào `users.license_key`, kiểm tra hạn ở `/api/me`. Hết hạn → chỉ xem, không nhận cảnh báo. | P0 |
| A2 | **Đăng ký + trả phí tự động** | Stripe Checkout + webhook `checkout.session.completed` → tạo user + gán license. | P0 |
| A3 | **Trang giá + trang thanh toán** | `/pricing.html`, `/checkout.html`, trạng thái subscription. | P0 |
| A4 | **Giới hạn tài khoản free** | 1 kênh Telegram, ngưỡng cảnh báo ≥ 1.5 điểm, không gửi email. | P0 |
| A5 | **Trang quản trị (admin)** | Danh sách user, đổi trạng thái, gia hạn thủ công, xem signal toàn hệ thống. | P1 |
| A6 | **Rate-limit & chống lạm dụng** | Giới hạn số user/kênh, chặn IP lạ, cảnh báo khi 1 tài khoản spam. | P1 |
| A7 | **Email xác minh / quên mật khẩu** | Người dùng không dùng Google vẫn vào được bằng email. | P2 |
| A8 | **Metric & dashboard nội bộ** | Số tín hiệu/ngày, tỉ lệ gửi thành công, độ trễ nguồn dữ liệu. | P1 |

### Phase B — Cải thiện sản phẩm (2–4 tuần)

| # | Việc | Mô tả |
|---|---|---|
| B1 | **Thêm khung thời gian tuỳ chỉnh** | User chọn khung riêng (vd 3m, 10m) thay vì chỉ 1/5/15/30/60m. |
| B2 | **Cảnh báo theo vùng giá** | Chỉ báo khi giá nằm trong khoảng user quan tâm (vd 1750–1800). |
| B3 | **Đa kênh cho 1 user** | Cho phép nhiều chat Telegram / nhiều email mỗi user. |
| B4 | **Lịch sử có thể lọc nâng cao** | Lọc theo ngày, hướng, mức, kết quả (thắng/thua). |
| B5 | **Backtest trên web** | Chạy backtest đa tham số ngay trên trang (hiện có sẵn ở local). |
| B6 | **Thêm chỉ báo phụ trợ** | VWAP, EMA, volume profile cạnh Supertrend. |
| B7 | **Push notification cho web** | Web Notification API + service worker khi tab đang mở. |
| B8 | **Thông báo trạng thái bot** | Báo cho admin khi FireAnt lỗi / bot restart. |

### Phase C — Mở rộng (1–2 tháng)

| # | Việc | Mô tả |
|---|---|---|
| C1 | **Thêm hợp đồng khác** | VN30F1H, VN30F2M, VN30F1G… dùng chung 1 pipeline. |
| C2 | **Provider dự phòng** | VNDIRECT websocket / fireant thứ 2 — tự chuyển khi lỗi. |
| C3 | **Ứng dụng mobile** | PWA hoặc app React Native cho iOS/Android. |
| C4 | **Tín hiệu theo ngày** | Bảng tổng hợp tín hiệu trong ngày + thống kê tỉ lệ thắng. |
| C5 | **Cộng đồng** | Bảng xếp hạng, chia sẻ tín hiệu, bình luận. |
| C6 | **White-label** | Cho đối tác thương mại dùng domain riêng + logo riêng. |
| C7 | **Multi-region** | Deploy 2 khu vực, failover tự động khi 1 khu vực lỗi. |

---

## 3. Mô hình kinh doanh

### 3.1 Định vị
> *"Biết trước khi có điểm vào lệnh VN30F1M — thay vì chờ nến đóng."*

Khác biệt cốt lõi so với app tín hiệu thông thường: **tiền cảnh báo (PRE)** cho
biết trước khoảng 5 phút giá chạm đường Supertrend.

### 3.2 Gói giá (đề xuất)

| Gói | Giá | Tính năng |
|---|---|---|
| **Free** | 0₫ | 1 kênh Telegram, ngưỡng ≥ 1.5 điểm, lịch sử 7 ngày, không email. |
| **Basic** | 99k/tháng | Telegram + Email, ngưỡng ≥ 1.0 điểm, lịch sử đầy đủ, cảnh báo mọi khung. |
| **Pro** | 249k/tháng | Tất cả kênh, ngưỡng ≥ 0.5 điểm, cảnh báo ở mức PRE sớm nhất, hỗ trợ ưu tiên. |
| **Team** | 599k/tháng | 5 tài khoản, nhật ký giao dịch dùng chung, API. |

> Giá tham khảo — cần kiểm chứng bằng khảo sát thị trường thực tế.

### 3.3 Đơn vị tiền tệ
Nếu bán ra thị trường quốc tế: USD, thanh toán Stripe.

### 3.4 Tính giá trị cho người dùng
- 1 lệnh VN30F1M = 10.000 điểm × giá trị hợp đồng.
- Điểm 1 index = 10.000 × 1 điểm VN30 ≈ 12.000 đồng.
- Lợi nhuận 1 lệnh thường 3–8 điểm → 36.000–96.000 đồng.
- Cảnh báo sớm 5 phút giúp chuẩn bị tâm lý + đặt lệnh limit sớm hơn.

---

## 4. Checklist trước khi bán thật

### Kỹ thuật
- [ ] FireAnt ổn định trên IP VPS thật (test ≥ 3 ngày liên tục)
- [ ] Provider dự phòng đã sẵn sàng (nếu FireAnt chặn)
- [ ] License key + kiểm tra hạn dùng
- [ ] Thanh toán tự động (Stripe) hoạt động end-to-end
- [ ] Trang giá + điều khoản sử dụng + chính sách bảo mật
- [ ] Trang quản trị để hỗ trợ khách hàng
- [ ] Email giao dịch (chào mừng, nhắc gia hạn, hết hạn) qua SendGrid/Mailgun
- [ ] Rate-limit chống lạm dụng + chống spam đăng ký
- [ ] Monitoring + cảnh báo admin (UptimeRobot + Telegram)
- [ ] Backup tự động đã test khôi phục thành công
- [ ] Domain + SSL production (không phải staging)
- [ ] Test với 5–10 user thật trong ≥ 1 tuần

### Pháp lý & kinh doanh
- [ ] Công ty / cá nhân đăng ký kinh doanh hợp lệ
- [ ] Điều khoản sử dụng (ToS) + chính sách bảo mật (Privacy Policy)
- [ ] Tuyên bố miễn trừ trách nhiệm rõ ràng (không phải lời khuyên đầu tư)
- [ ] Quy định về tư vấn đầu tư tại nơi bán (Liên hệ tư vấn pháp lý)
- [ ] Xử lý thuế cho doanh thu (Hoa Kỳ / VN)
- [ ] Chính sách hoàn tiền

### Marketing
- [ ] Landing page có giá + tính năng + bằng chứng (backtest thật)
- [ ] Tài khoản demo miễn phí có giới hạn
- [ ] Hướng dẫn nhanh 3 phút (video)
- [ ] Kênh: Facebook group trading, Telegram group, YouTube

---

## 5. Rủi ro kinh doanh

| Rủi ro | Mức | Giảm thiểu |
|---|---|---|
| **FireAnt chặn IP VPS** | Cao | Test sớm trên VPS thật; provider dự phòng; chấp nhận có thể phải đổi IP |
| **FireAnt đổi API / đóng dịch vụ** | Cao | Provider là interface; có thể thay thế trong 1–2 ngày |
| **Chưa có bản quyền dữ liệu** | Trung bình | Nêu rõ nguồn dữ liệu trong ToS; đây là điểm rủi ro chung của mọi bot VN |
| **Tín hiệu thua nhiều** | Cao | Minh bạch hiệu suất thật (backtest + live), không hứa hẹn lợi nhuận |
| **Chính sách Google OAuth** | Thấp | Chỉ dùng để đăng nhập, không thu thập dữ liệu ngoài phạm vi |
| **Khách không trả tiền** | Trung bình | Gói free giới hạn nghiêm; giá trị PRE là khác biệt chính |
| **Cạnh tranh** | Trung bình | Ứng dụng riêng có panel PRE + nhiều kênh + giá thấp |

---

## 6. Chỉ số cần đo (KPI)

| Chỉ số | Mục tiêu 3 tháng |
|---|---|
| Số user đăng ký | 500 |
| Tỉ lệ chuyển free → trả phí | 5–8% |
| Tỉ lệ giữ user sau 30 ngày | > 40% |
| Số tín hiệu gửi/ngày | > 200 |
| Tỉ lệ gửi thành công | > 98% |
| Thời gian trễ nguồn dữ liệu | < 2 phút (giờ giao dịch) |
| Doanh thu MRR | 30–50 triệu đồng |

---

## 7. Backlog giao diện (chi tiết)

Xem đầy đủ tại [`UI_IMPROVEMENTS.md`](UI_IMPROVEMENTS.md).

Tóm tắt các hạng mục P0 còn lại:

| Hạng mục | Trạng thái |
|---|---|
| Panel "Tín hiệu sắp tới" (PRE) | ✅ Đã làm |
| Nút "Ghi lệnh" tách bạch ở card header | ✅ Đã làm |
| Trang login / settings / history | ✅ Đã làm |
| Push realtime qua SSE | ✅ Đã làm |
| Biểu đồ candlestick + đường ST (thay đường line) | ⬜ Chưa làm |
| Chế độ tối tự động theo giờ giao dịch | ⬜ Chưa làm |
| PWA (cài được, có badge thông báo) | ⬜ Chưa làm |
| Responsive mobile: kiểm tra lại từng card | ⬜ Chưa làm |
| Tải lịch sử tín hiệu ra CSV | ⬜ Chưa làm |
| Bảng so sánh hiệu suất các khung | ⬜ Chưa làm |
