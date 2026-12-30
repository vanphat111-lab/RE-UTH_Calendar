# Góp ý

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Core chuyển nội dung tới admin qua admin.feedback. Frontend giữ bước nhập và xác nhận. Không lập lịch sử góp ý riêng.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| POST | `/v1/feedback` | message | 202 gửi tới admin |

Gửi Bearer, X-End-User-Id và body `{"message":"Nội dung góp ý"}`. Core áp dụng giới hạn spam, cho phép người chưa liên kết UTH. Tin chỉ chứa khoảng trắng hoặc có trường ngoài message trả 422. Nếu client chưa có quản trị viên, API trả 503.

Khi trả 202 với `data.status` bằng ACCEPTED, Core đã xếp một tin admin.feedback cho mỗi admin của cùng client. Payload chứa message và sender_id lấy từ X-End-User-Id. Frontend cần hiển thị nội dung do người dùng nhập dưới dạng văn bản an toàn.

## Ví dụ gửi từ backend

```http
POST /v1/feedback HTTP/1.1
Authorization: Bearer <token>
X-End-User-Id: demo-001
Content-Type: application/json

{"message":"Mình muốn xem tên cơ sở trong lịch tuần."}
```

Phản hồi HTTP 202

```json
{"data":{"status":"ACCEPTED"},"meta":{"trace_id":"4bf92f3577b34da6a3ce929d0e0e4736"}}
```
