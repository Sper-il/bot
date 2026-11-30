# VN30F1M Supertrend Bot

Bot tín hiệu Supertrend cho VN30F1M với 4 đường ATR (10/20/50/100), hỗ trợ backtest, quét realtime và giao diện web.

## Cấu trúc thư mục

```
.
├── src/                                  # Mã nguồn Python
│   ├── vn30_supertrend_bot.py            # Bot chính: indicator, backtest, live, web UI
│   ├── fireant_get_bars.py               # Lấy nến 1m qua FireAnt SignalR
│   └── fireant_get_token.py              # Lấy token FireAnt
├── web/                                  # Giao diện web
│   ├── dashboard.html                    # Dashboard độc lập (đọc /api/state)
│   └── lightweight-charts.standalone.production.js
├── data/                                 # Dữ liệu nến
│   └── vn30f1m_1m_quantvn_2018-2023.csv  # Lịch sử mẫu
├── out/                                  # Kết quả sinh ra lúc chạy (bỏ qua bởi git)
├── requirements.txt
└── README.md
```

## Cài đặt

```bash
pip install -r requirements.txt
```

## Chạy

Chạy từ thư mục gốc dự án:

```bash
# Backtest từ file CSV 1 phút
python src/vn30_supertrend_bot.py backtest --csv data/vn30f1m_1m_quantvn_2018-2023.csv

# Backtest từ API QuantVN
python src/vn30_supertrend_bot.py backtest --source quantvn

# Realtime + giao diện web (http://localhost:8765)
python src/vn30_supertrend_bot.py ui --source quantvn

# Realtime + báo Telegram
export TELEGRAM_TOKEN=xxx TELEGRAM_CHAT_ID=yyy
python src/vn30_supertrend_bot.py live --source quantvn
```

## Giao diện web

Bot đã nhúng sẵn HTML trong `src/vn30_supertrend_bot.py`; chạy lệnh `ui` là dùng bản này. `web/dashboard.html` là bản độc lập, đồng bộ nội dung, dùng khi muốn mở riêng (cần bot đang chạy để cung cấp `/api/state`).

## Cấu hình

- Token FireAnt: đặt `FIREANT_TOKEN` trong biến môi trường hoặc file `.env` ở thư mục gốc (không đẩy lên git).
- Token/Chat ID Telegram: `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`.
- Các thông số chiến lược nằm trong dataclass `Config` đầu `src/vn30_supertrend_bot.py`.

## Lưu ý

- Dữ liệu realtime được lấy bằng các lần gọi `GetBars` qua SignalR mỗi 15 giây (gần real-time, không phải streaming push).
- Tín hiệu chỉ xét trên nến đã đóng; biểu đồ không hiển thị nến đang chạy.
- Màu Supertrend: xanh = tăng, đỏ = giảm; đường bị ngắt tại nến đảo chiều giống TradingView/FireAnt.
