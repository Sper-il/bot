#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kênh Email — SMTP + template HTML responsive.

Cấu hình (biến môi trường):
    SMTP_HOST       - vd smtp.gmail.com (mặc định)
    SMTP_PORT       - 587 (mặc định, STARTTLS)
    SMTP_USER       - tài khoản gửi
    SMTP_PASS       - mật khẩu ứng dụng (App Password) hoặc mật khẩu
    SMTP_SECURITY   - "starttls" (mặc định) | "ssl" | "none"
    SMTP_FROM       - địa chỉ người gửi (mặc định = SMTP_USER)
    MAIL_FROM_NAME  - tên hiển thị (mặc định "VN30F1M Supertrend")

Template HTML được viết inline (không phụ thuộc thư viện ngoài) và dùng cùng
bảng màu với design system của web (token semantic trading):
    up    -> xanh (LONG / lãi)
    down  -> đỏ   (SHORT / lỗ)
    warn  -> cam  (PRE)
"""
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate

from .base import Notifier, render_signal_text

LEVEL_META = {
    "pre": {"icon": "⚠️", "title": "Sắp có điểm vào lệnh", "accent": "#b45309", "bg": "#fef3c7", "border": "#f59e0b"},
    "entry": {"icon": "🔔", "title": "Tín hiệu vào lệnh", "accent": "#1d4ed8", "bg": "#dbeafe", "border": "#3b82f6"},
    "fill": {"icon": "✅", "title": "Đã khớp lệnh", "accent": "#047857", "bg": "#d1fae5", "border": "#10b981"},
    "exit": {"icon": "🏁", "title": "Đã thoát lệnh", "accent": "#334155", "bg": "#e2e8f0", "border": "#64748b"},
}

_MAX_RETRIES = 3
_RETRY_BACKOFF = (2.0, 5.0, 10.0)


def smtp_host():
    return (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()


def smtp_port():
    try:
        return int(os.getenv("SMTP_PORT") or 587)
    except (TypeError, ValueError):
        return 587


def smtp_user():
    return (os.getenv("SMTP_USER") or "").strip()


def smtp_pass():
    return (os.getenv("SMTP_PASS") or "").strip()


def smtp_security():
    return (os.getenv("SMTP_SECURITY") or "starttls").strip().lower()


def mail_from():
    return (os.getenv("SMTP_FROM") or smtp_user()).strip()


def mail_from_name():
    return (os.getenv("MAIL_FROM_NAME") or "VN30F1M Supertrend").strip()


def email_enabled():
    """True nếu đã cấu hình đủ SMTP user + pass."""
    return bool(smtp_user() and smtp_pass())


# =====================================================================
# Template
# =====================================================================
def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _fmt(v, digits=2):
    if v is None or v == "":
        return "—"
    try:
        return f"{float(v):,.{digits}f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(v)


def render_email_html(signal, user=None):
    """Trả (html_body, plain_body) cho 1 tín hiệu."""
    level = (signal.get("level") or "entry").lower()
    meta = LEVEL_META.get(level, LEVEL_META["entry"])
    side_raw = signal.get("side")
    try:
        side_raw = int(side_raw)
    except (TypeError, ValueError):
        side_raw = 0
    is_long = side_raw >= 0
    side = "LONG" if is_long else "SHORT"
    side_color = "#047857" if is_long else "#b91c1c"
    side_bg = "#d1fae5" if is_long else "#fee2e2"

    tf = signal.get("tf")
    tf_txt = f"{tf}m" if tf else "—"
    mode = signal.get("mode") or "—"

    rows = []
    if level == "pre":
        rows.append(("Giá hiện tại", _fmt(signal.get("price"))))
        rows.append(("Còn cách đường Supertrend", f"{_fmt(signal.get('distance'))} điểm"))
    else:
        rows.append(("Giá vào lệnh", _fmt(signal.get("price"))))
        if signal.get("sl_st") is not None:
            rows.append(("SL", _fmt(signal.get("sl_st"))))
        if signal.get("tp") is not None:
            rows.append(("TP", _fmt(signal.get("tp"))))
    rows.append(("Khung / Mode", f"{tf_txt} / {mode}"))

    trs = "".join(
        f'<tr>'
        f'<td style="padding:10px 0;border-bottom:1px solid #e2e8f0;color:#64748b;'
        f'font-size:13px;width:52%;">{_esc(k)}</td>'
        f'<td style="padding:10px 0;border-bottom:1px solid #e2e8f0;color:#0f172a;'
        f'font-size:14px;font-weight:700;text-align:right;font-family:'
        f"'SFMono-Regular',Consolas,'Liberation Mono',monospace;\">{_esc(v)}</td>"
        f'</tr>'
        for k, v in rows)

    # ---- Bảng 3 mức TP gợi ý (người dùng tự chọn) ----
    tp_opts = signal.get("tp_options") or []
    tp_block = ""
    if tp_opts:
        items = []
        for i, o in enumerate(tp_opts, 1):
            lbl = o.get("label") or o.get("mode") or ""
            price = _fmt(o.get("price"))
            pts = o.get("points")
            extra = f" ({float(pts):+.1f}đ)" if pts is not None else ""
            items.append(
                f'<tr>'
                f'<td style="padding:8px 0;border-bottom:1px solid #e2e8f0;color:#64748b;'
                f'font-size:13px;width:58%;">{i}. {_esc(lbl)}</td>'
                f'<td style="padding:8px 0;border-bottom:1px solid #e2e8f0;color:#0f172a;'
                f'font-size:14px;font-weight:700;text-align:right;font-family:'
                f"'SFMono-Regular',Consolas,'Liberation Mono',monospace;\">{_esc(price)}"
                f'<span style="color:#64748b;font-weight:600;">{_esc(extra)}</span></td>'
                f'</tr>'
            )
        tp_block = (
            '<div style="margin-top:16px;padding:12px 14px;background:#f8fafc;'
            'border:1px solid #e2e8f0;border-radius:8px;">'
            '<div style="font-size:12px;font-weight:800;letter-spacing:.04em;'
            'text-transform:uppercase;color:#334155;margin-bottom:6px;">'
            '3 mức TP gợi ý — chọn 1</div>'
            # <tr> phải nằm trong <table>, không nằm trực tiếp trong <div>
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
            + "".join(items) +
            '</table>'
            '</div>'
        )

    cta = ""
    if level == "pre":
        cta = ('<div style="margin-top:18px;padding:14px 16px;background:#fffbeb;'
               'border-left:3px solid #f59e0b;border-radius:6px;color:#78350f;'
               'font-size:13px;line-height:1.6;">'
               '<b>Chuẩn bị vào lệnh.</b> Giá đang áp sát đường Supertrend — '
               'tín hiệu vào lệnh thật có thể xuất hiện ở nến kế tiếp.</div>')

    name = (user or {}).get("name") or "bạn"
    now = formatdate(localtime=True)

    html = f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(meta['title'])} — VN30F1M Supertrend</title></head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:'Segoe UI',Roboto,
 'Helvetica Neue',Arial,sans-serif;-webkit-text-size-adjust:100%;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="background:#f1f5f9;padding:24px 12px;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="max-width:560px;background:#ffffff;border-radius:14px;overflow:hidden;
 box-shadow:0 1px 3px rgba(15,23,42,.10);">

  <tr><td style="background:#0f172a;padding:18px 24px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
      <tr>
        <td style="color:#f8fafc;font-size:15px;font-weight:700;letter-spacing:-.01em;">
          VN30F1M · Supertrend
        </td>
        <td align="right" style="color:#94a3b8;font-size:12px;">Cảnh báo tự động 24/7</td>
      </tr>
    </table>
  </td></tr>

  <tr><td style="padding:24px 24px 8px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
      <tr>
        <td style="display:inline-block;padding:5px 11px;border-radius:999px;
          background:{meta['bg']};color:{meta['accent']};font-size:11px;font-weight:800;
          letter-spacing:.04em;text-transform:uppercase;">
          {meta['icon']} {_esc(meta['title'])}
        </td>
        <td style="display:inline-block;padding:5px 11px;border-radius:999px;
          background:{side_bg};color:{side_color};font-size:11px;font-weight:800;
          letter-spacing:.04em;">
          {side}
        </td>
      </tr>
    </table>
  </td></tr>

  <tr><td style="padding:10px 24px 4px;color:#0f172a;font-size:22px;font-weight:800;
    letter-spacing:-.02em;line-height:1.3;">
    Chào {_esc(name)}, đây là cảnh báo của bạn
  </td></tr>

  <tr><td style="padding:6px 24px 18px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
     style="border:1px solid #e2e8f0;border-radius:10px;">
      {trs}
    </table>
  </td></tr>

  <tr><td style="padding:0 24px 18px;">{tp_block}</td></tr>

  <tr><td style="padding:0 24px 18px;">{cta}</td></tr>

  <tr><td style="padding:16px 24px 22px;border-top:1px solid #e2e8f0;color:#94a3b8;
    font-size:11.5px;line-height:1.65;">
    Tín hiệu được tính trên giá đóng nến theo 4 đường Supertrend (ATR 10/20/50/100).
    Nội dung này là thông tin tham khảo, không phải lời khuyên đầu tư.
    Bạn nhận email này vì đã bật kênh thông báo trong tài khoản.
    <br>{now}
  </td></tr>

</table>
</td></tr></table>
</body></html>"""

    plain = render_signal_text(signal, user).replace("<b>", "").replace("</b>", "") \
        .replace("<i>", "").replace("</i>", "")
    return html, plain


# =====================================================================
# Gửi
# =====================================================================
def send_email(to_addr, subject, html_body, plain_body, timeout=25):
    """Gửi 1 email qua SMTP. Ném exception nếu thất bại."""
    if not to_addr:
        raise ValueError("Thiếu địa chỉ nhận")
    if not email_enabled():
        raise RuntimeError("Chưa cấu hình SMTP_USER / SMTP_PASS")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((mail_from_name(), mail_from()))
    msg["To"] = to_addr
    msg["Date"] = formatdate(localtime=True)
    msg.set_content(plain_body or "")
    msg.add_alternative(html_body or "", subtype="html")

    host, port, sec = smtp_host(), smtp_port(), smtp_security()
    ctx = ssl.create_default_context()

    if sec == "ssl":
        srv = smtplib.SMTP_SSL(host, port, timeout=timeout, context=ctx)
    else:
        srv = smtplib.SMTP(host, port, timeout=timeout)
        srv.ehlo()
        if sec == "starttls":
            srv.starttls(context=ctx)
            srv.ehlo()

    try:
        srv.login(smtp_user(), smtp_pass())
        srv.send_message(msg)
    finally:
        try:
            srv.quit()
        except Exception:
            pass
    return True


class EmailNotifier(Notifier):
    """Gửi tín hiệu qua email SMTP."""

    type = "email"

    def enabled(self):
        return email_enabled()

    def send(self, signal, user, channel):
        """Gửi tín hiệu tới địa chỉ của kênh. Trả True nếu thành công."""
        target = (channel or {}).get("target") or ""
        if not target:
            return False
        level = (signal.get("level") or "entry").lower()
        meta = LEVEL_META.get(level, LEVEL_META["entry"])
        side = "LONG" if int(signal.get("side") or 0) >= 0 else "SHORT"
        subject = f"[{meta['icon']} {side}] {meta['title']} — VN30F1M @ {_fmt(signal.get('price'))}"
        html, plain = render_email_html(signal, user)

        last_err = None
        for attempt in range(_MAX_RETRIES):
            try:
                send_email(target, subject, html, plain)
                return True
            except Exception as e:
                last_err = e
                if attempt < _MAX_RETRIES - 1:
                    time.sleep(_RETRY_BACKOFF[min(attempt, len(_RETRY_BACKOFF) - 1)])
        print(f"[email] gửi thất bại tới {target}: {last_err}")
        return False
