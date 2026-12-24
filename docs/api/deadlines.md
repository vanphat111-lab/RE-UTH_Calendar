# Deadline Course và THNN

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Mặc định 7 ngày, days nguyên dương. Mỗi nguồn có status, items hoặc error. Một nguồn lỗi vẫn trả kết quả nguồn kia. PATCH chỉ thay đánh dấu cá nhân. Core xác định hạn từ dữ liệu quan sát được và áp dụng fallback nếu thiếu.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/deadlines` | start_date và days tùy chọn | 200 course, thnn |
| PATCH | `/v1/deadlines/{source}/{id}` | completed boolean | 200 completed |

## Ví dụ trường data

```json
{
  "course": {
    "status": "SUCCESS",
    "items": [
      {
        "id": "12345",
        "title": "Bài tập",
        "course_name": "Lập trình mạng",
        "due_at": "2026-12-27T23:59:00+07:00",
        "completed": false,
        "url": null
      }
    ]
  },
  "thnn": {
    "status": "ERROR",
    "error": {
      "code": "THNN_UNAVAILABLE"
    }
  }
}
```
