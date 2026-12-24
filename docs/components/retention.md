# Retention và xóa user

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Sau 30 ngày từ last_confirmed_at, tạo yêu cầu xác nhận. Mỗi đợt request-all mới thay thế yêu cầu trước, vô hiệu nút và lượt gửi cũ. Chỉ yêu cầu mới nhất có hiệu lực. Khi Telegram nhận đủ tin, ghi delivered_at và đặt expires_at = delivered_at + 48 giờ. Telegram offline trước khi giao thì chưa tính hạn. Offline sau khi giao không làm dừng đồng hồ.

## Luồng xử lý

Nếu Telegram xác nhận người dùng chặn bot, thử lại thêm hai lần. Khi cả ba lần đều xác nhận bị chặn cho cùng request_id, xóa ngay, không đợi 48 giờ. Timeout, offline, 429, mất ACK hoặc lỗi khác không được tính là bằng chứng bị chặn.

Tuần tự hóa confirm, delete, request-all và cleanup bằng khóa theo user. Sau khi lấy khóa, đọc lại request_id và điều kiện xóa. Xác nhận và cleanup không cùng thay đổi một yêu cầu.

Khi xóa, ghi nhật ký, dọn delivery cá nhân theo client và recipient, xóa user cùng phiên, job và dữ liệu phụ thuộc trong một transaction. Sau commit hủy việc trong RAM nếu có thể, bỏ kết quả HTTP cũ, chặn ghi hoặc gửi cho user mới. Giữ các cleanup Caldera đã được yêu cầu rõ ràng. Không tự gọi DELETE /v1/sync/calendars khi đổi MSSV hoặc xóa user. Xem [đề xuất ngắt đồng bộ](../operations/proposals.md).

## Điều kiện kiểm thử

Kiểm tra các mốc thời gian, nút cũ, gửi lại và xóa trong [bộ nghiệm thu](../operations/tests.md).
