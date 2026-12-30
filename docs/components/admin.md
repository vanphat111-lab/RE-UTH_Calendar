# Quản trị và feedback

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Frontend giữ thao tác xem trước và xác nhận. Core kiểm tra quyền, quét toàn hệ thống, thống kê, retention, thời tiết và fan-out.

## Luồng xử lý

Feedback tới admin qua SSE. Broadcast có định danh đợt và khóa theo người nhận. Resume sau restart mà không tạo lại delivery đã có.

## Điều kiện kiểm thử

Mô phỏng caller thường truy cập admin, admin ngoài users, người nhận block và batch lỗi một phần.

## Phục hồi

Worker khóa job theo ID, lượt thử và lease. PostgreSQL ghi các delivery broadcast hoặc job nhắc, báo cáo và trạng thái hoàn tất trong cùng giao dịch. Nếu tiến trình dừng giữa chừng, PostgreSQL rollback toàn bộ và worker có thể nhận lại sau khi lease hết hạn. Mỗi người nhận có ACK riêng nên một người bị chặn không cản các tin khác. Khi hoàn thành, worker bỏ nội dung broadcast khỏi payload job.

Lệnh quét thủ công dùng khóa theo đợt, nguồn và user. Nhắc thủ công hết hạn lúc 0 giờ tiếp theo theo giờ Việt Nam. Lúc 19 giờ, quét Portal thủ công vẫn lấy hôm nay, lịch tự động lấy ngày mai. Cả hai đi qua cùng bước kiểm tra tùy chọn trước và sau khi gọi UTH.
