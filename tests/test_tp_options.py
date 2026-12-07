#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test tính năng "3 mức TP gợi ý" — người dùng KHÔNG cần chọn trước.

Kiểm tra:
    1. `_tp_options()` trả về đúng 3 phương án (rr / swing / prev_st).
    2. Mỗi phương án có mode, label, price, points hợp lệ.
    3. `fmt_event()` / `fmt_tp_options()` hiển thị cả 3 mức.
    4. `render_signal_text()` (Telegram) chứa cả 3 mức TP.
    5. `render_email_html()` chứa bảng 3 mức TP.
    6. Lưu/đọc `tp_options` qua DB (JSON) — round-trip.
    7. UI không còn tham chiếu `modeInput` / `obTps` / `TP_OPTS`.

Chạy:  python tests/test_tp_options.py
"""
import io
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import db  # noqa: E402
import vn30_supertrend_bot as bot  # noqa: E402
from notifiers.base import render_signal_text  # noqa: E402
from notifiers.email import render_email_html  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    status = "  OK  " if cond else " FAIL "
    print(f"{status} {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_bars(n=100, dr_pattern=None):
    """Tạo DataFrame nến 5m giả lập có cột indicator đầy đủ."""
    idx = pd.date_range("2026-01-01 09:00", periods=n, freq="5min")
    rng = np.random.default_rng(7)
    close = 1300 + np.cumsum(rng.normal(0, 1.5, n))
    bars = pd.DataFrame({
        "open": close - 0.5,
        "high": close + 2.5,
        "low": close - 2.5,
        "close": close,
        "end": idx + pd.Timedelta(minutes=5),
        "volume": np.full(n, 1000, dtype=np.int64),
    }, index=idx)
    if dr_pattern is None:
        dr_pattern = [-1] * 25 + [1] * 30 + [-1] * 45
    for k in bot.CFG.atr_lengths:
        bars[f"dr{k}"] = dr_pattern
        bars[f"st{k}"] = close - 3
    return bars


def test_tp_options_count():
    print("\n--- 1. _tp_options() tra 3 phuong an ---")
    bars = make_bars()
    s = bot.Strategy(5, "A", "rr")
    i = 80
    entry = float(bars["close"].iat[i])
    opts = s._tp_options(bars, i, -1, [10], entry, 3.0)

    check("tra ve 3 phuong an", len(opts) == 3, f"got {len(opts)}")
    modes = [o.get("mode") for o in opts]
    check("co du rr / swing / prev_st",
          set(modes) == {"rr", "swing", "prev_st"}, str(modes))

    for o in opts:
        check(f"  {o.get('mode')} co price", o.get("price") is not None)
        check(f"  {o.get('mode')} co label", bool(o.get("label")))
        check(f"  {o.get('mode')} co points", o.get("points") is not None)
        # SHORT: TP phai nho hon gia vao
        check(f"  {o.get('mode')} TP hop ly (SHORT)",
              float(o["price"]) < entry, f"{o['price']} vs {entry}")


def test_tp_options_long():
    print("\n--- 2. Huong LONG: TP phai cao hon gia vao ---")
    bars = make_bars()
    s = bot.Strategy(5, "A", "rr")
    i = 80
    entry = float(bars["close"].iat[i])
    opts = s._tp_options(bars, i, 1, [10], entry, 3.0)
    check("co du 3 phuong an", len(opts) == 3, f"got {len(opts)}")
    for o in opts:
        check(f"  {o.get('mode')} TP cao hon gia vao (LONG)",
              float(o["price"]) > entry, f"{o['price']} vs {entry}")


def test_tp_options_rr_formula():
    print("\n--- 3. Cong thuc TP theo RR ---")
    bars = make_bars()
    s = bot.Strategy(5, "A", "rr")
    i = 80
    entry = float(bars["close"].iat[i])
    risk = 4.0
    opts = s._tp_options(bars, i, 1, [10], entry, risk)
    rr = next((o for o in opts if o["mode"] == "rr"), None)
    check("co phuong an rr", rr is not None)
    if rr:
        expected = entry + risk * bot.CFG.rr
        check("gia TP rr dung cong thuc",
              abs(float(rr["price"]) - expected) < 0.01,
              f"{rr['price']} vs {expected}")
        check("points rr dung", abs(float(rr["points"]) - risk * bot.CFG.rr) < 0.1)


def test_fmt_event_shows_3():
    print("\n--- 4. fmt_event() hien thi ca 3 muc ---")
    bars = make_bars()
    s = bot.Strategy(5, "A", "rr")
    i = 80
    entry = float(bars["close"].iat[i])
    opts = s._tp_options(bars, i, -1, [10], entry, 3.0)
    ev = dict(type="ENTRY_SIGNAL", side=-1, price=entry, sl_st=entry + 3,
              dist=3.0, time=bars.index[i], tp_options=opts)
    txt = bot.fmt_event(s, ev)
    for o in opts:
        check(f"  co '{o['label']}' trong text", o["label"] in txt)
    check("co tieu de '3 muc TP'", "3 mức TP" in txt)

    # fmt_tp_options rieng
    t = bot.fmt_tp_options(opts)
    check("fmt_tp_options co 3 dong", len([x for x in t.split("\n") if x.strip()]) == 4,
          t.replace("\n", " | "))
    check("fmt_tp_options fallback khi rong",
          "RR" in bot.fmt_tp_options([]))


def test_telegram_email_render():
    print("\n--- 5. Telegram + Email chua ca 3 muc TP ---")
    opts = [
        {"mode": "rr", "label": "Theo RR", "price": 1309.2, "points": 4.5},
        {"mode": "swing", "label": "Đỉnh/đáy gần nhất", "price": 1308.6, "points": 3.9},
        {"mode": "prev_st", "label": "Chu kỳ ST trước", "price": 1310.0, "points": 5.2},
    ]
    sig = dict(level="entry", tf=5, mode="A", side=1, price=1304.7,
               sl_st=1301.7, tp=1309.2, bar_time="2026-12-07T10:00:00",
               tp_options=opts)

    tg = render_signal_text(sig, {"name": "Tester"})
    check("Telegram co '3 muc TP goi y'", "3 mức TP gợi ý" in tg)
    for o in opts:
        check(f"  Telegram co '{o['label']}'", o["label"] in tg)

    html, plain = render_email_html(sig, {"name": "Tester"})
    check("Email co bang 3 muc TP", "3 mức TP gợi ý" in html)
    for o in opts:
        check(f"  Email co '{o['label']}'", o["label"] in html)

    # Signal khong co tp_options -> van render duoc (fallback)
    sig2 = dict(sig)
    sig2.pop("tp_options")
    tg2 = render_signal_text(sig2, {"name": "Tester"})
    check("Telegram fallback khi khong co tp_options", "TP:" in tg2)


def test_db_roundtrip():
    print("\n--- 6. Luu / doc tp_options qua DB ---")
    db.migrate()
    opts = [
        {"mode": "rr", "label": "Theo RR", "price": 1309.2, "points": 4.5},
        {"mode": "swing", "label": "Đinh/day", "price": 1308.6, "points": 3.9},
        {"mode": "prev_st", "label": "Chu ky ST truoc", "price": 1310.0, "points": 5.2},
    ]
    # bar_time duy nhat de tranh trung UNIQUE (dung timestamp hien tai + offset)
    import datetime as _dt
    bt = _dt.datetime.now(_dt.timezone.utc)
    sid = None
    for i in range(5):
        sid = db.record_signal(tf=5, mode="A", side=1, level="entry", price=1304.7,
                                sl_st=1301.7, tp=1309.2, distance=3.0,
                                bar_time=bt + _dt.timedelta(seconds=i),
                                tp_options=opts)
        if sid:
            break
    check("ghi signal thanh cong", sid is not None)
    if sid:
        row = db.get_signal(sid)
        got = row.get("tp_options")
        check("doc lai duoi dang list", isinstance(got, list), str(type(got)))
        check("doc lai du 3 muc", len(got or []) == 3, str(len(got or [])))
        check("noi dung giong nhau",
              [o["mode"] for o in (got or [])] == ["rr", "swing", "prev_st"])
        rows = db.list_signals(level="entry", limit=5)
        hit = next((r for r in rows if r["id"] == sid), None)
        check("list_signals giu tp_options",
              hit is not None and isinstance(hit.get("tp_options"), list))


def test_ui_no_tp_selector():
    print("\n--- 7. UI khong con chon TP ---")
    web = os.path.join(ROOT, "web")

    def read(name):
        p = os.path.join(web, name)
        if not os.path.exists(p):
            return ""
        return io.open(p, encoding="utf-8").read()

    app_js = read("app.js")
    idx_html = read("index.html")
    set_html = read("settings.html")
    hist_html = read("history.html")

    check("app.js khong con TP_OPTS", "TP_OPTS" not in app_js)
    check("app.js khong con obTps", "obTps" not in app_js)
    check("app.js khong con obChoice.tp", "obChoice.tp" not in app_js)
    check("index.html khong con obTps", "obTps" not in idx_html)
    check("settings.html khong con modeInput", "modeInput" not in set_html)
    check("settings.html khong con tp_mode", "tp_mode" not in set_html)
    check("history.html co hien 3 muc TP", "tp_options" in hist_html)
    check("styles.css co .tp-chip", ".tp-chip" in read("styles.css"))


def main():
    print("=" * 70)
    print(">>> Test 3 muc TP goi y (khong can chon truoc)")
    print("=" * 70)
    for fn in (test_tp_options_count, test_tp_options_long,
               test_tp_options_rr_formula, test_fmt_event_shows_3,
               test_telegram_email_render, test_db_roundtrip,
               test_ui_no_tp_selector):
        try:
            fn()
        except Exception as e:
            print(f" FAIL  {fn.__name__} ngoai le: {e!r}")
            import traceback
            traceback.print_exc()
            FAILS.append(fn.__name__)

    print()
    print("=" * 70)
    if FAILS:
        print(f"KET QUA: {len(FAILS)} FAIL")
        for f in FAILS:
            print("  -", f)
        return 1
    print("KET QUA: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
