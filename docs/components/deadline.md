# Deadline và tự dọn

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Course và THNN có cùng quy trình với session cách ly, kết quả độc lập và trạng thái hoàn thành theo nguồn.

## Luồng xử lý

GET gọi Course và THNN song song. Core kiểm tra lại phiên bản tài khoản sau khi nhận kết quả và cập nhật hạn đã biết trong PostgreSQL. PATCH chỉ thay đổi completed_deadlines theo users.id, nguồn và ID Moodle. Khóa user khi ghi để tránh xung đột với đổi tài khoản. Không giữ khóa DB trong lúc gọi trường.

Các lượt đọc đồng thời chỉ chia sẻ request Moodle đang chạy khi trùng users.id, phiên bản tài khoản, nguồn và danh sách tháng. Mỗi lượt tự lọc khoảng ngày và đối chiếu dấu hoàn thành. Khi tác vụ hoàn tất hoặc lỗi, Core bỏ kết quả. Không dùng dữ liệu cũ khi trường lỗi. Phiên Moodle còn hạn và khớp phiên bản liên kết được dùng lại mà không cần đọc và giải mã thông tin đăng nhập lần nữa.

Core không giữ hạn trong RAM sau GET. PATCH đánh dấu mới dùng quy tắc chưa biết hạn. Lần GET tiếp theo thấy lại mục đó sẽ bổ sung hạn và tính lại thời điểm dọn. Dấu hoàn thành đã lưu và hạn dọn của nó tồn tại qua restart.

C07 cung cấp `app.state.deadlines.cleanup(now)` nhận thời gian có múi giờ, trả số dấu đã xóa. C08 gọi định kỳ vào 03:00 theo giờ Việt Nam. expires_at bằng max(due_at, completed_at) cộng 7 ngày. Không rõ hạn thì cộng 90 ngày từ lúc đánh dấu. Cập nhật khi quan sát gia hạn trước lúc dọn.

## Điều kiện kiểm thử

Chỉ xóa completed_deadlines. Quét quá khứ sau cleanup sẽ mất dấu hoàn thành. Hoãn dọn legacy đến khi xử lý nguồn.
