# Tài khoản trường

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Một liên kết trường cho mỗi user. Kiểm tra thông tin trước khi thay. Đổi tài khoản phải vô hiệu phiên cũ. Không trả mật khẩu, cookie hay token. Chưa đăng ký là registered=false.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/account` | Trạng thái đăng ký | 200 registered, updated_at |
| PUT | `/v1/account` | username, password | 200 registered, updated_at |
| DELETE | `/v1/account` | X-Account-Revision | 204 |

## Ví dụ trường data

```json
{
  "registered": true,
  "updated_at": "2026-12-24T08:00:00+07:00"
}
```

## Đổi MSSV

Mỗi user chỉ liên kết một MSSV tại một thời điểm. Nhiều user được dùng cùng MSSV. Mỗi user có dữ liệu, phiên, cache và job riêng. Không đặt UNIQUE trên MSSV và không gộp request giữa các user.

Xác minh thông tin mới trước. Nếu sai, giữ nguyên user cũ. Đổi MSSV thành công thì xóa user cũ và tạo user mới với cùng cặp client_id, external_id và users.id mới trong một transaction. Cùng MSSV chỉ cập nhật thông tin đăng nhập và vô hiệu phiên cũ.

Dấu hoàn thành, sự kiện, subscription, lịch đích, job, thông báo, cache và HTTP request thuộc phạm vi từng user. Bot không chuyển hay gộp chúng giữa hai user. Dọn dữ liệu nội bộ theo [quy trình xóa](../components/retention.md). Người dùng tự quản sự kiện đã ghi trên lịch đích. Chỉ gọi chức năng xóa sự kiện khi người dùng yêu cầu rõ qua [Calendar](calendar.md).

## Xác thực và thay đổi liên kết

Cả ba thao tác yêu cầu Authorization Bearer của client và X-End-User-Id dạng chuỗi. Core giữ nguyên số 0 đầu ID, áp dụng hạn mức cho từng cặp client và user. Chưa liên kết thì GET trả registered=false và updated_at=null. GET không kiểm tra phiên tại trường.

PUT nhận JSON có đúng hai trường username và password không rỗng. MSSV không chứa khoảng trắng. Core so sánh MSSV không phân biệt hoa thường. Mỗi PUT thành công lưu credentials và phiên Portal mã hóa trong cùng giao dịch. Cập nhật cùng MSSV giữ ID, tùy chọn, retention và dấu hoàn thành. Đổi MSSV giữ trạng thái chống spam, tạo lại tùy chọn và retention mặc định. Khi giao dịch thất bại, liên kết cũ vẫn còn.

| HTTP | Code | Cách xử lý |
|---|---|---|
| 401 | UNAUTHORIZED | Kiểm tra Bearer của client |
| 409 | ACCOUNT_CHANGED | Đọc lại trạng thái trước khi quyết định gửi lại |
| 409 | CALENDAR_LINKED | Cần cấu hình Caldera để tạm dừng lịch cũ khi đổi MSSV |
| 422 | VALIDATION_ERROR, INVALID_CREDENTIALS | Kiểm tra payload hoặc thông tin trường |
| 422 | OTP_REQUIRED, VERIFICATION_REQUIRED | Cần xác minh tại trường. Core chưa có giao diện xác minh |
| 429 | RATE_LIMITED, UTH_RATE_LIMITED | Chờ theo Retry-After |
| 502 | UTH_ACCESS_DENIED, INVALID_PORTAL_RESPONSE, INVALID_PORTAL_TOKEN, UTH_HTTP_ERROR | Kiểm tra tích hợp Portal |
| 503 | UTH_NOT_CONFIGURED, UTH_UNAVAILABLE | Kiểm tra khóa mã hóa hoặc tình trạng nguồn |
| 504 | UTH_TIMEOUT | Portal quá thời gian chờ |

DELETE /v1/account chỉ gọi sau xác nhận. Gửi X-Account-Revision bằng updated_at từ GET gần nhất. Core trả 409 nếu liên kết đã thay đổi hoặc không tồn tại. Khi thành công trả 204, xóa dữ liệu người dùng và xếp yêu cầu tạm dừng Calendar. Xóa sự kiện đồng bộ trên lịch đích là thao tác riêng trước khi xóa user.
