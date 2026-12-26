# Trạng thái hệ thống

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Gửi Bearer của client và X-End-User-Id. Core kiểm tra song song bốn nguồn, giới hạn ba giây mỗi nguồn và dùng lại kết quả trong 15 giây trên từng tiến trình. Endpoint xác thực header độc lập với PostgreSQL để vẫn trả HTTP 200 kèm `database.status=UNAVAILABLE` khi DB mất kết nối.

`AVAILABLE` cho biết nguồn phản hồi phép kiểm tra kết nối. Portal có thể trả 401 vì phép kiểm tra không gửi phiên người dùng. Course và THNN cần trả 200 tại trang đăng nhập. Nếu gặp challenge qua header `cf-mitigated`, lỗi kết nối hoặc hết thời gian, nguồn đó trả `UNAVAILABLE`. Đăng nhập và đọc dữ liệu tài khoản cần được kiểm tra riêng.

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
