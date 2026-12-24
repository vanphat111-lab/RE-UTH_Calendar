# Xác nhận giữ hoặc xóa tài khoản

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Chỉ chấp nhận request_id hiện hành của đúng user. Xác nhận giữ cập nhật last_confirmed_at và xóa cả bốn trường của yêu cầu. Xóa theo [quy trình retention](../components/retention.md).

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| POST | `/v1/retention/confirm` | request_id đang chờ | 204 |
| POST | `/v1/retention/delete` | request_id đang chờ | 204 |
