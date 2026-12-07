#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tiền cảnh báo (PRE) — phát hiện "sắp có điểm vào lệnh" trước khi tín hiệu thật.

Ý tưởng:
    Tín hiệu vào lệnh chỉ xuất hiện SAU khi nến đóng (đóng nến xuống dưới đường
    Supertrend). Người dùng muốn được cảnh báo TRƯỚC đó, để kịp chuẩn bị.

Cách tính:
    Với mỗi đường Supertrend, đường đang "giữ giá" là đường có hướng đồng thuận
    với giá hiện tại:
        - dr = +1 (uptrend): đường nằm DƯỚI giá -> giá sẽ đảo chiều xuống khi
          đóng nến xuống dưới đường này.
        - dr = -1 (downtrend): đường nằm TRÊN giá -> giá sẽ đảo chiều lên khi
          đóng nến vượt đường này.

    Khoảng cách tới đường gần nhất = min(|close - st_k|) trên tập đường đang
    "giữ giá" theo hướng đã xác định. Đây chính là khoảng cách mà giá cần
    đi để có tín hiệu.

    Hướng tín hiệu sắp tới:
        - Nếu đường giữ giá nằm DƯỚI giá (dr=+1) và giá áp sát đường → sắp đảo
          chiều XUỐNG (side = -1, SHORT).
        - Nếu đường giữ giá nằm TRÊN giá (dr=-1) và giá áp sát đường → sắp đảo
          chiều LÊN (side = +1, LONG).

Chống spam:
    Lớp AlertGate nhớ trạng thái "đã cảnh báo" theo khóa (tf, mode, side).
    Chỉ báo lại khi giá đã rời đi đủ xa (vượt threshold * RESET_FACTOR) rồi
    quay lại — tránh spam mỗi nến khi giá đứng ngay cạnh đường.
"""
import numpy as np

# Ngưỡng cảnh báo mặc định (điểm index). 2.0 điểm là ngưỡng hợp lý cho VN30F1M.
DEFAULT_DISTANCE = 2.0
# Khoảng cách tối đa cho phép điều chỉnh (sanity check).
MIN_DISTANCE = 0.5
MAX_DISTANCE = 20.0
# Giá phải rời đường bao nhiêu lần ngưỡng thì mới "mở khoá" để báo lại.
RESET_FACTOR = 2.0


def clamp_distance(value, default=DEFAULT_DISTANCE):
    """Chuẩn hoá ngưỡng cảnh báo về khoảng hợp lệ."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    return max(MIN_DISTANCE, min(MAX_DISTANCE, v))


def nearest_band(bars, i, mode="B"):
    """Tìm đường Supertrend gần giá nhất và hướng đảo chiều sắp tới.

    Args:
        bars: DataFrame có cột st0..stN và dr0..drN (output của add_indicators).
        i: chỉ số nến hiện tại (nến đã đóng).
        mode: "A" (cả 4 đường) hoặc "B" (đường gần nhất bị phá).

    Returns:
        dict hoặc None: {"distance", "side", "band", "atr_len", "n_agree", "flipped_now"}
        - distance: khoảng cách (điểm) từ giá đóng tới đường gần nhất
        - side: +1 nếu sắp đảo chiều LÊN (LONG), -1 nếu sắp đảo chiều XUỐNG
        - band: giá trị đường ST tương ứng
        - atr_len: độ dài ATR của đường đó
        - n_agree: số đường đang cùng hướng (dùng cho mode A)
        - flipped_now: True nếu đường đó VỪA đảo chiều ở nến i (tức nến i
          chính là nến tín hiệu, không phải nến cảnh báo)
    """
    n = len([c for c in bars.columns if c.startswith("st")])
    if n == 0 or i < 1:
        return None

    close = float(bars["close"].iat[i])
    st_now = np.array([bars[f"st{k}"].iat[i] for k in range(n)], dtype=float)
    dr_now = np.array([bars[f"dr{k}"].iat[i] for k in range(n)], dtype=int)
    # Hướng của nến TRƯỚC (dr tại i-1): đây là hướng đang "giữ giá" tại nến i.
    # Quan trọng: dùng dr[i-1] chứ không phải dr[i], vì khi nến i vừa đóng và
    # đảo chiều thì dr[i] đã là hướng MỚI, còn band st[i] vẫn là band CŨ
    # (công thức SuperTrend dùng trend_up[1] / trend_down[1]).
    dr_prev = np.array([bars[f"dr{k}"].iat[i - 1] for k in range(n)], dtype=int)
    st_prev = np.array([bars[f"st{k}"].iat[i - 1] for k in range(n)], dtype=float)

    if np.isnan(st_now).any() or np.isnan(st_prev).any():
        return None

    # Đường "giữ giá" = đường nằm dưới giá khi uptrend, nằm trên giá khi downtrend.
    # Với uptrend (dr=+1), đường giữ giá là band DƯỚI và giá sẽ đảo chiều XUỐNG.
    holding_up = dr_prev == 1                      # đang uptrend -> band dưới giữ giá
    holding_dn = dr_prev == -1                     # đang downtrend -> band trên giữ giá

    cands = []
    for k in range(n):
        # Dùng band tại nến i-1 (band đang thực sự giữ giá lúc nến i mở ra).
        band = float(st_prev[k])
        dist = abs(close - band)
        # flipped_now: đường này đã đổi hướng ở nến i -> nến i là nến TÍN HIỆU,
        # không phải nến cảnh báo trước.
        flipped_now = bool(dr_now[k] != dr_prev[k])
        if holding_up[k]:
            # band dưới giá -> giá sắp đảo chiều xuống (SHORT)
            cands.append((dist, k, band, -1, flipped_now))
        elif holding_dn[k]:
            # band trên giá -> giá sắp đảo chiều lên (LONG)
            cands.append((dist, k, band, +1, flipped_now))

    if not cands:
        return None

    cands.sort(key=lambda x: x[0])
    dist, k, band, side, flipped_now = cands[0]

    # Mode A chỉ tín hiệu khi CẢ 4 đường cùng đổi hướng -> phải có đủ 4 đường
    # cùng phía. Với tiền cảnh báo, ta đếm số đường đang cùng hướng để biết
    # tín hiệu đang "mạnh" hay chỉ "yếu" (1 trong 4 đường áp sát).
    if side < 0:
        n_agree = int(holding_up.sum())
    else:
        n_agree = int(holding_dn.sum())

    atr_len = None
    lengths = bars.attrs.get("atr_lengths") if hasattr(bars, "attrs") else None
    if lengths and k < len(lengths):
        atr_len = lengths[k]

    return dict(distance=round(float(dist), 3), side=side, band=round(float(band), 2),
                atr_len=atr_len, n_agree=n_agree, k=k, flipped_now=flipped_now)


def detect(bars, i, mode="B", threshold=DEFAULT_DISTANCE):
    """Phát hiện tiền cảnh báo tại nến i.

    Chỉ cảnh báo khi nến i CHƯA phá đường (flipped_now == False). Nếu nến i đã
    phá đường thì đó là nến tín hiệu (ENTRY_SIGNAL), không phải cảnh báo.

    Trả về dict tín hiệu PRE hoặc None:
        {"type": "PRE_SIGNAL", "side", "price", "distance", "band", "atr_len",
         "mode", "time"}
    """
    info = nearest_band(bars, i, mode)
    if not info:
        return None
    # Nến này đã phá đường -> là nến tín hiệu, không cảnh báo trước.
    if info["flipped_now"]:
        return None
    thr = clamp_distance(threshold)
    if info["distance"] > thr:
        return None
    # Mode A ("Cả 4 đường") chỉ tín hiệu khi CẢ 4 đường cùng đổi hướng.
    # Vì vậy tiền cảnh báo cũng yêu cầu đủ 4 đường cùng hướng, nếu không sẽ
    # báo cảnh báo cho những lần chỉ 1-3 đường đổi (mode B).
    n_lines = len([c for c in bars.columns if c.startswith("st")])
    if mode == "A" and info["n_agree"] < n_lines:
        return None
    return dict(
        type="PRE_SIGNAL",
        side=info["side"],
        price=round(float(bars["close"].iat[i]), 2),
        distance=info["distance"],
        band=info["band"],
        atr_len=info["atr_len"],
        n_agree=info["n_agree"],
        mode=mode,
        time=bars.index[i],
    )


class AlertGate:
    """Chống gửi trùng cảnh báo PRE.

    Một khóa (tf, mode, side) được báo lại khi có một trong các điều kiện:
        a) Lần đầu tiên gặp khóa này.
        b) Giá đã rời đủ xa (distance > threshold * RESET_FACTOR) -> cơ hội mới.
        c) Giá đã TIẾN GẦN đường đáng kể so với lần báo trước
           (distance <= last_distance * APPROACH_FACTOR) -> đang chạm band,
           đây là lúc đáng báo nhất.
        d) Đường Supertrend đã đảo chiều (on_flip) -> hướng mới, báo lại.

    Nhờ vậy:
        * Giá đứng yên cạnh đường -> không spam mỗi nến.
        * Giá tiến gần dần về đường -> có cảnh báo đúng lúc.
        * Giá bật ra xa rồi quay lại -> báo lại (tín hiệu mới, đáng cảnh báo).
    """

    # Ngưỡng coi là "tiến gần đáng kể" so với lần báo trước.
    APPROACH_FACTOR = 0.6

    def __init__(self):
        self._armed = {}      # key -> {"distance": float, "notified": bool}

    def should_notify(self, key, distance, threshold=DEFAULT_DISTANCE):
        """True nếu nên gửi cảnh báo cho khóa này.

        Args:
            key: khóa duy nhất, ví dụ ("5", "B", -1).
            distance: khoảng cách hiện tại tới đường (điểm).
            threshold: ngưỡng cảnh báo.
        """
        thr = clamp_distance(threshold)
        reset_at = thr * RESET_FACTOR
        st = self._armed.get(key)
        if st is None:
            self._armed[key] = {"distance": distance, "notified": True}
            return True
        last = st["distance"]
        # (b) Giá đã rời đủ xa -> mở khoá, cho phép báo lại
        if distance > reset_at:
            self._armed[key] = {"distance": distance, "notified": True}
            return True
        # (c) Giá đã tiến gần đáng kể -> đang chạm band, đáng báo
        if distance <= last * self.APPROACH_FACTOR:
            self._armed[key] = {"distance": distance, "notified": True}
            return True
        # Đã báo rồi, giá không tiến gần thêm -> không báo lại
        self._armed[key]["distance"] = distance
        return False

    def on_flip(self, key):
        """Gọi khi đường Supertrend đã đảo chiều -> mở khoá cảnh báo cho hướng mới.

        Sau khi đảo chiều, cùng một hướng sẽ là một cơ hội MỚI, nên được báo lại.
        """
        st = self._armed.get(key)
        if st is not None:
            st["notified"] = False

    def reset(self, key=None):
        """Xoá trạng thái (một key cụ thể, hoặc toàn bộ nếu key=None)."""
        if key is None:
            self._armed.clear()
        else:
            self._armed.pop(key, None)

    def state(self):
        """Trạng thái hiện tại (để debug/log)."""
        return {str(k): dict(v) for k, v in self._armed.items()}
