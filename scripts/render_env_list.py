#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sinh danh sach bien moi truong can them vao Render (copy-paste nhanh).

Render khong doc file .env. Script nay in ra bang "key = value" de ban
copy thang vao Render Dashboard > Service > Environment.

    python scripts/render_env_list.py            # in ra 2 bang (web / bot / notify)
    python scripts/render_env_list.py --json     # dang JSON de gui qua API
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Bien nao thuoc service nao
WEB_KEYS = [
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI",
    "BASE_URL", "SECRET_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET",
    "TELEGRAM_BOT_USERNAME",
]
BOT_KEYS = [
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_USERNAME", "SECRET_KEY",
    "BOT_SOURCE", "BOT_TP_MODE", "BOT_MAIN_TF", "BOT_ALERT_ALL",
    "WORKER_ENABLED", "WORKER_SEPARATE",
]
NOTIFY_KEYS = [
    "TELEGRAM_BOT_TOKEN", "SMTP_HOST", "SMTP_PORT", "SMTP_USER",
    "SMTP_PASS", "SMTP_FROM", "SMTP_SECURITY", "MAIL_FROM_NAME",
]

# Gia tri sinh tu dong
GENERATED = {
    "SECRET_KEY": lambda: __import__("secrets").token_urlsafe(48),
}


def load_env():
    path = os.path.join(ROOT, ".env")
    out = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                if "=" not in line:
                    continue
                k, _, v = line.partition("=")
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                out[k.strip()] = v
    return out


def resolve(keys, env):
    """Lay gia tri cho tung key (sinh neu can)."""
    res = {}
    for k in keys:
        v = (env.get(k) or "").strip()
        if not v and k in GENERATED:
            v = GENERATED[k]()
        res[k] = v
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="xuat JSON")
    args = ap.parse_args()

    env = load_env()

    # Render tu sinh SECRET_KEY / WEBHOOK_SECRET -> de trong cho user dien
    plan = {
        "vn30-web": resolve(WEB_KEYS, env),
        "vn30-bot": resolve(BOT_KEYS, env),
        "vn30-notify": resolve(NOTIFY_KEYS, env),
    }

    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0

    print("=" * 74)
    print(">>> BIEN MOI TRUONG CAN THEM TREN RENDER")
    print("=" * 74)
    for svc, kvs in plan.items():
        print()
        print("### %s   (Dashboard > %s > Environment)" % (svc, svc))
        print("-" * 74)
        for k, v in kvs.items():
            if v:
                print("%-24s = %s" % (k, v))
            else:
                print("%-24s = <CHUA CO - dien tay>" % k)
    print()
    print("=" * 74)
    print("Ghi chu:")
    print("  - Render > Environment > Add Environment Variable")
    print("  - Save & Deploy lai service")
    print("  - Database: nen deploy qua Blueprint de co Postgres (render.yaml)")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    sys.exit(main())
