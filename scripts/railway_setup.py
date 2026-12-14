# =====================================================================
# Railway Free — deploy bot VN30F1M Supertrend
#   0 đồng/tháng | KHÔNG cần thẻ tín dụng | URL cố định *.up.railway.app
#
# Dùng:
#   railway login                     (1 lần, đăng nhập GitHub)
#   railway init                      (tạo project mới)
#   railway volume add -m /app/data   (lưu SQLite — quan trọng!)
#   python scripts/railway_setup.py   (đặt biến môi trường)
#   railway up                        (deploy)
#
# Tài liệu: docs/RAILWAY_FREE.md
# =====================================================================
"""Trợ lý cấu hình Railway Free cho bot (không cần thẻ tín dụng).

Chạy `python scripts/railway_setup.py` sau khi已经 railway login + railway link.
Script chỉ in ra các lệnh cần chạy + kiểm tra .env địa phương; KHÔNG tự đẩy
secret lên Railway nếu bạn chưa xác nhận (tránh lộ token).
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

REQUIRED = [
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_USERNAME", "TELEGRAM_WEBHOOK_SECRET",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SECRET_KEY",
]
OPTIONAL = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "SMTP_FROM"]


def run(cmd, *, check=False):
    print("$ " + " ".join(cmd))
    r = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    if r.stdout:
        print(r.stdout.rstrip())
    if r.stderr:
        print(r.stderr.rstrip(), file=sys.stderr)
    if check and r.returncode:
        raise SystemExit(r.returncode)
    return r


def check_cli():
    if shutil.which("railway"):
        print("OK  Railway CLI đã cài")
        return True
    print("Railway CLI chưa có. Cài:")
    if os.name == "nt":
        print("  powershell -ExecutionPolicy ByPass -c \"irm https://railway.com/install.ps1 | iex\"")
    else:
        print("  bash -c \"$(curl -fsSL https://railway.com/install.sh)\"")
    return False


def load_local_env():
    """Đọc .env.local / .env nếu có (không in secret)."""
    for name in (".env.local", ".env"):
        p = ROOT / name
        if not p.exists():
            continue
        out = {}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
        return out
    return {}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set-vars", action="store_true",
                    help="Thực thi railway variable set cho các secret tìm được trong .env")
    ap.add_argument("--url", help="URL public của service (từ Railway Dashboard), để set BASE_URL")
    args = ap.parse_args()

    if not check_cli():
        return 1

    env = load_local_env()
    print("\n--- Kiểm tra secret trong file địa phương ---")
    for k in REQUIRED:
        val = env.get(k, "")
        print(f"  {'OK ' if val else 'THIẾU'} {k:26} {val[:8] + '...' if val else ''}")

    base = (args.url or env.get("BASE_URL") or "").strip()
    print("\n--- Cấu hình khuyến nghị ---")
    print("  1. SecretKey/Telegram/OAuth: dùng lệnh bên dưới hoặc cùng file .env")
    print("  2. BASE_URL          : " + (base or "<lấy sau lần deploy đầu>"))
    if base:
        print("     GOOGLE_REDIRECT_URI: " + base.rstrip("/") + "/auth/google/callback")

    print("\n--- Các lệnh Railway (copy/paste) ---")
    print("  railway login")
    print("  railway init")
    print("  railway volume add -m /app/data        # SQLite persistent (0.5GB free)")
    for k in REQUIRED:
        if env.get(k):
            print(f"  railway variable set {k}='{env[k]}'")
        else:
            print(f"  railway variable set {k}='<điền giá trị>'")
    if base:
        print(f"  railway variable set BASE_URL={base}")
        print(f"  railway variable set GOOGLE_REDIRECT_URI={base.rstrip('/')}/auth/google/callback")
    print("  railway variable set DATABASE_URL=     # xóa -> dùng SQLite")
    print("  railway variable set REDIS_URL=        # xóa -> dùng queue bộ nhớ")
    print("  railway variable set BOT_RUN_IN_WEB=1 WORKER_ENABLED=1 WORKER_SEPARATE=0")
    print("  railway up")

    if args.set_vars:
        print("\n--- Đang set biến tự động ---")
        cmd = ["railway", "variable", "set"]
        for k in REQUIRED:
            if env.get(k):
                cmd.append(f"{k}={env[k]}")
        if base:
            cmd += [f"BASE_URL={base}",
                    f"GOOGLE_REDIRECT_URI={base.rstrip('/')}/auth/google/callback"]
        if len(cmd) > 3:
            run(cmd, check=True)
        else:
            print("Không có secret nào để set.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
