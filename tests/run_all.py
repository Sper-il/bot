#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Chạy toàn bộ test suite.

Suite tự khởi động server UI nếu chưa có ở port 8901, nên có thể chạy
một mình không cần mở server trước.

    python tests/run_all.py
"""
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")
PORT = 8901
BASE = f"http://127.0.0.1:{PORT}"

SUITES = [
    ("Kiem tra file deploy + compose", "check_deploy.py"),
    ("Smoke test API + trang tinh", "smoke_api.py"),
    ("Luong Telegram deep-link", "test_telegram_flow.py"),
    ("3 muc TP goi y", "test_tp_options.py"),
    ("SSE realtime", "test_sse.py"),
]


def server_alive():
    try:
        with urllib.request.urlopen(BASE + "/api/health", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def start_server():
    """Khởi động server UI ở chế độ nền, trả về Popen hoặc None."""
    log = open(os.path.join(TESTS, "_suite_server.log"), "w", encoding="utf-8")
    err = open(os.path.join(TESTS, "_suite_server.err"), "w", encoding="utf-8")
    return subprocess.Popen(
        [sys.executable, "-m", "src.vn30_supertrend_bot", "ui", "--port", str(PORT)],
        cwd=ROOT, stdout=log, stderr=err,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def wait_server(timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if server_alive():
            return True
        time.sleep(1.5)
    return False


def main():
    proc = None
    if not server_alive():
        print("=" * 70)
        print(">>> Bat dau server UI tren port", PORT)
        print("=" * 70)
        proc = start_server()
        if not wait_server():
            print("KHONG khoi dong duoc server - dung test.")
            if proc:
                proc.terminate()
            return 1
        print("Server san sang.\n")
    else:
        print(f"Server dang chay tren {BASE} - dung chung.\n")

    results = []
    try:
        for title, script in SUITES:
            print("=" * 70)
            print(">>>", title, f"({script})")
            print("=" * 70)
            try:
                p = subprocess.run([sys.executable, os.path.join(TESTS, script)],
                                   capture_output=True, text=True, timeout=180,
                                   cwd=ROOT, encoding="utf-8", errors="replace")
                out = (p.stdout or "") + (p.stderr or "")
                print(out[-2500:])
                results.append((title, p.returncode == 0))
            except subprocess.TimeoutExpired:
                print("TIMEOUT")
                results.append((title, False))
            except Exception as e:
                print("LOI:", repr(e))
                results.append((title, False))
            print()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()

    print("=" * 70)
    print("TONG KET")
    print("=" * 70)
    for title, ok in results:
        print(("  PASS  " if ok else "  FAIL  ") + title)
    failed = [t for t, ok in results if not ok]
    print()
    print("Ket qua:", "TAT CA PASS" if not failed else f"{len(failed)} FAIL")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
