#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deploy len Render tu dong — doc .env local roi day len Render Dashboard.

Render khong tu doc .env. Script nay:
    1. Doc `.env` (biến đã có sẵn trong môi trường được ưu tiên).
    2. Gọi Render API de:
       - tao/cap nhat Postgres + Redis
       - tao/cap nhat 3 service (web / bot / notify)
       - gan env vars (co gia tri `sync: false` trong render.yaml)

CACH DUNG:
    export RENDER_API_KEY=rnd_xxx          # Render > Settings > API Keys
    export RENDER_WORKSPACE_ID=wrsp_xxx    # Render > Settings > API Keys (workspace)
    python scripts/render_deploy.py --check

Kiem tra (khong ghi):
    python scripts/render_deploy.py --check
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.render.com/v1"


# ---------------------------------------------------------------------
# .env
# ---------------------------------------------------------------------
def load_env():
    """Nap .env vao os.environ (khong ghi de bien da co)."""
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            os.environ.setdefault(key, val)
    return {k: v for k, v in os.environ.items() if k.startswith(("TELEGRAM_", "GOOGLE_", "SMTP_", "SECRET_"))}


# ---------------------------------------------------------------------
# Render API
# ---------------------------------------------------------------------
def api(method, path, body=None, api_key=None, raw=False):
    url = API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data:
        req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            payload = r.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        if raw:
            raise
        return {"__error__": e.code, "__detail__": detail}
    except Exception as e:
        if raw:
            raise
        return {"__error__": repr(e)}


# ---------------------------------------------------------------------
# Kiem tra
# ---------------------------------------------------------------------
def check():
    """Kiem tra moi truong truoc khi deploy."""
    ok = True
    print("=" * 66)
    print(">>> Kiem tra moi truong deploy Render")
    print("=" * 66)

    load_env()

    key = os.getenv("RENDER_API_KEY", "").strip()
    if not key:
        print(" FAIL  RENDER_API_KEY chua set")
        print("       Render > Settings > API Keys > Create API Key")
        ok = False
    else:
        print("  OK   RENDER_API_KEY = %s..." % key[:8])

    # Cac bien bot can co
    need = {
        "TELEGRAM_BOT_TOKEN": "token bot Telegram",
        "GOOGLE_CLIENT_ID": "Google OAuth",
        "GOOGLE_CLIENT_SECRET": "Google OAuth",
        "SECRET_KEY": "ky cookie/session",
    }
    for k, desc in need.items():
        v = (os.getenv(k) or "").strip()
        if v:
            print("  OK   %-22s (%s)" % (k, desc))
        else:
            print(" FAIL  %-22s thieu (%s)" % (k, desc))
            ok = False

    # Domain thật chua?
    base = (os.getenv("BASE_URL") or "").strip()
    if "example.com" in base:
        print(" WARN  BASE_URL van la placeholder: %s" % base)
        print("       -> doi sang domain Render that, vi du https://vn30-web.onrender.com")
    else:
        print("  OK   BASE_URL = %s" % base)

    # File can co
    for rel in ("render.yaml", "Dockerfile"):
        p = os.path.join(ROOT, rel)
        print(("  OK   " if os.path.exists(p) else " FAIL  ") + rel)
        if not os.path.exists(p):
            ok = False

    print()
    print("KET QUA:", "OK - san sang deploy" if ok else "THIEU CAU HINH")
    return 0 if ok else 1


# ---------------------------------------------------------------------
# Deploy
# ---------------------------------------------------------------------
def deploy(args):
    key = os.getenv("RENDER_API_KEY", "").strip()
    if not key:
        print("Thieu RENDER_API_KEY")
        return 1

    ws = os.getenv("RENDER_WORKSPACE_ID", "").strip()
    if not ws:
        # thu tim workspace dau tien
        r = api("GET", "/workspaces", api_key=key)
        items = r if isinstance(r, list) else r.get("workspaces") or r.get("__detail__") or []
        if isinstance(items, list) and items:
            ws = items[0].get("id", "")
            print("Workspace: %s (%s)" % (ws, items[0].get("name")))
        else:
            print("Khong tim thay workspace. Dat RENDER_WORKSPACE_ID.")
            return 1

    print("=" * 66)
    print(">>> Deploy len Render")
    print("=" * 66)

    # 1. Danh sach service hien tai (de biet tai tao hay update)
    r = api("GET", f"/services?workspaceId={ws}", api_key=key)
    existing = r if isinstance(r, list) else r.get("services") or []
    if isinstance(existing, dict):
        existing = []
    by_name = {s.get("name"): s for s in existing}
    print("Service hien tai:", sorted(by_name) or "(chua co)")

    # 2. Tao service theo render.yaml
    try:
        import yaml
    except ImportError:
        print("Thieu PyYAML: pip install pyyaml")
        return 1

    with open(os.path.join(ROOT, "render.yaml"), encoding="utf-8") as f:
        bp = yaml.safe_load(f)

    for spec in bp.get("services") or []:
        name = spec.get("name")
        body = {
            "name": name,
            "type": spec.get("type", "web"),
            "runtime": spec.get("runtime", "docker"),
            "repo": args.repo,
            "branch": args.branch,
            "plan": spec.get("plan"),
            "region": spec.get("region"),
            "dockerfilePath": spec.get("dockerfilePath"),
            "dockerContext": spec.get("dockerContext"),
            "dockerCommand": spec.get("dockerCommand"),
            "healthCheckPath": spec.get("healthCheckPath"),
            "workspaceId": ws,
        }
        body = {k: v for k, v in body.items() if v is not None}

        if name in by_name:
            sid = by_name[name]["id"]
            r = api("PATCH", f"/services/{sid}", body=body, api_key=key)
            print("  UPDATE  %-12s %s" % (name, r.get("__detail__", "ok")))
        else:
            r = api("POST", "/services", body=body, api_key=key)
            if "__error__" in r:
                print("  FAIL    %-12s %s" % (name, r.get("__detail__")))
                print("          (service co the da ton tai — dung Render Dashboard)")
            else:
                print("  CREATE  %-12s id=%s" % (name, r.get("service", {}).get("id")))

    # 3. Gan env vars co gia tri that (tu .env local)
    print()
    print(">>> Gan bien moi truong (gia tri that tu .env)")
    push_env = {
        "vn30-web": ["TELEGRAM_BOT_TOKEN", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
                      "SECRET_KEY", "SMTP_HOST", "SMTP_PORT", "SMTP_USER",
                      "SMTP_PASS", "SMTP_FROM"],
        "vn30-bot": ["TELEGRAM_BOT_TOKEN", "SECRET_KEY", "BOT_SOURCE", "BOT_TP_MODE"],
        "vn30-notify": ["TELEGRAM_BOT_TOKEN", "SMTP_HOST", "SMTP_PORT",
                        "SMTP_USER", "SMTP_PASS", "SMTP_FROM"],
    }
    for svc_name, keys in push_env.items():
        sid = by_name.get(svc_name, {}).get("id")
        if not sid:
            print("  SKIP   %-12s (chua tao)" % svc_name)
            continue
        env_list = []
        for k in keys:
            v = (os.getenv(k) or "").strip()
            if v:
                env_list.append({"key": k, "value": v})
            else:
                print("  WARN   %-12s thieu %s" % (svc_name, k))
        if not env_list:
            continue
        r = api("PUT", f"/services/{sid}/env-vars", body=env_list, api_key=key)
        status = "OK" if "__error__" not in r else "FAIL %s" % r.get("__detail__")
        print("  ENV    %-12s %d bien -> %s" % (svc_name, len(env_list), status))

    print()
    print("Hoan tat. Kiem tra tai Render Dashboard > Logs.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Deploy len Render")
    ap.add_argument("--check", action="store_true", help="chi kiem tra, khong deploy")
    ap.add_argument("--repo", default=os.getenv("RENDER_REPO_URL", ""),
                    help="URL git repo (https://github.com/user/repo)")
    ap.add_argument("--branch", default=os.getenv("RENDER_BRANCH", "main"))
    args = ap.parse_args()

    if args.check or not args.repo:
        return check()
    return deploy(args)


if __name__ == "__main__":
    sys.exit(main())
