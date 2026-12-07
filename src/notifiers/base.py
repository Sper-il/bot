#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interface chung cho các kênh thông báo + format nội dung tín hiệu.

Mức cảnh báo (level) — thứ tự tăng dần:
    pre   : sắp có điểm vào lệnh (tiền cảnh báo)
    entry : tín hiệu vào lệnh
    fill  : đã khớp lệnh (vào lệnh thật)
    exit  : đã thoát lệnh

Mỗi user có thể đặt `min_level` cho từng kênh: chỉ nhận cảnh báo từ mức đó trở lên.
"""
from datetime import datetime, timezone

# Thứ tự mức — index càng lớn càng "quan trọng hơn"
LEVEL_ORDER = {"pre": 0, "entry": 1, "fill": 2, "exit": 3}

LEVEL_TITLE = {
    "pre": "Sắp có điểm vào lệnh",
    "entry": "Tín hiệu vào lệnh",
    "fill": "Đã khớp lệnh",
    "exit": "Đã thoát lệnh",
}

LEVEL_ICON = {
    "pre": "⚠️",
    "entry": "🔔",
    "fill": "✅",
    "exit": "🏁",
}


def level_at_least(signal_level, min_level):
    """True nếu `signal_level` >= `min_level` theo thứ tự LEVEL_ORDER."""
    a = LEVEL_ORDER.get((signal_level or "").lower(), 99)
    b = LEVEL_ORDER.get((min_level or "entry").lower(), 1)
    return a >= b


def _fmt(v, digits=2):
    if v is None or v == "":
        return "—"
    try:
        return f"{float(v):,.{digits}f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(v)


def _side_text(side):
    try:
        s = int(side)
    except (TypeError, ValueError):
        return str(side or "").upper()
    return "LONG" if s >= 0 else "SHORT"


def _ts(value):
    if not value:
        return ""
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return str(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%d/%m %H:%M")


def render_signal_text(signal, user=None):
    """Tạo nội dung text thuần (dùng cho Telegram, SMS, log).

    Args:
        signal: dict có các khoá tf, mode, side, level, price, sl_st, tp,
                distance, bar_time.
        user: dict user (tuỳ chọn) — dùng cho lời chào cá nhân hoá.
    """
    level = (signal.get("level") or "entry").lower()
    icon = LEVEL_ICON.get(level, "🔔")
    title = LEVEL_TITLE.get(level, "Tín hiệu")
    side = _side_text(signal.get("side"))

    tf = signal.get("tf")
    tf_txt = f"{tf}m" if tf else ""
    mode = signal.get("mode") or ""

    lines = [f"{icon} <b>{title} — {side}</b>"]
    if tf_txt:
        lines.append(f"Khung: {tf_txt}{' · Mode ' + mode if mode else ''}")

    price = _fmt(signal.get("price"))
    if level == "pre":
        dist = _fmt(signal.get("distance"))
        lines.append(f"Giá hiện tại: <b>{price}</b>")
        lines.append(f"Còn cách đường Supertrend: <b>{dist} điểm</b>")
        lines.append("👉 <i>Chuẩn bị vào lệnh — tín hiệu thật sắp tới.</i>")
    else:
        lines.append(f"Giá: <b>{price}</b>")
        if signal.get("sl_st") is not None:
            lines.append(f"SL: {_fmt(signal.get('sl_st'))}")
        # 3 mức TP gợi ý — người dùng tự chọn, không cần cài đặt trước.
        tp_opts = signal.get("tp_options") or []
        if tp_opts:
            lines.append("")
            lines.append("📊 <b>3 mức TP gợi ý</b> (chọn 1):")
            for i, o in enumerate(tp_opts, 1):
                lbl = o.get("label") or o.get("mode") or ""
                p = o.get("price")
                pts = o.get("points")
                line = f"{i}. {lbl}: <b>{_fmt(p)}</b>"
                if pts is not None:
                    line += f" ({float(pts):+.1f}đ)"
                lines.append(line)
        elif signal.get("tp") is not None:
            lines.append(f"TP: {_fmt(signal.get('tp'))}")

    bt = _ts(signal.get("bar_time") or signal.get("created_at"))
    if bt:
        lines.append(f"Nến: {bt} (GMT+7)")

    if user and user.get("name"):
        lines.append(f"— {user['name']}")

    return "\n".join(lines)


def render_signal_plain(signal, user=None):
    """Bản text không HTML (dùng cho email text/plain fallback)."""
    return render_signal_text(signal, user).replace("<b>", "").replace("</b>", "") \
        .replace("<i>", "").replace("</i>", "")


class Notifier:
    """Interface chuẩn của một kênh thông báo."""

    #: Tên kênh, khớp với cột `alert_channels.type`
    type = "base"

    def enabled(self):
        """True nếu kênh đã được cấu hình đủ thông tin."""
        raise NotImplementedError

    def send(self, signal, user, channel):
        """Gửi 1 tín hiệu. Trả True nếu thành công.

        Args:
            signal: dict thông tin tín hiệu.
            user: dict user nhận thông báo.
            channel: dict hàng trong `alert_channels` (target, min_level...).
        """
        raise NotImplementedError

    # ---- Tiện ích dùng chung ----
    @staticmethod
    def should_send(signal, channel):
        """Kiểm tra mức cảnh báo có đạt ngưỡng của kênh không."""
        return level_at_least(signal.get("level"), channel.get("min_level"))
