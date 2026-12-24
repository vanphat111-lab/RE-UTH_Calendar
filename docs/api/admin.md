# Quản trị

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Kiểm tra quyền tại Core theo cặp client và user. Frontend giữ preview, test, confirm và cancel broadcast. Core tạo job sau confirm. Báo cáo qua admin.report. Không thêm API phân quyền hoặc liệt kê job.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/admin/stats` | Tổng quan | 200 thống kê |
| POST | `/v1/admin/broadcasts` | content đã xác nhận | 202 job_id |
| POST | `/v1/admin/scans/portal` | Quét Portal | 202 job_id |
| POST | `/v1/admin/scans/deadlines` | Quét Course và THNN | 202 job_id |
| POST | `/v1/admin/weather/refresh` | Cập nhật thời tiết | 202 job_id |
| GET | `/v1/admin/retention/stats` | Thống kê retention | 200 thống kê |
| POST | `/v1/admin/retention/request-all` | Yêu cầu tất cả xác nhận | 202 job_id |
| POST | `/v1/admin/retention/cleanup` | Dọn người dùng quá hạn | 202 job_id |
| POST | `/v1/admin/retention/maintenance` | Chạy bảo trì | 202 job_id |

## Ví dụ trường data

```json
{
  "status": "ACCEPTED",
  "job_id": "48fb9fa5-0127-4e7f-a621-565ae49ab463"
}
```

Mỗi lần request-all mới tạo đợt mới. Khi áp dụng cho từng user, thay yêu cầu cũ và tính lại 48 giờ từ lúc giao thành công tin mới nhất. Resume cùng đợt không tạo lại yêu cầu.
