#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kiem chung: PRE co canh bao DUNG truoc ENTRY khong?

Voi moi ENTRY_SIGNAL, kiem tra xem o nến TIN HIEU (nen truoc nen vao lenh),
co duong ST nao dang "ap sat" gia voi khoang cach <= nguong khong, va huong
do co khop voi huong ENTRY khong.

Neu ty le khop cao -> co the canh bao PRE 1 nen truoc ENSHIP, dung nhu mong doi.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import vn30_supertrend_bot as b   # noqa: E402


def main():
    df = pd.read_csv(ROOT / "data" / "vn30f1m_1m_quantvn_2018-2023.csv")
    df["time"] = pd.to_datetime(df["time"])
    df1 = df.set_index("time").sort_index()
    bars = b.add_indicators(b.resample(df1, 5))
    warm = max(b.CFG.atr_lengths) + 5
    n = len(b.CFG.atr_lengths)

    # Lấy ENTRY + nến tín hiệu
    s = b.Strategy(5, "B", "rr")
    sigs = []
    for i in range(warm, len(bars)):
        for e in s.on_bar(bars, i):
            if e["type"] == "ENTRY_SIGNAL":
                sigs.append((i, e))

    print(f"ENTRY signals: {len(sigs)}\n")
    print("Nến tín hiệu: đường GẦN NHẤT (theo dr nến trước) và khoảng cách")
    print("time                 close   k  dr_prev  band      dist   pred_side  entry_side  match")

    stats = {1.0: [0, 0], 1.5: [0, 0], 2.0: [0, 0], 3.0: [0, 0]}
    shown = 0
    for i, e in sigs:
        if i < 1:
            continue
        close = float(bars["close"].iat[i])
        st_prev = np.array([bars[f"st{k}"].iat[i - 1] for k in range(n)], dtype=float)
        dr_prev = np.array([bars[f"dr{k}"].iat[i - 1] for k in range(n)], dtype=int)
        if np.isnan(st_prev).any():
            continue
        dists = np.abs(close - st_prev)
        k = int(np.argmin(dists))
        d = int(dr_prev[k])
        pred_side = -1 if d == 1 else +1
        match = pred_side == e["side"]

        for thr in stats:
            if dists[k] <= thr:
                stats[thr][1] += 1
                if match:
                    stats[thr][0] += 1

        if shown < 22:
            shown += 1
            print(f"{str(bars.index[i]):19s} {close:7.1f} {k:3d} {d:+6d}  "
                  f"{st_prev[k]:8.1f} {dists[k]:7.2f}  {pred_side:+9d} {e['side']:+11d}  "
                  f"{'YES' if match else 'no'}")

    print("\n=== Tỉ lệ khớp hướng theo ngưỡng (nến tín hiệu) ===")
    for thr in sorted(stats):
        good, tot = stats[thr]
        pct = 100 * good / tot if tot else 0
        print(f"  ngưỡng {thr} điểm: bắt được {tot}/{len(sigs)} nến tín hiệu "
              f"({100*tot/len(sigs):.1f}%), trong đó đúng hướng {good}/{tot} = {pct:.1f}%")


if __name__ == "__main__":
    main()
