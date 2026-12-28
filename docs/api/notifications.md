# Tùy chọn thông báo

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

PATCH chỉ thay trường được gửi. Hai cờ độc lập với đồng bộ lịch. So ngày mute theo giờ Việt Nam. Nhắc ngày mai lúc 19h vẫn hoạt động.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/notifications/settings` | Đọc cấu hình | 200 schedule_enabled, deadline_enabled, schedule_muted_date |
| PATCH | `/v1/notifications/settings` | Các cờ cần đổi | 200 cấu hình mới |
| PUT | `/v1/notifications/schedules/mute` | date hôm nay | 204 |

## Ví dụ trường data

```json
{
  "schedule_enabled": true,
  "deadline_enabled": true,
  "schedule_muted_date": null
}
```

Cả ba API yêu cầu Bearer và X-End-User-Id. Tài khoản chưa liên kết trả 409 ACCOUNT_NOT_LINKED. PATCH nhận ít nhất một cờ boolean, từ chối null, số, chuỗi và trường lạ với 422. PUT nhận {"date":"YYYY-MM-DD"} đúng ngày hiện tại ở Asia/Ho_Chi_Minh. Lặp lại cùng ngày vẫn trả 204. Ngày đã lưu có thể thuộc quá khứ và chỉ có hiệu lực khi trùng ngày học.
