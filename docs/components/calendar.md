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

## Ghi nhận từ UTH

UthCalendar.schedule và week ghi nhận lịch ngày, tuần và phần bổ sung giờ. Lịch tháng dùng để chọn ngày cần đọc. UthCalendar.months ghi nhận từng tháng Moodle hợp lệ và deadlines bổ sung các mục hiển thị ngoài khoảng quét. Cả tra cứu thủ công lẫn tác vụ nhắc lịch đều dùng đường này. Core chỉ ghi cho nguồn đã bật trước lúc bắt đầu đọc. Lỗi ghi nhận được log riêng và không làm hỏng lượt tra cứu.

UID Portal dựa trên ID buổi hoặc mã lớp, ngày và tiết học. Alias giữ UID khi Portal bổ sung ID. Chỉ dọn bản trùng đã xác minh sau khi bản giữ lại được chấp nhận. Deadline dùng UID riêng theo nguồn và ID Moodle, hiển thị cả ngày với giờ LMS trong tiêu đề. Không suy ra lệnh xóa từ danh sách rỗng hoặc dữ liệu thiếu.

Một publisher trong Core gửi tối đa 100 thay đổi mỗi batch. Từ migration 0004, pending_batch lưu bản gửi qua restart. Lỗi tạm thời thử tối đa 5 lượt, sau đó POST sync để thử lại. Đổi MSSV tạo PAUSE cho UUID cũ, giữ lịch đã ghi, không tự thu hồi thông tin xác thực ở provider. DELETE Calendar tạo yêu cầu dọn riêng và vẫn tiếp tục nếu đổi MSSV.

Scanner chạy mỗi phút, tối đa 4 lượt mỗi tick, lease 4 phút. Yêu cầu thủ công ưu tiên dữ liệu mới trong 15 phút gần nhất. Portal quét 30 ngày từ ngày mai, làm mới tháng và 7 ngày gần sau 20 giờ, các ngày xa sau 144 giờ. Moodle quét 14 ngày hoặc 90 ngày theo nhóm UUID và khi có yêu cầu thủ công. Chỉ đánh dấu đủ tháng nếu đủ ngày. Xem [khung giờ](../runtime/scheduler.md).
