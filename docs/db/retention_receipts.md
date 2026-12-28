# retention_receipts

[Database](index.md) · [Quy tắc ACK](../api/ack.md)

Migration 0005 giữ biên nhận độc lập sau khi ACK BOT_BLOCKED lần ba xóa user. Khóa chính delivery_id kiểu UUID. client_id kiểu TEXT giới hạn phạm vi. result kiểu JSONB chứa ACK đã chuẩn hóa gồm attempt_id, status và error. expires_at kiểu TIMESTAMPTZ có index, mặc định sau 7 ngày. Không lưu mã người nhận, MSSV hoặc nội dung thông báo.

Trong thời gian còn hiệu lực, ACK giống hệt trả 204, ACK khác trả 409. Sai client hoặc hết hạn trả 404. Cleanup dọn biên nhận hết hạn.
