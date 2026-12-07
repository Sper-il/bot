#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Hàng đợi giao thông báo — tách khỏi bot loop.

Nguyên tắc: bot loop **không bao giờ** bị chặn bởi mạng chậm.
    Bot phát hiện tín hiệu -> đẩy 1 task vào queue -> worker gửi sau.

Hai chế độ queue (tự động chọn):
    1. **Redis** (khuyến nghị cho production) — `REDIS_URL`, task lưu trong
       list `vn30:notify:queue`. Nhiều worker chạy song song được.
    2. **SQLite/local** (mặc định khi không có Redis) — task lưu trong bảng
       `notify_queue` của SQLite. Đủ dùng cho 1 VPS nhỏ, 1 worker.

Task format (JSON):
    {
      "signal_id": 12,
      "level": "pre",
      "tf": 5, "mode": "B", "side": -1,
      "price": 1767.0, "sl_st": null, "tp": null,
      "distance": 0.8, "bar_time": "..."
    }

Worker:
    * Lấy task -> tìm user + kênh phù hợp -> gửi -> ghi `signal_deliveries`.
    * Dedupe: nếu đã gửi (signal_id, user_id, channel_id) thì bỏ qua.
    * Retry với backoff, giới hạn số lần.
    * Heartbeat vào bảng `bot_health` để monitor biết worker còn sống.
"""
import json
import os
import sqlite3
import sys as _sys
import threading
import time
import traceback

# Nạp .env (biến đã có sẵn trong môi trường được ưu tiên)
try:
    import env_loader
    env_loader.load_env()
except Exception:  # pragma: no cover
    pass

# Cho phép chạy được cả 2 kiểu:
#   python src/notifiers/worker.py   (sys.path chứa src/)
#   python -m src.notifiers.worker   (sys.path chứa project root)
try:
    import db as _db
    import user_store as us
except ImportError:                                    # pragma: no cover
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import db as _db
    import user_store as us

try:
    from .base import level_at_least
    from .email import EmailNotifier
    from .telegram import TelegramNotifier
except ImportError:                                    # pragma: no cover
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from base import level_at_least
    from email import EmailNotifier
    from telegram import TelegramNotifier

QUEUE_NAME = "vn30:notify:queue"
MAX_ATTEMPTS = 3
POLL_INTERVAL = 2.0            # giây chờ khi queue rỗng
RETRY_BACKOFF = (5, 15, 45)    # giây trước lần thử lại


# =====================================================================
# Backend hàng đợi
# =====================================================================
class QueueBackend:
    """Interface: push / pop / size."""

    name = "base"

    def push(self, task):
        raise NotImplementedError

    def pop(self):
        """Lấy 1 task (dict) hoặc None nếu rỗng."""
        raise NotImplementedError

    def size(self):
        raise NotImplementedError

    def requeue(self, task, delay=0):
        """Đưa task lại vào queue (dùng khi gửi lỗi tạm)."""
        raise NotImplementedError


class RedisQueue(QueueBackend):
    """Hàng đợi trên Redis (dùng cho production, nhiều worker)."""

    name = "redis"

    def __init__(self, url=None):
        self.url = url or os.getenv("REDIS_URL") or "redis://localhost:6379/0"
        self._key = QUEUE_NAME
        self._delay_key = QUEUE_NAME + ":delayed"
        self._lock = threading.Lock()

    def _client(self):
        import redis
        return redis.Redis.from_url(self.url, decode_responses=True)

    def push(self, task):
        with self._lock:
            r = self._client()
            r.rpush(self._key, json.dumps(task, ensure_ascii=False, default=str))

    def pop(self):
        with self._lock:
            r = self._client()
            # Ưu tiên task đã tới hạn trong danh sách delayed
            try:
                due = r.zrangebyscore(self._delay_key, "-inf", time.time(), start=0, num=1)
                if due:
                    r.zrem(self._delay_key, due[0])
                    return json.loads(due[0])
            except Exception:
                pass
            item = r.lpop(self._key)
            return json.loads(item) if item else None

    def requeue(self, task, delay=0):
        with self._lock:
            r = self._client()
            payload = json.dumps(task, ensure_ascii=False, default=str)
            if delay > 0:
                r.zadd(self._delay_key, {payload: time.time() + delay})
            else:
                r.rpush(self._key, payload)

    def size(self):
        try:
            r = self._client()
            return int(r.llen(self._key)) + int(r.zcard(self._delay_key))
        except Exception:
            return 0


class LocalQueue(QueueBackend):
    """Hàng đợi trong bộ nhớ + file JSON (fallback khi không có Redis).

    Dùng cho local dev hoặc VPS 1 tiến trình. Nếu tiến trình restart, task
    chưa gửi sẽ mất — nhưng bot luôn ghi tín hiệu vào bảng `signals`, nên
    có thể dựng lại queue từ DB.
    """

    name = "local"

    def __init__(self, path=None):
        self.path = path or os.getenv("NOTIFY_QUEUE_FILE") or "data/notify_queue.json"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._lock = threading.Lock()

    def _read(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write(self, items):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, default=str)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def push(self, task):
        with self._lock:
            items = self._read()
            items.append(task)
            self._write(items)

    def pop(self):
        with self._lock:
            items = self._read()
            if not items:
                return None
            task = items.pop(0)
            self._write(items)
            return task

    def requeue(self, task, delay=0):
        with self._lock:
            items = self._read()
            items.append(task)
            self._write(items)

    def size(self):
        return len(self._read())


def make_queue():
    """Tạo queue backend phù hợp: Redis nếu có, không thì local."""
    if (os.getenv("REDIS_URL") or "").strip():
        try:
            q = RedisQueue()
            q._client().ping()
            return q
        except Exception as e:
            print(f"[queue] Redis không dùng được ({e}) -> chuyển sang local queue")
    return LocalQueue()


# =====================================================================
# Worker
# =====================================================================
class NotifyWorker:
    """Gửi thông báo cho mọi user, không chặn bot loop."""

    def __init__(self, queue=None, notifiers=None):
        self.queue = queue or make_queue()
        self.notifiers = notifiers or {
            "telegram": TelegramNotifier(),
            "email": EmailNotifier(),
        }
        self._stop = threading.Event()
        self._thread = None

    # ---- API ----
    @staticmethod
    def enqueue_signal(signal):
        """Đẩy 1 tín hiệu vào hàng đợi (dùng từ bot loop, không blocking).

        Dùng queue dùng chung (module-level) để mọi nơi đẩy vào cùng 1 hàng đợi.
        """
        try:
            _shared_worker().enqueue(signal)
            return True
        except Exception as e:
            print(f"[queue] không đẩy được task: {e}")
            return False

    def enqueue(self, signal, level=None):
        """Đẩy 1 tín hiệu vào queue (gọi từ bot loop). Trả True nếu thành công."""
        task = dict(signal)
        task["level"] = level or signal.get("level") or "entry"
        task["_queued_at"] = time.time()
        try:
            self.queue.push(task)
            return True
        except Exception as e:
            print(f"[queue] không đẩy được task: {e}")
            return False

    def stop(self):
        self._stop.set()

    def start(self, daemon=True):
        if self._thread and self._thread.is_alive():
            return self._thread
        self._thread = threading.Thread(target=self._run, name="notify-worker", daemon=daemon)
        self._thread.start()
        return self._thread

    # ---- Vòng lặp ----
    def _run(self):
        print(f"[queue] worker khởi động (backend={self.queue.name})")
        last_beat = 0.0
        while not self._stop.is_set():
            try:
                task = self.queue.pop()
            except Exception as e:
                print(f"[queue] lỗi đọc queue: {e}")
                time.sleep(POLL_INTERVAL)
                continue

            if task is None:
                now = time.time()
                if now - last_beat > 60:
                    last_beat = now
                    self._heartbeat()
                time.sleep(POLL_INTERVAL)
                continue

            try:
                self._handle(task)
            except Exception:
                print("[queue] lỗi xử lý task:\n" + traceback.format_exc())

        print("[queue] worker dừng")

    def _heartbeat(self):
        try:
            _db.record_health(fireant_status=f"notify_worker:{self.queue.name}",
                              lag_minutes=0.0)
        except Exception:
            pass

    # ---- Gửi 1 task ----
    def _handle(self, task):
        signal_id = task.get("signal_id")
        level = (task.get("level") or "entry").lower()
        attempts = int(task.get("_attempts") or 0) + 1

        # Lấy danh sách user đang đăng nhập (tất cả user trong hệ thống)
        users = us.list_users(limit=5000)
        sent_any = False
        transient_error = False

        for u in users:
            uid = u["id"]
            channels = us.list_channels(uid, only_enabled=True)
            if not channels:
                continue

            prefs = us.get_prefs(uid)
            # Tuỳ chọn: bỏ qua khung tham chiếu phụ nếu user không bật
            if not _allow_tf(prefs, task.get("tf")):
                continue

            for ch in channels:
                if not level_at_least(level, ch.get("min_level")):
                    continue
                notifier = self.notifiers.get(ch.get("type"))
                if notifier is None or not notifier.enabled():
                    continue

                # Chống gửi trùng: record_delivery trả False nếu (signal, user, channel) đã tồn tại
                if signal_id is not None:
                    try:
                        if not _db.record_delivery(signal_id, uid, ch["id"]):
                            continue        # đã gửi rồi -> bỏ qua
                    except Exception:
                        pass

                ok = False
                try:
                    ok = notifier.send(task, u, ch)
                except Exception as e:
                    print(f"[queue] notifier lỗi: {e}")
                    transient_error = True

                if ok:
                    sent_any = True
                    if signal_id is not None:
                        try:
                            _db.mark_delivery_by_key(signal_id, uid, ch["id"], "sent")
                        except Exception:
                            pass
                else:
                    transient_error = True

        # Retry nếu có lỗi tạm và chưa hết số lần
        if transient_error and attempts < MAX_ATTEMPTS:
            task["_attempts"] = attempts
            delay = RETRY_BACKOFF[min(attempts - 1, len(RETRY_BACKOFF) - 1)]
            self.queue.requeue(task, delay=delay)
            return

        task["_attempts"] = attempts


def _allow_tf(prefs, tf):
    """Kiểm tra user có muốn nhận cảnh báo cho khung này không."""
    if tf is None:
        return True
    main_tf = prefs.get("main_tf")
    if main_tf is None:
        main_tf = 5
    try:
        if int(tf) == int(main_tf):
            return True
    except (TypeError, ValueError):
        if str(tf) == str(main_tf):
            return True
    # Khung phụ: chỉ gửi nếu user bật `alert_other_tfs`
    return str(prefs.get("alert_other_tfs", "0")).lower() in ("1", "true", "yes")


# =====================================================================
# Worker dùng chung (module-level)
# =====================================================================
_shared = None
_shared_lock = threading.Lock()


def _shared_worker():
    """Trả về worker dùng chung — tạo lazily, dùng cho cả bot lẫn tiến trình riêng."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = NotifyWorker()
        return _shared


# =====================================================================
# CLI
# =====================================================================
def main():
    """Chạy worker độc lập: `python -m src.notifiers.worker`."""
    us.migrate()
    w = _shared_worker()
    w.start(daemon=False)
    try:
        while True:
            time.sleep(5)
    except KeyboardInterrupt:
        print("\nDừng worker...")
        w.stop()


if __name__ == "__main__":
    main()
