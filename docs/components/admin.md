# Quản trị và feedback

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Frontend giữ thao tác xem trước và xác nhận. Core kiểm tra quyền, quét toàn hệ thống, thống kê, retention, thời tiết và fan-out.

## Luồng xử lý

Feedback tới admin qua SSE. Broadcast có định danh đợt và khóa theo người nhận. Resume sau restart mà không tạo lại delivery đã có.

## Điều kiện kiểm thử

Mô phỏng caller thường truy cập admin, admin ngoài users, người nhận block và batch lỗi một phần.
