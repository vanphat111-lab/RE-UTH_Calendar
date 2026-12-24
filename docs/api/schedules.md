# Lịch ngày và tuần

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Hôm nay, ngày mai và ngày chọn dùng chung lịch ngày. Tuần này và tuần sau dùng chung lịch tuần. days chứa các object date, classes. Giữ thứ tự buổi, fallback từ giờ sang tiết, trạng thái tạm ngưng và thời tiết nếu có. classes rỗng nghĩa là được nghỉ khi nguồn thành công.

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
