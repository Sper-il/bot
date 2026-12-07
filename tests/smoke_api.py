#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke test các HTTP API của web đa người dùng."""
import json
import urllib.request
import urllib.error

BASE = "http://localhost:8901"


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=8) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)


def post(path, payload=None):
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)


def show(label, res, limit=260):
    code, body = res
    body = (body or "").replace("\n", " ")
    if len(body) > limit:
        body = body[:limit] + "…"
    print(f"[{code}] {label}\n      {body}\n")


if __name__ == "__main__":
    show("GET /api/me", get("/api/me"))
    show("GET /api/health", get("/api/health"))
    show("GET /api/signals?limit=5", get("/api/signals?limit=5"))
    show("GET /api/journal", get("/api/journal"))
    show("POST /api/prefs", post("/api/prefs", {"prefs": {"pre_alert_distance": 2.5}}))
    show("POST /api/channels (email)", post("/api/channels",
                                            {"type": "email", "target": "test@example.com"}))
    show("POST /api/telegram/link", post("/api/telegram/link"))
    show("POST /api/channels (bad type)", post("/api/channels",
                                               {"type": "sms", "target": "x"}))
    show("POST /api/journal", post("/api/journal",
                                   {"opened_at": "2026-12-06 10:00", "side": "long",
                                    "entry": 1300.5, "note": "test"}))
    for page in ("/login.html", "/settings.html", "/history.html", "/landing.html", "/"):
        code, body = get(page)
        print(f"[{code}] GET {page}  ({len(body or '')} bytes)")
