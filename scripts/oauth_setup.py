#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Huong dan + kiem tra OAuth Google de deploy.

Khong can cai dat gi them. Script nay:
    1. In huong dan tao OAuth Client ID ( tung buoc tren Google Cloud Console).
    2. Kiem tra cac bien trong moi truong / .env da du chua.
    3. Kiem tra redirect URI co khop voi BASE_URL khong.

CACH DUNG:
    python scripts/oauth_setup.py            # huong dan + kiem tra
    python scripts/oauth_setup.py --check    # chi kiem tra
"""
import argparse
import os
import sys
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Domain/URL dang deploy — doi neu ban dung domain that
DEFAULT_URLS = [
    "https://bot-2bwx.onrender.com",
]


def load_env():
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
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
            os.environ.setdefault(k.strip(), v)


def guide():
    base = (os.getenv("BASE_URL") or DEFAULT_URLS[0]).rstrip("/")
    print("=" * 70)
    print(">>> TAO GOOGLE OAUTH CLIENT ID (5 phut)")
    print("=" * 70)
    print()
    print(" 1. Tao project")
    print("    https://console.cloud.google.com")
    print("    Project picker -> New Project -> ten 'VN30 Supertrend' -> Create")
    print()
    print(" 2. Bat API")
    print("    APIs & Services -> Library -> Enable:")
    print("      - People API")
    print("      - Google+ API")
    print()
    print(" 3. Tao OAuth client")
    print("    APIs & Services -> Credentials -> Create Credentials")
    print("    -> OAuth client ID -> Application type: Web application")
    print()
    print(" 4. Dieu URI (dung DOMAIN SE DEPLOY)")
    print("    Authorized redirect URIs   :")
    print("       %s/auth/google/callback" % base)
    print("    Authorized JavaScript origins:")
    print("       %s" % base)
    print("    -> Create")
    print()
    print(" 5. Copy 2 gia tri")
    print("       Client ID     : xxx.apps.googleusercontent.com")
    print("       Client secret : GOCSPX-xxx")
    print()
    print(" 6. Gan vao Render")
    print("    Dashboard -> service vn30-web -> Environment -> add:")
    print("       GOOGLE_CLIENT_ID     = xxx.apps.googleusercontent.com")
    print("       GOOGLE_CLIENT_SECRET = GOCSPX-xxx")
    print("       GOOGLE_REDIRECT_URI  = %s/auth/google/callback" % base)
    print()
    print("=" * 70)
    print()


def check():
    load_env()
    print("=" * 70)
    print(">>> KIEM TRA CAU HINH OAUTH")
    print("=" * 70)

    ok = True
    cid = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    csec = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    redir = (os.getenv("GOOGLE_REDIRECT_URI") or "").strip()
    base = (os.getenv("BASE_URL") or "").rstrip("/")

    if cid:
        print("  OK   GOOGLE_CLIENT_ID     = %s..." % cid[:28])
    else:
        print("  FAIL GOOGLE_CLIENT_ID     chua co")
        ok = False

    if csec:
        print("  OK   GOOGLE_CLIENT_SECRET = %s..." % csec[:6])
    else:
        print("  FAIL GOOGLE_CLIENT_SECRET chua co")
        ok = False

    # Redirect URI
    expect = (base + "/auth/google/callback") if base else ""
    if not redir:
        print("  WARN GOOGLE_REDIRECT_URI  chua set -> se tu lay tu BASE_URL")
        if expect:
            print("       se dung: %s" % expect)
    else:
        if expect and redir.rstrip("/") == expect.rstrip("/"):
            print("  OK   GOOGLE_REDIRECT_URI  khop voi BASE_URL")
        else:
            print("  WARN GOOGLE_REDIRECT_URI  = %s" % redir)
            if expect:
                print("       BASE_URL hien tai   = %s" % expect)
                print("       -> 2 gia tri phai KHOP, neu khong Google se bao")
                print("          redirect_uri_mismatch")
        ok = False

    # Redirect URI phai https (Google chi nhan https, tru localhost)
    if redir:
        scheme = urlparse(redir).scheme
        if scheme == "https":
            print("  OK   scheme https (Google chap nhan)")
        elif redir.startswith("http://localhost"):
            print("  OK   http://localhost (Google chap nhan o dev)")
        else:
            print("  FAIL scheme '%s' — Google chi chap nhan https hoac localhost" % scheme)
            ok = False

    # BASE_URL
    if base and "example.com" in base:
        print("  WARN BASE_URL van la placeholder: %s" % base)
        ok = False
    elif base:
        print("  OK   BASE_URL = %s" % base)

    print()
    if ok:
        print("  ==> SAN SANG. Deploy/Restart service de nap env moi.")
    else:
        print("  ==> CHUA DU. Lam theo huong dan o phia tren.")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="chi kiem tra, khong in huong dan")
    args = ap.parse_args()
    if args.check:
        return check()
    guide()
    return check()


if __name__ == "__main__":
    sys.exit(main())
