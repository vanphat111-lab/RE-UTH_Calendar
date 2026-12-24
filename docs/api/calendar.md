# Đồng bộ Caldera

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Hai công tắc portal và deadline. Menu cũ có google, microsoft, apple. Cần xác minh provider thực sự được Caldera Lite đang chạy hỗ trợ. Giữ luồng chọn tài khoản rồi chọn lịch, xác nhận xóa và trạng thái cleanup. Không tạo feed ICS.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/calendar` | Trạng thái | 200 sources, connected, delete_pending, last_synced_at |
| PATCH | `/v1/calendar/sources` | portal và/hoặc deadline boolean | 200 sources |
| POST | `/v1/calendar/connect/{provider}` | Bắt đầu kết nối theo provider | 200 URL cấp quyền hoặc trạng thái liên kết |
| GET | `/v1/calendar/accounts` | Tài khoản đã kết nối | 200 accounts[] |
| GET | `/v1/calendar/accounts/{id}/calendars` | ID tài khoản | 200 calendars[] |
| PUT | `/v1/calendar/destinations/{id}` | ID tài khoản và body calendar_id | 204 |
| POST | `/v1/calendar/sync` | Đồng bộ nguồn đang bật | 202 ACCEPTED |
| DELETE | `/v1/calendar` | Xóa sự kiện và ngắt kết nối | 202 delete_pending |
| GET | `/v1/calendar/cleanup` | Đọc tiến độ dọn | 200 trạng thái |

## Ví dụ trường data

```json
{
  "sources": {
    "portal": true,
    "deadline": true
  },
  "connected": true,
  "delete_pending": false,
  "last_synced_at": null
}
```

DELETE /v1/calendar cần xác nhận rõ phạm vi xóa cả sự kiện đồng bộ trên lịch đích cũ. Đây là thao tác riêng, độc lập với xóa user. Xem [Caldera Lite](../components/calendar.md).
