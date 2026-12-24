# Trạng thái hệ thống

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Core kiểm tra Portal, Course, THNN và DB. Telegram tự đo độ trễ Bot API. Bỏ chỉ số Redis khi bỏ Redis. Giữ lỗi độc lập cho từng nguồn.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/system/status` | Kiểm tra kết nối | 200 trạng thái và latency_ms từng nguồn |

## Ví dụ trường data

```json
{
  "portal": {
    "status": "AVAILABLE",
    "latency_ms": 452
  },
  "course": {
    "status": "AVAILABLE",
    "latency_ms": 214
  },
  "thnn": {
    "status": "AVAILABLE",
    "latency_ms": 305
  },
  "database": {
    "status": "AVAILABLE",
    "latency_ms": 3
  }
}
```
