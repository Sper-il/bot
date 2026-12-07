#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tiến trình bot chạy 24/7 — TÁCH BIỆT khỏi web app.

Vì sao tách riêng?
    * Web app restart (deploy, cập nhật code) không làm gián đoạn tín hiệu.
    * Bot 1 tiến trình duy nhất gọi FireAnt -> mọi user dùng chung 1 nguồn.
    * Scale theo chiều ngang: 1 bot + N worker thông báo.

Cấu hình (biến môi trường):
    BOT_SOURCE       - fireant (mặc định) | quantvn | custom
    BOT_TP_MODE      - rr | swing | prev_st   (mặc định rr)
    BOT_MAIN_TF      - khung chính (mặc định 5)
    BOT_ALERT_ALL    - 1 để gửi cả các khung tham chiếu
    WORKER_ENABLED   - 1 để bật worker giao thông báo trong cùng tiến trình
    WORKER_SEPARATE  - 1 nếu chạy worker ở container riêng (không bật ở đây)

Watchdog:
    * Heartbeat vào bảng `bot_health` mỗi 60s.
    * Tự restart vòng quét nếu provider lỗi liên tiếp.
    * `restart: unless-stopped` trong docker-compose là lớp bảo vệ cuối.
"""
import os
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Cho phep chay duoc ca 2 kieu:
#   python src/bot_worker.py      (sys.path chua src/)
#   python -m src.bot_worker      (sys.path chua project root)
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.append(_ROOT)

# Nap .env (bien da co san trong moi truong duoc uu tien)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass

import user_store as us                      # noqa: E402
import vn30_supertrend_bot as bot            # noqa: E402


def vn_now():
    """Giờ Việt Nam (UTC+7)."""
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None)


def _log(msg):
    print(f"[{vn_now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


class Heartbeat(threading.Thread):
    """Ghi trạng thái bot vào DB để monitor theo dõi."""

    def __init__(self, interval=60):
        super().__init__(name="heartbeat", daemon=True)
        self.interval = interval
        self._stop = threading.Event()

    def run(self):
        while not self._stop.is_set():
            try:
                state = bot.STATE.get("meta") or {}
                us.record_health(
                    last_bar_time=None,
                    lag_minutes=state.get("lag_min"),
                    fireant_status=state.get("status") or "unknown",
                )
            except Exception:
                pass
            self._stop.wait(self.interval)

    def stop(self):
        self._stop.set()


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    # --- Cấu hình ---
    source = os.getenv("BOT_SOURCE", "fireant").strip().lower()
    tp_mode = os.getenv("BOT_TP_MODE", "rr").strip()
    main_tf = int(os.getenv("BOT_MAIN_TF", "5") or 5)
    alert_all = (os.getenv("BOT_ALERT_ALL", "0").strip().lower() in ("1", "true", "yes"))
    worker_enabled = (os.getenv("WORKER_ENABLED", "1").strip().lower() in ("1", "true", "yes"))
    worker_separate = (os.getenv("WORKER_SEPARATE", "0").strip().lower() in ("1", "true", "yes"))

    bot.CFG.main_tf = main_tf
    if main_tf not in bot.CFG.timeframes:
        bot.CFG.timeframes = (main_tf,) + tuple(bot.CFG.timeframes)
    bot.CFG.alert_other_tfs = alert_all

    _log(f"Khởi động bot: source={source} tp={tp_mode} main_tf={main_tf}m alert_all={alert_all}")

    # --- DB ---
    try:
        us.migrate()
        _log(f"DB sẵn sàng (backend={us.backend()})")
    except Exception as e:
        _log(f"⚠ Không migrate được DB: {e}")

    # --- Worker thông báo (trong cùng tiến trình) ---
    if worker_enabled and not worker_separate:
        try:
            from notifiers.worker import _shared_worker
            w = _shared_worker()
            w.start(daemon=True)
            _log(f"Worker thông báo đã bật (queue={w.queue.name})")
        except Exception as e:
            _log(f"⚠ Không bật được worker thông báo: {e}")

    # --- Heartbeat ---
    hb = Heartbeat()
    hb.start()

    # --- Provider ---
    prov = None
    while prov is None:
        try:
            prov = bot.get_provider(_Args(source))
            _log(f"Provider: {type(prov).__name__}")
        except Exception as e:
            _log(f"⚠ Không tạo được provider ({e}) — thử lại sau 30s")
            time.sleep(30)

    # --- Chạy vòng quét ---
    try:
        bot.run_live(prov, tp_mode)
    except KeyboardInterrupt:
        _log("Dừng theo yêu cầu")
    except Exception:
        _log("✗ Bot loop lỗi:\n" + traceback.format_exc())
        sys.exit(1)
    finally:
        hb.stop()


class _Args:
    """Giả lập namespace args cho get_provider()."""

    def __init__(self, source):
        self.source = source
        self.csv = None


if __name__ == "__main__":
    main()
