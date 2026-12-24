# Caldera Lite

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Giữ hành vi source/ics dù bỏ icsd. Core sở hữu nguồn và trạng thái chờ. Caldera sở hữu tài khoản ngoài, OAuth, đích và mapping provider.

## Luồng xử lý

Khi dữ liệu hợp lệ thay đổi, ghi event và version trong DB, sau commit đánh thức coroutine. PUT /v1/sync/sources/uth/batches/{digest}. Retry cùng batch giữ digest. Maintenance quét việc tồn. 202 chỉ xác nhận nhận batch.

## Điều kiện kiểm thử

Không xóa khi dữ liệu thiếu. Không đánh dấu phiên bản mới từ receipt cũ. Giữ UID, alias, mapping và quy tắc deadline đang chạy. Kiểm tra provider với bản triển khai.

## Contract [Caldera Lite](https://github.com/vanphat111-lab/caldera-lite/blob/5c314405099f557715e063cbd6706d51b4fa8078/docs/concepts/event-delivery.md)

Dùng API key và X-End-User-Id theo định danh Caldera của subscription. Mỗi tài khoản kết nối có một lịch đích đang bật. Kiểm tra quyền ghi iCloud. Mỗi batch tối đa 100 UID khác nhau, version dương tăng theo UID. Khi mất phản hồi, gửi lại cùng ID và nội dung. ID hoặc version bị dùng lại với nội dung khác trả 409. HTTP 202 xác nhận Caldera đã lưu batch. Chỉ đánh dấu published cho đúng version được chấp nhận. Kiểm tra tình trạng giao qua GET /v1/sync/destinations.

Ngày kết thúc all-day là cận trên loại trừ. Với deadline có giờ và thiếu end, CalDAV bỏ DTEND, Google và Outlook thêm 5 phút.

DELETE /v1/sync/destinations/<account_id> tạm dừng giao và giữ sự kiện đã ghi. Thao tác đang chạy có thể hoàn tất. DELETE /v1/sync/calendars xóa sự kiện được theo dõi cả ở lịch đích cũ và đã tạm dừng. Khi nhận 202, theo dõi GET /v1/sync/calendars/cleanup đến completed. Trong lúc dọn, batch mới và đổi đích có thể trả 409.
