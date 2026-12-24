# Tiêu chí nghiệm thu và bàn giao

[← Mục lục](../README.md) · uthCalendar / Vận hành và bàn giao

Giai đoạn Backend Core dùng client HTTP giả lập và PostgreSQL tạm. Kiểm tra hợp đồng delivery bằng SSE và ACK. Các ca cần giao diện, callback hoặc Telegram thật dành cho giai đoạn frontend sau này.

| Kịch bản|Điều phải chứng minh |
|---|---|
| Định danh | Cùng external_id khác client không đọc được nhau. Admin giả và ACK sai client bị từ chối. |
| Lịch | Ngày nghỉ, buổi tạm ngưng, thiếu giờ, thiếu dự báo và lỗi nguồn hiển thị đúng. |
| Deadline | Một Moodle lỗi không chặn nguồn kia. Hai event cùng ID khác nguồn độc lập. Gia hạn tính lại expires_at. |
| Nhắc lịch | Mute chặn lượt hôm nay, 19h ngày mai vẫn gửi. Hai lịch thứ Hai không xung đột. |
| SSE | Reconnect với cursor vượt tin chưa ACK vẫn phục hồi được. ACK lặp an toàn. Attempt cũ bị chặn. |
| Async | Restart sau commit trước enqueue vẫn nhận lại. Worker lỗi một job không hủy cả nhóm. |
| Caldera | Không có SSE client vẫn sync. Dữ liệu không đổi không phát lại. 202 không coi là Google đã ghi. Không xóa do nguồn thiếu. |
| Retention | Xác nhận đúng lần. Xóa user dọn session và job, giữ cleanup cần thiết. |
| Thanh toán | Không tạo trùng đơn hoặc tin cảm ơn khi retry. |
| Logging | Dò từ request HTTP qua Core và delivery theo trace. Kiểm thử lọc secret cả khi exception. |
| Migration | So sánh số dòng, FK, ID và sequence. Diễn tập rollback không phát sinh tin thật. |

Trước archive, bổ sung hướng dẫn chạy sạch, env mẫu, sơ đồ, contract OpenAPI và SSE, fixture ẩn danh, test CI, CHANGELOG, license và giới hạn hỗ trợ. Ghi rõ tích hợp trường không chính thức. Tài liệu này chưa xác nhận các bài kiểm thử ứng dụng đã chạy.

## Ca kiểm thử bổ sung

- Hai user cùng MSSV vẫn có phiên và dấu hoàn thành độc lập. A đổi sang B thất bại giữ nguyên A. Thành công tạo ID mới, bỏ kết quả HTTP của A về muộn, không xóa sự kiện trên lịch đích.
- Offline 60 giờ trước giao vẫn giữ user. Giao lúc 10h thì trước 10h hai ngày sau chưa đủ hạn. ACK lặp không đổi hạn.
- Ba lần xác nhận bị chặn dẫn tới xóa ngay. Hai lần bị chặn và một timeout không được xóa. Restart giữa các lượt không làm mất số lần đã xác nhận.
- Hai đợt request-all liên tiếp, ACK và nút cũ không thay đổi yêu cầu mới. Cleanup đọc lại sau confirm phải bỏ qua user đã xác nhận.
- Caldera nhận batch nhưng mất phản hồi, retry giữ nguyên nội dung. Phản hồi cũ không đánh dấu version mới. Tạm dừng đích giữ sự kiện. Chỉ xóa lịch khi đã xác nhận.
