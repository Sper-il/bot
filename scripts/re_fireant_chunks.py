#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RE FireAnt: tải tất cả chunk _next/static và tìm hub method SignalR."""
import concurrent.futures as cf
import pathlib
import re

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
H = {"User-Agent": UA, "Origin": "https://fireant.vn", "Referer": "https://fireant.vn/"}
BASE = "https://fireant.vn"

OUT = pathlib.Path("data/_re_chunks")
OUT.mkdir(parents=True, exist_ok=True)

html = pathlib.Path("data/_re_index.html").read_text(encoding="utf-8")
srcs = sorted(set(re.findall(r"""<script[^>]+src=["'](/_next/[^"']+\.js)["']""", html)))

# thêm các chunk được nhắc trong buildManifest
for extra in ("/_next/static/z7sHLc5VJRtqN01f1Btyl/_buildManifest.js",):
    try:
        t = requests.get(BASE + extra, timeout=30, headers=H).text
        srcs += re.findall(r"""["'](/_next/static/[^"']+\.js)["']""", t)
    except Exception as e:
        print("buildManifest lỗi:", e)

srcs = sorted(set(srcs))
print(f"Tải {len(srcs)} chunk...")


def dl(p):
    try:
        r = requests.get(BASE + p, timeout=40, headers=H)
        if r.status_code == 200:
            (OUT / pathlib.Path(p).name).write_text(r.text, encoding="utf-8")
            return p, len(r.text)
    except Exception as e:
        return p, f"ERR {e!r}"
    return p, f"HTTP {r.status_code}"


with cf.ThreadPoolExecutor(max_workers=6) as ex:
    for p, n in ex.map(dl, srcs):
        print(f"   {n!s:>10}  {p}")

print("\n" + "=" * 70)
print("QUÉT HUB METHOD TRONG TẤT CẢ CHUNK")
print("=" * 70)

KW = ["GetBars", "GetTicks", "Subscribe", "Streaming", "hubUrl", "withUrl",
      "HubConnection", "invoke(", ".send(", "on(", "TickChanged", "QuoteChanged",
      "GetQuote", "GetDepth", "Candle"]

for f in sorted(OUT.glob("*.js")):
    t = f.read_text(encoding="utf-8", errors="ignore")
    hits = {k: t.count(k) for k in KW if t.count(k)}
    if hits:
        print(f"\n### {f.name}  (len={len(t)})")
        for k, v in sorted(hits.items(), key=lambda x: -x[1]):
            print(f"      {k:16s} x{v}")
