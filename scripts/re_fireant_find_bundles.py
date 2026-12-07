#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RE FireAnt: tìm các JS bundle chứa SignalR hub (trang index + các entry chunk)."""
import pathlib
import re

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
H = {"User-Agent": UA, "Origin": "https://fireant.vn", "Referer": "https://fireant.vn/"}


def get(url):
    return requests.get(url, timeout=30, headers=H).text


html = get("https://fireant.vn/")
pathlib.Path("data/_re_index.html").write_text(html, encoding="utf-8")
print("index.html len:", len(html))

# script src trong html
srcs = re.findall(r"""<script[^>]+src=["']([^"']+)["']""", html)
print("\n--- script src trong index.html ---")
for s in srcs:
    print("   ", s)

# tất cả đường dẫn /assets/*.js xuất hiện trong html (kể cả trong modulepreload)
assets = set(re.findall(r"""["'(](/assets/[A-Za-z0-9_.\-]+\.js)["')]""", html))
print(f"\n--- /assets/*.js nhắc trong html: {len(assets)} ---")
for a in sorted(assets):
    print("   ", a)

# preload link
links = re.findall(r"""<link[^>]+href=["'](/assets/[^"']+\.js)["']""", html)
print(f"\n--- link preload: {len(links)} ---")
for a in sorted(set(links)):
    print("   ", a)
