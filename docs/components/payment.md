# Donate và PayOS

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Core tạo link và kiểm tra đơn. Frontend hiển thị mức tiền có sẵn, nhận số tùy chọn và render cảm ơn.

## Luồng xử lý

Giữ nhịp kiểm tra cũ 10 giây, tối đa 90 retry theo task. Khi PAID tạo giao tin cho người dùng và admin với khóa riêng. Lưu order code trong việc đang chờ.

## Điều kiện kiểm thử

Không tạo lại giao dịch khi timeout. Xử lý đơn hủy và hết lượt kiểm tra. Không thêm lịch sử thanh toán độc lập.

## Tạo và kiểm tra đơn

Dùng [SDK Python của payOS](https://github.com/payOSHQ/payos-lib-python) bản 1.1.1 với AsyncPayOS, timeout 10 giây, max_retries bằng 0. Giữ quy tắc trong payosService.py ở commit 989aeae của UTH Calendar. Mã đơn bằng giây Unix chia lấy dư 100000000, thời điểm hết hạn sau 900 giây. Bỏ ký tự @ trong username và giới hạn mô tả 25 ký tự. Hai URL hủy và quay lại đều là https://t.me/uth_calendar_bot. API trả checkout URL theo [hợp đồng donate](../api/donations.md).

Job payment.check gắn với users.id. Lần đầu chạy ngay khi worker nhận job, tối đa 90 lần thử lại. Mỗi lần chưa có kết quả cuối, Core đặt run_at sau 10 giây. Lịch thực tế phụ thuộc tải worker. Khi dịch vụ dừng, dữ liệu PostgreSQL cho phép tiếp tục kiểm tra mà không gọi lại thao tác tạo link.

Core kiểm tra chữ ký bằng SDK, đối chiếu mã đơn và số tiền. Chỉ PAID hợp lệ mới tạo payment.confirmed cho người donate và các ADMIN_IDS của cùng client. Khóa delivery tách theo đơn và người nhận. Nếu admin tự donate thì nhận một tin. Hủy, hết hạn và hết lượt chỉ báo cho người donate. Cập nhật job và ghi delivery cùng transaction sau khi đối chiếu lease và users.id. Nếu tài khoản bị xóa hoặc thay thế thì bỏ kết quả đang chạy. Không tạo bảng lịch sử riêng.
