# Danh mục payload SSE

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

| Event|Payload|ACK |
|---|---|---|
| schedule.reminder | date, classes theo lịch ngày, allow_mute | Có |
| deadline.reminder | source, start_date, days, items theo deadline | Có |
| payment.confirmed | order_code, amount | Có |
| payment.closed | order_code, amount, status gồm CANCELLED, EXPIRED hoặc TIMED_OUT | Có |
| retention.requested | request_id, requested_at, expires_at=null khi chưa giao | Có |
| admin.broadcast | content | Có |
| admin.feedback | message và tham chiếu người gửi cần thiết | Có |
| admin.report | job_id, operation, status, total, succeeded, failed | Có |
| stream.connected | Thông tin kết nối tùy chọn | Không |
| heartbeat | Comment SSE | Không |

Dùng chung kiểu dữ liệu [buổi học](schedules.md) và [deadline](deadlines.md). Tránh HTML, Markdown hoặc callback Telegram trong payload nghiệp vụ. Tin lỗi nguồn tự động cần giữ đúng quy tắc hiển thị cũ, kiểm chứng bằng fixture trước khi đóng băng payload.
