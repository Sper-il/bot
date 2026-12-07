#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kiem chung huong cua PRE_SIGNAL so voi ENTRY_SIGNAL that.

Muc tieu: xac ninh PRE bao DUNG huong (side) hay khong, va tim quy tac
chon duong ST sao cho ty le khop cao nhat.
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


def analyze(df1, tf=5):
    bars = b.add_indicators(b.resample(df1, tf))
    warm = max(b.CFG.atr_lengths) + 5
    n = len(b.CFG.atr_lengths)

    # Với mỗi nến, tính:
    #   - band của đường k, hướng dr_k
    #   - đường GẦN NHẤT (min |close - st|) và hướng dự đoán
    rows = []
    for i in range(warm, len(bars)):
        close = float(bars["close"].iat[i])
        st = np.array([bars[f"st{k}"].iat[i] for k in range(n)], dtype=float)
        dr = np.array([bars[f"dr{k}"].iat[i] for k in range(n)], dtype=int)
        if np.isnan(st).any():
            continue
        dist = np.abs(close - st)
        k = int(np.argmin(dist))
        band = float(st[k])
        d = int(dr[k])
        # Quy tắc hiện tại: dr=+1 -> band dưới -> sắp đảo chiều XUỐNG (-1)
        side = -1 if d == 1 else +1
        # Thêm: việc band nằm trên hay dưới giá
        band_below = band < close
        rows.append(dict(i=i, time=bars.index[i], close=close, band=band,
                         dr=d, dist=float(dist[k]), side=side,
                         band_below=band_below, n_up=int((dr == 1).sum())))
    return bars, rows


def main():
    df1 = load()
    bars, rows = analyze(df1)
    idx = {r["time"]: r for r in rows}
    times = [r["time"] for r in rows]

    # Lấy ENTRY thật
    s = b.Strategy(5, "B", "rr")
    warm = max(b.CFG.atr_lengths) + 5
    ents = []
    for i in range(warm, len(bars)):
        for e in s.on_bar(bars, i):
            if e["type"] == "ENTRY_SIGNAL":
                ents.append(e)
    et = [e["time"] for e in ents]

    print(f"nến phân tích = {len(rows)}   ENTRY = {len(ents)}")

    # Với mỗi ENTRY, xem nến ngay TRƯỚC nó: band ở đâu, dr là gì, và
    # khoảng cách bao nhiêu. Điều này cho biết "mẫu hình" trước tín hiệu.
    print("\n--- 25 nến ngay trước ENTRY (mode B) ---")
    print("time                 close   band     dr  dist   band<close?  n_up")
    for e in ents[:25]:
        j = bisect.bisect_left(et, e["time"]) - 1
        if j < 0:
            continue
        t_prev = et[j] - pd.Timedelta(minutes=5)
        r = idx.get(t_prev)
        if not r:
            continue
        print(f"{str(t_prev):20s} {r['close']:7.1f} {r['band']:7.1f} {r['dr']:+3d} "
              f"{r['dist']:6.2f}  {str(r['band_below']):>5s}      {r['n_up']}")

    # Thống kê: trong 3 nến trước ENTRY, đường gần nhất có dr nào, band nằm ở đâu?
    print("\n--- Thống kê 5 nến trước ENTRY ---")
    dr_hist = {}
    below_hist = {}
    for e in ents:
        j = bisect.bisect_left(et, e["time"]) - 1
        if j < 0:
            continue
        t_prev = et[j]
        for k in range(1, 6):
            r = idx.get(t_prev - pd.Timedelta(minutes=5 * k))
            if not r:
                continue
            dr_hist[r["dr"]] = dr_hist.get(r["dr"], 0) + 1
            below_hist[r["band_below"]] = below_hist.get(r["band_below"], 0) + 1
    print("dr của đường gần nhất:", dr_hist)
    print("band nằm dưới giá?   :", below_hist)

    # Kiểm tra quy tắc: nếu band nằm DƯỚI giá (dr=+1) -> đảo chiều XUỐNG
    print("\n--- Kiểm tra quy tắc dự đoán ---")
    for name, pred in [
        ("band dưới giá -> SHORT", lambda r: -1 if r["band_below"] else +1),
        ("dr=+1 -> SHORT", lambda r: -1 if r["dr"] == 1 else +1),
    ]:
        good = tot = 0
        for e in ents:
            j = bisect.bisect_left(et, e["time"]) - 1
            if j < 0:
                continue
            r = idx.get(et[j] - pd.Timedelta(minutes=5))
            if not r:
                continue
            tot += 1
            if pred(r) == e["side"]:
                good += 1
        print(f"  {name}: {good}/{tot} = {100*good/max(tot,1):.1f}%")


if __name__ == "__main__":
    main()
