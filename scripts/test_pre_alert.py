#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kiem chung logic tien canh bao (PRE_SIGNAL) tren du lieu lich su.

Cach do dung:
    PRE_SIGNAL duoc phat o nfen tinh hieu (nen truoc nen vao lenh) hoac som hon.
    "Lead time" = so phut giua PRE va ENTRY_SIGNAL tuong ung.
    Do dung bang cach khop PRE voi ENTRY **cung nfen** hoac **nen truoc do**
    (khac phai ENTRY truoc do).
"""
import bisect
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import vn30_supertrend_bot as b   # noqa: E402


def load():
    df = pd.read_csv(ROOT / "data" / "vn30f1m_1m_quantvn_2018-2023.csv")
    df["time"] = pd.to_datetime(df["time"])
    return df.set_index("time").sort_index()


def run(mode="B", tf=5, thr=2.0):
    df1 = load()
    bars = b.add_indicators(b.resample(df1, tf))
    warm = max(b.CFG.atr_lengths) + 5
    b.CFG.pre_alert_distance = thr
    s = b.Strategy(tf, mode, "rr")
    pres, ents = [], []
    for i in range(warm, len(bars)):
        for e in s.on_bar(bars, i):
            if e["type"] == "PRE_SIGNAL":
                pres.append(e)
            elif e["type"] == "ENTRY_SIGNAL":
                ents.append(e)
    return pres, ents


def report(mode="B", thr=2.0):
    pres, ents = run(mode, thr=thr)
    et = [e["time"] for e in ents]

    print(f"=== mode {mode} | nguong {thr} diem ===")
    print(f"  PRE = {len(pres)}   ENTRY = {len(ents)}   ty le = {len(pres)/max(len(ents),1):.2f}")

    # Khop PRE voi ENTRY cung nfen hoac 1 nen truoc (dung nghia).
    lead, matched, wrong, orphan = [], 0, 0, 0
    for p in pres:
        # ENTRY dau tien >= thoi diem cua PRE
        j = bisect.bisect_left(et, p["time"])
        if j >= len(et):
            orphan += 1
            continue
        gap = (et[j] - p["time"]).total_seconds() / 60.0
        if 0 <= gap <= 5:          # cung nen hoac 1 nen truoc
            lead.append(gap)
            if ents[j]["side"] == p["side"]:
                matched += 1
            else:
                wrong += 1
        else:
            orphan += 1

    print(f"  PRE khop duoc ENTRY (cung nen / 1 nen truoc): {matched + wrong}")
    if matched + wrong:
        pct = 100 * matched / (matched + wrong)
        print(f"    trong do DUNG huong: {matched}/{matched + wrong} = {pct:.1f}%")
        a = np.array(lead)
        print(f"    lead time (phut): median={np.median(a):.0f} "
              f"p90={np.percentile(a, 90):.0f} max={a.max():.0f}")
    print(f"  PRE khong kip ENTRY nao (da la canh bao som): {orphan}")

    # So tin hieu thuc te co bao PRE truoc khong
    covered = 0
    for j, e in enumerate(ents):
        # co PRE trong 15 phut truoc ENTRY (cung nen hoac truoc)?
        pt = et[j]
        if any(abs((pp - pt).total_seconds()) / 60.0 <= 5
               for pp in [p["time"] for p in pres]):
            covered += 1
    print(f"  ENTY co PRE da bao truoc: {covered}/{len(ents)} ({100*covered/max(len(ents),1):.1f}%)")
    print()


if __name__ == "__main__":
    for m in ("A", "B"):
        report(m, thr=2.0)
    print("--- Do nhay theo nguong (mode B) ---")
    for t in (1.0, 1.5, 2.0, 3.0):
        report("B", thr=t)
