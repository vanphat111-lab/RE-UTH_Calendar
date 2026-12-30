# Xác nhận giữ hoặc xóa tài khoản

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Chỉ chấp nhận request_id hiện hành của đúng user. Xác nhận giữ cập nhật last_confirmed_at và xóa cả bốn trường của yêu cầu. Xóa theo [quy trình retention](../components/retention.md).

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| POST | `/v1/retention/confirm` | request_id đang chờ | 204 |
| POST | `/v1/retention/delete` | request_id đang chờ | 204 |

Cần Bearer và X-End-User-Id của người nhận. Body chỉ có request_id dạng UUID lấy từ payload retention.requested. Nút cũ, sai chủ, đã xử lý hoặc quá hạn trả 409. Body sai trả 422. Xác nhận và xóa cạnh tranh trên cùng yêu cầu chỉ có một thao tác thành công. Gửi lại nút sau khi xóa không tạo user mới.

Các thao tác hàng loạt dùng [API admin](admin.md). Quy tắc thời gian giao tin nằm trong [ACK](ack.md).

## Ví dụ xác nhận giữ tài khoản

Chỉ gửi sau khi người nhận chọn giữ tài khoản. Dùng giá trị từ payload, không dùng delivery_id hoặc attempt_id.

```http
POST /v1/retention/confirm HTTP/1.1
Authorization: Bearer <token>
X-End-User-Id: demo-001
Content-Type: application/json

{"request_id":"6eced860-8b84-48b4-9fe3-dd630bccc7b0"}
```

Thành công trả 204. Thời hạn 48 giờ bắt đầu khi nền tảng xác nhận đã nhận tin. Không tự gọi endpoint xóa khi người dùng đóng hộp thoại.
