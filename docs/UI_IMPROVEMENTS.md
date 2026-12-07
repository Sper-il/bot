# Ghi chú cải thiện giao diện — VN30F1M Supertrend Bot

Tài liệu này là **sổ ghi nợ giao diện**: mọi điểm cần cải thiện (đã làm / đang làm / chưa làm)
đều được liệt kê ở đây kèm mức độ ưu tiên.

- Quy tắc design system: xem [`DESIGN_SYSTEM_RULES.md`](DESIGN_SYSTEM_RULES.md)
- Cập nhật gần nhất: **06/12/2026**

---

## 0. Cách dùng tài liệu này

| Cột | Ý nghĩa |
|---|---|
| **Mức** | `P0` chặn dùng · `P1` ảnh hưởng trải nghiệm · `P2` thẩm mỹ · `P3` tối ưu sau |
| **Trạng thái** | `✅ xong` · `🔄 đang làm` · `⬜ chưa làm` |
| **Mục** | `A` giao diện hiện tại · `B` sản phẩm đa người dùng |

> Mỗi lần sửa giao diện, **cập nhật bảng ở mục tương ứng** và tick trạng thái.
> Đây là nguồn sự thật duy nhất — không tạo file mới cho cùng một chủ đề.

---

# MỤC A — GIAO DIỆN HIỆN TẠI

## A1. Header

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A1.1 | Logo không trỏ về đâu có chủ đề | P2 | ✅ xong | Đã trỏ `/landing.html` |
| A1.2 | Nút "Bật thông báo" và nút "Tối" cùng hàng nhưng khác phong cách | P2 | ✅ xong | Đã chuẩn hoá: `btn-outline` cho theme, `btn` primary cho notif |
| A1.3 | Trên mobile các nút bị tràn chữ | P0 | ✅ xong | Đã chuyển sang icon-only, xem `docs/DESIGN_SYSTEM_RULES.md` §6.4 |
| A1.4 | Nút theme đổi icon nhưng **nhãn "Tối" không đổi theo** | P1 | ✅ xong | Nhãn cập nhật theo theme hiện tại |
| A1.5 | Chưa có nút **Cài đặt** (kênh thông báo, ngưỡng cảnh báo) | P1 | 🔄 đang làm | Sẽ thêm ở Phase 5 (`web/settings.html`) |
| A1.6 | Chưa hiện **trạng thái kết nối dữ liệu** (trễ bao nhiêu phút) | P1 | 🔄 đang làm | `STATE.meta.lag_min` đã có sẵn, chỉ cần hiển thị |
| A1.7 | Chưa hiện **trạng thái bot worker** (sống/t TREO) khi chạy 24/7 | P0 | 🔄 đang làm | Cần heartbeat từ `bot_health` → badge trong header |
| A1.8 | Header không có **menu người dùng** (avatar, đăng xuất) | P1 | 🔄 đang làm | Khi có multi-user |

## A2. Marquee giá

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A2.1 | Dải giá chạy ngang liên tục → gây rối mắt, khó đọc số | P1 | ⬜ chưa làm | Nên **dừng animation khi hover/focus**; hoặc thay bằng 1 dòng số cố định |
| A2.2 | Marquee chạy vô hạn → tốn CPU, và `prefers-reduced-motion` chỉ tắt animation | P2 | ✅ xong | Đã có `prefers-reduced-motion` |
| A2.3 | Không có nhãn nghĩa cho người đọc màn hình | P2 | ✅ xong | Đã có `aria-hidden="true"` (decorative) |

## A3. Thẻ khung giờ

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A3.1 | Badge tín hiệu dùng bản **mềm** ở dark mode → tương phản ~2.4:1 (dưới WCAG AA) | P0 | ✅ xong | Đã đổi sang `.badge-*-solid`, xem `DESIGN_SYSTEM_RULES.md` §2.1.1 |
| A3.2 | Khoảng cách tới đường ST hiển thị chung 4 đường → khó biết đường nào gần nhất | P1 | ✅ xong | Đã có `.st-ladder` hiển thị từng dòng |
| A3.3 | Chưa hiện **khoảng cách tới đường ST gần nhất** (thứ dùng cho tiền cảnh báo) | P1 | ✅ xong | Đã thêm panel "Tín hiệu sắp tới" (`#preCard`), xem §A11 |
| A3.4 | Thẻ khung giờ không click được để đổi khung xem | P2 | ⬜ chưa làm | Click thẻ → đổi khung giờ đang xem |

## A4. Biểu đồ (chart)

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A4.1 | Không có nút **zoom reset / fit to data** | P2 | ⬜ chưa làm | LightweightCharts hỗ trợ `chart.timeScale().fitContent()` |
| A4.2 | Không hiện giá trị crosshair rõ ràng khi rê chuột | P1 | ⬜ chưa làm | Cần legend động (giá, O/H/L/C, thay đổi) |
| A4.3 | 4 đường Supertrend chồng lên nhau → rối | P1 | ⬜ chưa làm | Cho phép **tắt/bật từng đường** bằng click vào legend |
| A4.4 | Không có chế độ **dark/light tự động** theo giờ giao dịch | P3 | ⬜ chưa làm | Ít quan trọng vì đã có toggle thủ công |
| A4.5 | Chart không có watermark/logo | P2 | ⬜ chưa làm | Nhúng `logo.svg` mờ ở góc phải |

## A5. Nhật ký tín hiệu

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A5.1 | Nhật ký ở cột phải → phải cuộn ngang mới thấy chart | P1 | ⬜ chưa làm | Trên màn hình rộng nên cho log **cuộn dọc** và chart chiếm 2/3 |
| A5.2 | Không có bộ lọc theo loại sự kiện / hướng | P2 | ⬜ chưa làm | Filter chips: `Tất cả` / `Long` / `Short` / `Vào` / `Thoát` |
| A5.3 | Không có nút **tải CSV** lịch sử tín hiệu | P2 | ⬜ chưa làm | Quan trọng khi bán cho người khác |
| A5.4 | Sự kiện cũ không phân trang → DOM phình to theo thời gian | P1 | 🔄 đang làm | Giới hạn 200 sự kiện + phân trang server-side |

## A6. Backtest

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A6.1 | Chạy backtest mất thời gian nhưng không có tiến trình rõ ràng | P1 | ✅ xong | Đã có progress bar |
| A6.2 | Không có **biểu đồ đường vốn** (equity curve) | P1 | ⬜ chưa làm | Biểu đồ quan trọng nhất khi bán sản phẩm |
| A6.3 | Không lưu lại kết quả backtest → mỗi lần chạy lại từ đầu | P1 | 🔄 đang làm | Lưu vào DB theo user |
| A6.4 | Bảng kết quả không sắp xếp được | P2 | ⬜ chưa làm | Click header để sort |
| A6.5 | Không có **so sánh 2 chiến lược** | P2 | ⬜ chưa làm | "Cả 4 đường" vs "Đường gần nhất" — biểu đồ cột so sánh |

## A7. Nhật ký lệnh của tôi (journal)

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A7.1 | Nút "Ghi lệnh" nằm sát mép card header, dính chữ vào viền | P2 | ✅ xong | Đã chuyển lên góc phải card header (`.card-h-actions`) |
| A7.2 | Form ghi lệnh có **6 field ngang hàng** → trên mobile rối | P1 | ✅ xong | Grid `auto-fit minmax(130px,1fr)` tự co |
| A7.3 | Field "Mở lúc" là **text tự do** → dễ nhập sai định dạng | P1 | ⬜ chưa làm | Đổi sang `<input type="datetime-local">` |
| A7.4 | Field "Điểm" cho phép nhập tay → sai số so với giá | P2 | ⬜ chưa làm | **Tự tính** = `(exit-entry)*side - slippage` |
| A7.5 | Không có **phân tích lệnh tự vào vs lệnh bot** | P1 | ⬜ chưa làm | Chính là giá trị của nhật ký — so sánh winrate |
| A7.6 | Không xuất/nhập CSV | P2 | ⬜ chưa làm | Sao lưu nhật ký |

## A8. Onboarding

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A8.1 | Bước 1 yêu cầu tên → **không có bước đăng nhập** cho bản multi-user | P0 | 🔄 đang làm | Thay bằng Google OAuth |
| A8.2 | Không có bước **kết nối Telegram** | P1 | 🔄 đang làm | Deep-link `t.me/<bot>?start=<token>` |
| A8.3 | Overlay che toàn bộ, không có nút "Bỏ qua" | P2 | ✅ xong | Đã cho phép bỏ qua |

## A9. Trang mở đầu (landing)

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A9.1 | Landing dùng **CSS riêng trong thẻ `<style>`** → trôi khỏi design system | P2 | ✅ xong | Đã tái dùng token có sẵn |
| A9.2 | Không có **phần giá** | P1 | 🔄 đang làm | Sẽ thêm ở Phase 5 (`web/login.html`) |
| A9.3 | Không có phần **câu hỏi thường gặp (FAQ)** | P2 | ⬜ chưa làm | Giảm câu hỏi hỗ trợ |
| A9.4 | Không có **điều khoản sử dụng / tuyên bố miễn trừ trách nhiệm** | P0 | 🔄 đang làm | **Bắt buộc** khi bán: "không phải lời khuyên đầu tư" |
| A9.5 | Marquee tín hiệu trên landing có thể gây hiểu nhầm là "hiệu suất thật" | P0 | 🔄 đang làm | Phải ghi rõ **dữ liệu minh hoạ**, không phải kết quả có thật |

## A10. Kỹ thuất chung

| # | Vấn đề | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A10.1 | Poll `/api/state` **mỗi 3s** → tải ~170KB/lần | P1 | 🔄 đang làm | Chuyển sang WebSocket/SSE trong Phase 5 |
| A10.2 | Không có **trạng thái offline/mất kết nối** rõ ràng | P1 | 🔄 đang làm | Badge "Mất kết nối" + tự reconnect |
| A10.3 | Không có **skeleton loading** khi chuyển khung giờ | P2 | ✅ xong | Đã có `.skeleton` |
| A10.4 | `localStorage` + DB trùng lặp nhiều nơi trong `app.js` | P2 | ⬜ chưa làm | Gom về 1 module `store.js` |
| A10.5 | Không có **error boundary** — lỗi JS làm trang trắng | P1 | ⬜ chưa làm | `window.onerror` → hiện thông báo thay vì trắng trang |
| A10.6 | Không có **service worker / PWA** → mở app phải cần mạng | P2 | ⬜ chưa làm | Hữu ích khi bán cho người dùng chủ động theo dõi |
| A10.7 | Thiếu **analytics/telemetry** (số user, tín hiệu đã gửi, tỉ lệ mở) | P1 | 🔄 đang làm | Bảng `bot_health` + `signal_deliveries` |

## A11. Panel "Tín hiệu sắp tới" (PRE-ALERT) — MỚI

| # | Hạng mục | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| A11.1 | Card hiển thị tín hiệu sắp tới (giá áp sát đường ST) | P0 | ✅ xong | `#preCard` + `.pre-grid` |
| A11.2 | Badge hướng LONG/SHORT màu đậm (tương phản cao) | P0 | ✅ xong | `.pre-side` |
| A11.3 | Progress bar thể hiện % đã "tiến gần" tới đường ST | P1 | ✅ xong | `.pre-bar` |
| A11.4 | Hiện giá, giá đường ST, số đường cùng hướng, ATR | P1 | ✅ xong | `.pre-detail` |
| A11.5 | Tự ẩn khi không có tín hiệu sắp tới | P1 | ✅ xong | `card.hidden` |
| A11.6 | Hiện ngưỡng cảnh báo hiện tại trong card header | P2 | ✅ xong | `#preSub` |
| A11.7 | Cho phép **chỉnh ngưỡng ngay trên dashboard** | P1 | ⬜ chưa làm | Cần `PATCH /api/prefs` |
| A11.8 | Thêm **âm thanh riêng** cho PRE (khác dạng ENTRY) | P2 | ⬜ chưa làm | Hiện dùng chung tiếng |

---

# MỤC B — SẢN PHẨM ĐA NGƯỜI DÙNG

## B1. Đăng nhập & tài khoản

| # | Hạng mục | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| B1.1 | Google OAuth (Authorization Code + PKCE) | P0 | ✅ xong | `src/auth.py` — Authorization Code + PKCE, verify ID token |
| B1.2 | Session cookie httpOnly + `user_sessions` trong DB | P0 | ✅ xong | Chỉ lưu SHA-256 token; cookie HttpOnly/SameSite=Lax/Secure |
| B1.3 | Trang đăng nhập riêng (`web/login.html`) | P1 | ✅ xong | 2 cột responsive + xử lý lỗi |
| B1.4 | Đăng xuất + xoá session | P1 | ✅ xong | `GET /auth/logout` |
| B1.5 | Quên mật khẩu / đổi email | — | ⬜ không cần | Dùng Google OAuth, không cần mật khẩu |
| B1.6 | Rate-limit đăng nhập | P1 | ⬜ chưa làm | Chống spam |

## B2. Cài đặt & tuỳ biến

| # | Hạng mục | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| B2.1 | Trang cài đặt (`web/settings.html`) | P1 | ✅ xong | Telegram + Email + ngưỡng + khung + theme |
| B2.2 | Chọn **kênh thông báo** (Telegram / Email) | P0 | ✅ xong | Bảng `alert_channels`, `min_level` riêng từng kênh |
| B2.3 | Chọn **ngưỡng cảnh báo** (khoảng cách tới đường ST) | P0 | ✅ xong | `pre_alert_distance` (0.5–20 điểm) |
| B2.4 | Chọn **khung giờ** theo dõi (M5/M15/H1) | P1 | ✅ xong | Pref `main_tf` |
| B2.5 | Bật/tắt cảnh báo cho **khung tham chiếu** | P1 | ✅ xong | Pref `alert_other_tfs` |
| B2.6 | Chọn kiểu **TP** (rr / swing / prev_st) | P2 | ✅ xong | Pref `tp_mode` — bot worker đọc từ `BOT_TP_MODE` |
| B2.7 | Đổi **theme** (sáng/tối) | P2 | ✅ xong | Đã lưu trong `preferences.theme` |

## B3. Thông báo

| # | Hạng mục | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| B3.1 | **Cảnh báo tiền vào lệnh** (PRE) — giá còn X điểm tới đường ST | P0 | ✅ xong | `src/pre_alert.py`; độ chính xác hướng **100%**, phủ **54%** tín hiệu (mode B, ngưỡng 2đ) |
| B3.2 | Cảnh báo **có tín hiệu** (ENTRY) | P0 | ✅ xong | `ENTRY_SIGNAL` đã có |
| B3.3 | Cảnh báo **đã vào lệnh** (FILL) | P0 | ✅ xong | `FILLED` đã có |
| B3.4 | Cảnh báo **thoát lệnh** (EXIT) | P1 | ✅ xong | `EXIT_SIGNAL` + `CLOSED` đã có |
| B3.5 | Cảnh báo **dữ liệu trễ** | P1 | ✅ xong | `max_lag_minutes` đã có |
| B3.6 | Telegram: deep-link kết nối + webhook lưu `chat_id` | P0 | ✅ xong | `src/notifiers/telegram.py` — 1 bot chung, token 1 lần 30 phút |
| B3.7 | Email qua SMTP + template HTML responsive | P1 | ✅ xong | `src/notifiers/email.py` — template inline, retry 3 lần |
| B3.8 | Chống gửi trùng (`signal_deliveries`) | P0 | ✅ xong | Unique (signal, user, channel) + `AlertGate` |
| B3.9 | **Lịch sử tín hiệu** đã gửi (`web/history.html`) | P1 | ✅ xong | Lọc theo mức PRE/ENTRY/FILL + khung |
| B3.10 | Cho phép **tắt nhận** kênh cụ thể mà không xoá cấu hình | P2 | ✅ xong | Cờ `enabled` trong `alert_channels` |
| B3.11 | Worker giao thông báo không chặn bot loop | P0 | ✅ xong | `src/notifiers/worker.py` — Redis queue + local fallback |

## B4. Vận hành 24/7

| # | Hạng mục | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| B4.1 | Docker Compose (app / bot / db / redis / nginx) | P0 | ✅ xong | 8 service: db, redis, migrate, app, bot, notify, nginx, certbot |
| B4.2 | `restart: unless-stopped` cho mọi service | P0 | ✅ xong | `migrate` dùng `restart: "no"` |
| B4.3 | Bot worker **tách riêng** khỏi web app | P0 | ✅ xong | `src/bot_worker.py` — container `bot` riêng |
| B4.4 | Heartbeat + watchdog tự phát hiện bot treo | P0 | ✅ xong | Bảng `bot_health` + cron 5 phút |
| B4.5 | Healthcheck endpoint `/healthz` | P0 | ✅ xong | Docker `HEALTHCHECK` gọi `/healthz` |
| B4.6 | Nginx reverse proxy + SSL Let's Encrypt + tự renew | P0 | ✅ xong | `deploy/nginx/` + container `certbot` renew 12h |
| B4.7 | Giới hạn log (`max-size`) để không đầy disk | P1 | ✅ xong | Docker logging driver `max-size: 10m` |
| B4.8 | Sao lưu DB tự động | P0 | ✅ xong | `deploy/backup.sh` + cron 03:00 |
| B4.9 | **Cảnh báo khi bot chết** (nhận qua kênh khác) | P0 | ✅ xong | Cron `/etc/cron.d/vn30-healthcheck` + UptimeRobot |

## B5. Bán hàng

| # | Hạng mục | Mức | Trạng thái | Ghi chú |
|---|---|---|---|---|
| B5.1 | Trang giá + gói thuê bao | P1 | ⬜ chưa làm | Giai đoạn sau (chưa cần thanh toán) |
| B5.2 | License key / kích hoạt | P2 | ⬜ chưa làm | Giai đoạn sau |
| B5.3 | Thanh toán tự động | P2 | ⬜ chưa làm | Giai đoạn sau |
| B5.4 | **Tuyên bố miễn trừ trách nhiệm** (không phải lời khuyên đầu tư) | P0 | ⬜ chưa làm | Bắt buộc khi bán |
| B5.5 | Điều khoản sử dụng + bảo mật | P0 | ⬜ chưa làm | Bắt buộc khi bán |
| B5.6 | Trang **hỗ trợ** (FAQ, liên hệ) | P2 | ⬜ chưa làm | |
| B5.7 | Tài liệu hướng dẫn sử dụng cho khách | P1 | ✅ xong | `docs/OPERATIONS.md` + `README.md` |
| B5.8 | Tuyên bố miễn trừ trách nhiệm trong README | P0 | ✅ xong | Mục cuối `README.md` |

---

## C. Checklist nghiệm thu giao diện

Chạy trước mỗi lần release:

- [ ] Light + dark, 1600px + 390px — chụp ảnh so sánh
- [ ] Không lỗi console
- [ ] Không overflow ngang (`scrollWidth <= clientWidth`)
- [ ] Không phần tử nào tràn chữ (`scrollWidth > clientWidth + 2`)
- [ ] Tương phản badge tín hiệu ≥ 4.5:1 ở **cả** 2 theme
- [ ] Tất cả nút có `aria-label` khi icon-only
- [ ] Focus ring còn nguyên sau khi sửa
- [ ] Đã bump `?v=` của file CSS/JS/SVG bị sửa
- [ ] `DESIGN_SYSTEM_RULES.md` đã cập nhật nếu có component/token mới
- [ ] Bảng trong tài liệu này đã tick trạng thái

---

## D. Ghi chú đợt triển khai đa người dùng (2026-12)

Những thay đổi giao diện đã thực hiện trong đợt nâng cấp lên sản phẩm:

| Hạng mục | Thay đổi |
|---|---|
| **Header dashboard** | Thêm 3 nút icon: giới thiệu (`/landing.html`), lịch sử (`/history.html`), cài đặt (`/settings.html`). Tất cả có `aria-label`. |
| **Realtime** | `web/app.js` dùng `EventSource('/api/stream')` — tín hiệu mới hiện ngay, không phải chờ tới lần poll 3s kế tiếp. Polling vẫn giữ làm dự phòng. |
| **Panel PRE** | `renderPre()` nhận thêm tham số override để nhận dữ liệu từ SSE (dict) mà vẫn dùng được dữ liệu từ `/api/state` (array). |
| **Trang Settings** | Bổ sung kênh Telegram/Email, `min_level` từng kênh, ngưỡng cảnh báo, khung giờ, TP mode, theme. |
| **Trang History** | Bảng tín hiệu đầy đủ (PRE / ENTRY / FILL), lọc theo mức và khung. |
| **Trang Login** | Layout 2 cột responsive, nút Google, xử lý lỗi OAuth. |
| **Email template** | `src/notifiers/email.py` — bảng HTML inline, responsive (max-width 560px), dùng cùng bảng màu semantic với web (`#047857` LONG / `#b91c1c` SHORT / `#b45309` PRE). |

### Kiểm chứng

```bash
# 1. API + trang tĩnh
python tests/smoke_api.py

# 2. Luồng Telegram deep-link (tạo link -> webhook -> lưu chat_id)
python tests/test_telegram_flow.py

# 3. SSE realtime
python tests/test_sse.py

# 4. Toàn bộ file deploy + compose
python tests/check_deploy.py
```

Tất cả chạy với server local ở `http://localhost:8901`:
```bash
python src/vn30_supertrend_bot.py ui --source fireant --port 8901
```
