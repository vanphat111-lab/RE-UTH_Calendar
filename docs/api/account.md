# Tài khoản trường

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Một liên kết trường cho mỗi user. Kiểm tra thông tin trước khi thay. Đổi tài khoản phải vô hiệu phiên cũ. Không trả mật khẩu, cookie hay token. Chưa đăng ký là registered=false.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/account` | Trạng thái đăng ký | 200 registered, updated_at |
| PUT | `/v1/account` | username, password | 200 registered, updated_at |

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
