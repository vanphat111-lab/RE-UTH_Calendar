# Xác thực và phản hồi HTTP

[Ví dụ chạy thử](quickstart.md) · [Danh mục API](index.md) · [Kiểu dữ liệu](data.md)

Core phục vụ REST và SSE trên cổng 8080. Khi truy cập qua mạng, dùng HTTPS và đặt Core sau backend tin cậy. `/healthz` kiểm tra tiến trình, `/readyz` kiểm tra DB, `/docs` là Swagger UI và `/openapi.json` là mô tả do FastAPI xuất. [OpenAPI trong repo](../../schemas/openapi.yaml) mô tả thêm cấu trúc phản hồi và lỗi.

| Phạm vi | Header | Cách kiểm tra |
|---|---|---|
| Mọi thao tác `/v1` | `Authorization: Bearer <token>` | Core tra token trong `CLIENT_TOKENS` để lấy `client_id` |
| Thao tác người dùng và admin | `X-End-User-Id: demo-001` | Chuỗi không rỗng, giữ số 0 đầu, không có khoảng trắng ở hai đầu |
| `/v1/admin/*` | Hai header trên | ID phải thuộc `ADMIN_IDS` của chính client |
| SSE và ACK | Chỉ Bearer | Stream và delivery giới hạn theo client |
| Request có body | `Content-Type: application/json` | Gửi JSON trực tiếp, không bọc trong `data` |

Định danh người dùng bằng cặp `(client_id, external_id)`. Core tin vào xác thực của backend gửi header. Dùng một ID ổn định, không lấy tên hiển thị hoặc MSSV làm khóa. Không chuyển tiếp nguyên header định danh từ trình duyệt.

## Đọc kết quả

- `200` trả đối tượng gồm `data` và `meta.trace_id`, trừ stream SSE. Kiểm tra trạng thái từng nguồn nếu gọi deadline hay trạng thái hệ thống.
- `202` báo đã tiếp nhận. Ví dụ đồng bộ lịch có thể còn chờ worker.
- `204` không có body. Không gọi `response.json()` cho trường hợp này.
- Phản hồi lỗi dùng `application/problem+json`. Dựa vào `status` và `code` khi quyết định xử lý. Gửi `trace_id` hoặc header `X-Trace-Id` cho người vận hành, không gửi token hay nội dung tài khoản.

Ví dụ HTTP 401 khi thiếu Bearer

```json
{
  "type": "urn:uth:error:unauthorized",
  "title": "Unauthorized",
  "status": 401,
  "code": "UNAUTHORIZED",
  "detail": "No permission -- see authorization schemes",
  "retryable": false,
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"
}
```

| HTTP | Client nên làm gì? |
|---|---|
| 400, 422 | Kiểm tra JSON, header và định dạng trường. Với lỗi xác minh Portal, yêu cầu người dùng kiểm tra tài khoản |
| 401, 403 | Kiểm tra token của backend hoặc quyền admin. Không yêu cầu nhập lại mật khẩu trường vì token client sai |
| 404, 409 | Đọc lại trạng thái. Xử lý liên kết còn thiếu, revision cũ hoặc attempt đã thay đổi theo `code` |
| 429 | Tạm dừng theo `Retry-After` nếu có. Phân biệt giới hạn của Core và giới hạn nguồn UTH |
| 500, 502, 503, 504 | Lưu trace ID, kiểm tra cấu hình hoặc nguồn. Chỉ thử lại thao tác an toàn khi phù hợp |

Các route dùng `active_user` tính theo cặp client và user, tối đa 10 lượt/60 giây, 50 lượt/giờ, 80 lượt/ngày. Mỗi HTTP request được tính riêng. Ví dụ PATCH nguồn lịch rồi GET trạng thái tốn hai lượt. Xem [quy tắc giới hạn](../components/spam.md). Không tự gửi lại lệnh tạo đơn, phát thông báo hay xóa dữ liệu khi mất phản hồi.
