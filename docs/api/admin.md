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

## Quản trị retention từ C12

Bốn API dưới /v1/admin/retention yêu cầu đúng cặp client và ID quản trị trong ADMIN_IDS. Chỉ xử lý tài khoản đã liên kết thuộc client đó. GET stats trả total, due, awaiting_delivery, awaiting_confirmation, expired, blocked và failed. Hai chỉ số cuối có thể trùng với nhóm đang chờ giao.

Ba POST không cần body. request-all cấp UUID mới cho từng yêu cầu ngay trong giao dịch nhận lệnh. Worker chỉ đưa yêu cầu của đợt còn hiệu lực vào hàng đợi SSE. cleanup dọn người đã hết hạn. maintenance dọn trước rồi tạo yêu cầu cho người đủ 30 ngày chưa có yêu cầu. Sau khi hoàn thành, admin.report đếm người được dọn và các tin đã xếp hàng. Kết quả gửi tới nền tảng được ghi riêng qua ACK.
