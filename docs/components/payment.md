# Donate và PayOS

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Core tạo link và kiểm tra đơn. Frontend hiển thị mức tiền có sẵn, nhận số tùy chọn và render cảm ơn.

## Luồng xử lý

Giữ nhịp kiểm tra cũ 10 giây, tối đa 90 retry theo task. Khi PAID tạo giao tin cho người dùng và admin với khóa riêng. Lưu order code trong việc đang chờ.

## Điều kiện kiểm thử

Không tạo lại giao dịch khi timeout. Xử lý đơn hủy và hết lượt kiểm tra. Không thêm lịch sử thanh toán độc lập.
