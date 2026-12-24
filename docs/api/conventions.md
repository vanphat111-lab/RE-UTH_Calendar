# REST v1 và định danh client

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Core lắng nghe cổng nội bộ 8080. REST, SSE, ACK dùng chung FastAPI, middleware và phiên bản. Auth service qua Authorization Bearer. Core ánh xạ key sang client_id. X-End-User-Id do frontend đã xác thực cung cấp cho thao tác user. Tra cứu bằng cặp client_id và external_id. Phân quyền admin tại Core. SSE và ACK dùng scope client và kiểm tra quyền delivery. Truyền dữ liệu nhạy cảm trên kênh bảo vệ. Không lưu secret vào log.

OpenAPI 3.1 dự kiến tại /openapi.json, giao diện /docs. /healthz kiểm tra tiến trình, /readyz kiểm tra khả năng phục vụ. Bốn đường dẫn hạ tầng nằm ngoài 34 operation v1. URL kebab-case, JSON snake_case, enum UPPER_SNAKE_CASE, ngày YYYY-MM-DD, timestamp RFC 3339. UUID biểu diễn dạng chuỗi, ID ngoài coi như opaque string.

```json
{"data":{"registered":true},"meta":{"trace_id":"4bf92f3577b34da6a3ce929d0e0e4736"}}
```

Lỗi dùng application/problem+json theo Problem Details. Frontend dịch code sang lời nhắn phù hợp.

```json
{"type":"urn:uth:error:portal-unavailable","title":"Portal unavailable","status":503,"code":"PORTAL_UNAVAILABLE","detail":"Upstream unavailable","retryable":true,"trace_id":"4bf92f3577b34da6a3ce929d0e0e4736"}
```

200 trả dữ liệu, 201 tạo tài nguyên, 202 nhận xử lý nền, 204 không có body. 400 sai cú pháp, 401 sai xác thực caller, 403 thiếu quyền, 404 không tìm thấy, 409 xung đột, 422 sai dữ liệu, 429 quá hạn mức. 500 lỗi nội bộ, 502 lỗi phản hồi ngoài, 503 tạm dừng, 504 timeout. Phân biệt phiên trường hết hạn với lỗi xác thực frontend. Không tự retry yêu cầu tạo đơn thanh toán khi chưa biết kết quả.
