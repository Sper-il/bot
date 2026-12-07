-- =====================================================================
-- 002_tp_options.sql
--
-- Thêm cột `tp_options` (JSONB) vào bảng `signals` để lưu SẴN 3 mức
-- Take Profit gợi ý cho mỗi tín hiệu vào lệnh:
--   rr      -> TP = entry ± risk × RR
--   swing   -> đỉnh/đáy gần nhất
--   prev_st -> đỉnh/đáy chu kỳ ST trước
--
-- Người dùng KHÔNG cần chọn trước — nhận cả 3 phương án rồi tự quyết.
-- =====================================================================

ALTER TABLE signals ADD COLUMN IF NOT EXISTS tp_options JSONB;

COMMENT ON COLUMN signals.tp_options IS
    '3 muc TP goi y (JSON array: mode/label/price/points) - nguoi dung tu chon';
