# Deadline và tự dọn

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Course và THNN có cùng quy trình với session cách ly, kết quả độc lập và trạng thái hoàn thành theo nguồn.

## Luồng xử lý

GET gọi Course trước, chờ 0,5 giây rồi gọi THNN như scanAllMoodleDeadlines của bản cũ. Core kiểm tra lại phiên bản tài khoản sau khi nhận kết quả và cập nhật hạn đã biết trong PostgreSQL. PATCH chỉ thay đổi completed_deadlines theo users.id, nguồn và ID Moodle. Khóa user khi ghi để tránh xung đột với đổi tài khoản. Không giữ khóa DB trong lúc gọi trường.

Core lưu tối đa 8192 hạn vừa quan sát trong RAM để tra khi PATCH. Nếu restart hoặc mục bị loại khỏi cache trước khi đánh dấu, Core dùng quy tắc chưa biết hạn. Lần GET thấy lại mục đó sẽ bổ sung hạn. Dấu hoàn thành đã lưu và hạn dọn của nó tồn tại qua restart.

C07 cung cấp `app.state.deadlines.cleanup(now)` nhận thời gian có múi giờ, trả số dấu đã xóa. C08 sẽ gọi định kỳ, dự kiến lúc 03h. expires_at bằng max(due_at, completed_at) cộng 7 ngày. Không rõ hạn thì cộng 90 ngày từ lúc đánh dấu. Cập nhật khi quan sát gia hạn trước lúc dọn.

## Điều kiện kiểm thử

Chỉ xóa completed_deadlines. Quét quá khứ sau cleanup sẽ mất dấu hoàn thành. Hoãn dọn legacy đến khi xử lý nguồn.
