# Góp ý

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Core chuyển nội dung tới admin qua admin.feedback. Frontend giữ bước nhập và xác nhận. Không lập lịch sử góp ý riêng.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| POST | `/v1/feedback` | message | 202 gửi tới admin |
