#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RE bundle JS FireAnt: tìm hub method của SignalR (subscribe/streaming)."""
import pathlib
import re

t = pathlib.Path("data/_re_common.js").read_text(encoding="utf-8")

print("=" * 70)
print("1) Token quen thuộc (Send/Invoke/On...)")
print("=" * 70)
cands = set(re.findall(r"""["'`]((?:Send|Invoke|On)[A-Za-z0-9_]+)["'`]""", t))
for c in sorted(cands):
    print("   ", c)

print()
print("=" * 70)
print("2) Từ khoá liên quan streaming/subscribe/tick/bar")
print("=" * 70)
for kw in ["Subscribe", "subscribe", "Streaming", "streaming", "GetTicks", "getTicks",
           "GetBars", "getBars", "QuoteChanged", "quoteChanged", "TickChanged",
           "HubConnection", "withUrl", "signalr", "SignalR", "hubUrl", "Tick"]:
    n = t.count(kw)
    if n:
        print(f"   {kw:20s} x{n}")

print()
print("=" * 70)
print("3) Context quanh 'GetBars' / 'GetTicks'")
print("=" * 70)
for kw in ["GetBars", "GetTicks", "Subscribe", "Streaming"]:
    for m in re.finditer(re.escape(kw), t):
        s = max(0, m.start() - 260)
        e = min(len(t), m.end() + 260)
        print(f"\n--- {kw} @ {m.start()} ---")
        print(t[s:e].replace("\n", " "))
        break  # chỉ in 1 ví dụ đầu mỗi keyword

print()
print("=" * 70)
print("4) Tất cả chuỗi dạng hub method (PascalCase trong quotes) - lọc theo pattern")
print("=" * 70)
allq = set(re.findall(r"""["'`]([A-Z][A-Za-z0-9]{3,40})["'`]""", t))
interesting = sorted(x for x in allq if re.search(
    r"Bar|Tick|Quote|Stream|Subscribe|Depth|Candle|Snap|Index", x))
for x in interesting:
    print("   ", x)
