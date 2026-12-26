# Lịch ngày và tuần

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Gửi Bearer của client và X-End-User-Id đã liên kết tài khoản trường. Query `date` bắt buộc có dạng `YYYY-MM-DD`. Ngày không hợp lệ trả 422. Tài khoản chưa liên kết hoặc đổi trong lúc đọc trả 409.

Tuần gồm đủ bảy ngày từ thứ Hai tới Chủ nhật, kể cả khi qua năm mới. Core giữ thứ tự lớp trong từng ngày. Nếu thiếu giờ, client hiển thị tiết học. Lớp tạm ngưng vẫn có trong danh sách với `suspended=true`. Chỉ coi `classes=[]` là ngày nghỉ khi HTTP 200. Lỗi Portal trả mã lỗi riêng.

Lịch ngày ghép dự báo theo cơ sở và giờ bắt đầu. Core tải dự báo hai ngày khi cần, lưu theo cơ sở trong một giờ và thử lại sau 60 giây nếu không có dữ liệu. Thiếu `WEATHER_API_KEY`, thiếu dự báo hoặc đọc lịch tuần thì `weather=null`.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/schedules/day` | date | 200 date, classes[] |
| GET | `/v1/schedules/week` | date thuộc tuần | 200 start_date, end_date, days[] |

## Ví dụ trường data

```json
{
  "date": "2026-12-24",
  "classes": [
    {
      "subject": "Cơ sở dữ liệu",
      "campus": "CS1",
      "room": "A101",
      "start_time": "07:00",
      "end_time": "09:30",
      "start_period": 1,
      "end_period": 3,
      "suspended": false,
      "course_url": null,
      "weather": {
        "temperature": 28,
        "description": "Có mây",
        "icon": "☁️"
      }
    }
  ]
}
```
