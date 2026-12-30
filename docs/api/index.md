# API v1 · 35 thao tác

[← Mục lục](../README.md) · [Bắt đầu](quickstart.md) · [Xác thực và lỗi](conventions.md) · [Dữ liệu](data.md) · [OpenAPI](../../schemas/openapi.yaml)

Chọn tên nhóm để xem chi tiết. Các đường dẫn dùng URL gốc của Core. Tham số trong ngoặc nhọn được thay bằng giá trị thật đã mã hóa theo từng đoạn URL.

| Nhóm|Method|Endpoint|Đầu vào hoặc mục đích|Phản hồi |
|---|---|---|---|---|
| [account](account.md) | DELETE | `/v1/account` | X-Account-Revision | 204 đã xóa |
| [account](account.md) | GET | `/v1/account` | Trạng thái đăng ký | 200 registered, updated_at |
| [account](account.md) | PUT | `/v1/account` | username, password | 200 registered, updated_at |
| [schedules](schedules.md) | GET | `/v1/schedules/day` | date | 200 date, classes[] |
| [schedules](schedules.md) | GET | `/v1/schedules/week` | date thuộc tuần | 200 start_date, end_date, days[] |
| [deadlines](deadlines.md) | GET | `/v1/deadlines` | start_date và days tùy chọn | 200 course, thnn |
| [deadlines](deadlines.md) | PATCH | `/v1/deadlines/{source}/{id}` | completed boolean | 200 completed |
| [notifications](notifications.md) | GET | `/v1/notifications/settings` | Đọc cấu hình | 200 schedule_enabled, deadline_enabled, schedule_muted_date |
| [notifications](notifications.md) | PATCH | `/v1/notifications/settings` | Các cờ cần đổi | 200 cấu hình mới |
| [notifications](notifications.md) | PUT | `/v1/notifications/schedules/mute` | date hôm nay | 204 |
| [calendar](calendar.md) | GET | `/v1/calendar` | Trạng thái | 200 sources, connected, delete_pending, last_synced_at |
| [calendar](calendar.md) | PATCH | `/v1/calendar/sources` | portal và/hoặc deadline boolean | 200 sources |
| [calendar](calendar.md) | POST | `/v1/calendar/connect/{provider}` | Bắt đầu kết nối theo provider | 200 URL cấp quyền hoặc trạng thái liên kết |
| [calendar](calendar.md) | GET | `/v1/calendar/accounts` | Tài khoản đã kết nối | 200 accounts[] |
| [calendar](calendar.md) | GET | `/v1/calendar/accounts/{id}/calendars` | ID tài khoản | 200 calendars[] |
| [calendar](calendar.md) | PUT | `/v1/calendar/destinations/{id}` | ID tài khoản và body calendar_id | 204 |
| [calendar](calendar.md) | POST | `/v1/calendar/sync` | Đồng bộ nguồn đang bật | 202 ACCEPTED |
| [calendar](calendar.md) | DELETE | `/v1/calendar` | Xóa sự kiện và ngắt kết nối | 202 delete_pending |
| [calendar](calendar.md) | GET | `/v1/calendar/cleanup` | Đọc tiến độ dọn | 200 trạng thái |
| [donations](donations.md) | POST | `/v1/donations` | amount VND từ 2.000 | 200 order_code, amount, payment_url |
| [feedback](feedback.md) | POST | `/v1/feedback` | message | 202 gửi tới admin |
| [system](system.md) | GET | `/v1/system/status` | Kiểm tra kết nối | 200 trạng thái và latency_ms từng nguồn |
| [retention](retention.md) | POST | `/v1/retention/confirm` | request_id đang chờ | 204 |
| [retention](retention.md) | POST | `/v1/retention/delete` | request_id đang chờ | 204 |
| [admin](admin.md) | GET | `/v1/admin/stats` | Tổng quan | 200 thống kê |
| [admin](admin.md) | POST | `/v1/admin/broadcasts` | content đã xác nhận | 202 job_id |
| [admin](admin.md) | POST | `/v1/admin/scans/portal` | Quét Portal | 202 job_id |
| [admin](admin.md) | POST | `/v1/admin/scans/deadlines` | Quét Course và THNN | 202 job_id |
| [admin](admin.md) | POST | `/v1/admin/weather/refresh` | Cập nhật thời tiết | 202 job_id |
| [admin](admin.md) | GET | `/v1/admin/retention/stats` | Thống kê retention | 200 thống kê |
| [admin](admin.md) | POST | `/v1/admin/retention/request-all` | Yêu cầu tất cả xác nhận | 202 job_id |
| [admin](admin.md) | POST | `/v1/admin/retention/cleanup` | Dọn người dùng quá hạn | 202 job_id |
| [admin](admin.md) | POST | `/v1/admin/retention/maintenance` | Chạy bảo trì | 202 job_id |
| [sse](sse.md) | GET | `/v1/events/stream` | Accept text/event-stream | 200 stream |
| [ack](ack.md) | PUT | `/v1/deliveries/{id}/result` | attempt_id, status, error nếu lỗi | 204 |
