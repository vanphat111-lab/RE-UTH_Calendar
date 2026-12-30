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

## Thống kê và lệnh C14

Bearer xác định client, X-End-User-Id xác định quản trị viên trong ADMIN_IDS của client đó. Admin có thể chưa có dòng trong users. Core trả 403 nếu sai quyền và kiểm tra lại quyền khi worker nhận lệnh.

GET stats trả total (tất cả người dùng của client), registered (đã liên kết UTH), schedule_enabled và deadline_enabled (đã liên kết và bật từng loại thông báo), retention_pending (có yêu cầu xác nhận). Nhật ký xóa chưa lưu client nên API bỏ chỉ số xóa trong 30 ngày để tránh trộn dữ liệu.

POST broadcasts nhận `{"content":"Thông báo nghỉ học"}`. Nội dung phải có ký tự khác khoảng trắng. Mỗi POST đã xác nhận tạo một đợt riêng cho toàn bộ users của client khi worker chạy. Ba POST còn lại không cần body. Thiếu ENCRYPTION_KEY khi quét hoặc WEATHER_API_KEY khi cập nhật thời tiết trả 503.

Worker gửi admin.report qua SSE cho admin đã yêu cầu. Dùng job_id để đối chiếu với phản hồi 202.

| operation | Đơn vị đếm trong báo cáo |
|---|---|
| admin.broadcast | Tin đã xếp hàng theo người nhận. Theo dõi kết quả gửi qua ACK |
| admin.scans.portal | Tác vụ nhắc lịch hôm nay, bỏ qua người đã mute hôm nay |
| admin.scans.deadlines | Tác vụ nhắc deadline 7 ngày, Course và THNN chung một tác vụ mỗi người |
| admin.weather.refresh | Cơ sở đã lấy được dự báo mới hoặc gặp lỗi |

Các lệnh quét áp dụng bộ lọc thông báo C10 theo client. Báo cáo đếm số tác vụ đã tạo trước khi worker gọi UTH. Dữ liệu lấy qua luồng gốc nên Calendar có thể cập nhật. Thời tiết trả COMPLETED, PARTIAL hoặc FAILED tùy số cơ sở thành công.
