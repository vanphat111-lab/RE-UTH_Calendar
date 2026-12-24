# Lịch chạy tập trung

[← Mục lục](../README.md) · uthCalendar / Runtime và lịch chạy

Một APScheduler trong Core, timezone Asia/Ho_Chi_Minh. Giữ mốc cũ trừ mục đánh dấu đề xuất. Chốt phiên bản APScheduler trước khi viết lifespan.

| Giờ địa phương|Việc |
|---|---|
| 05:00, 12:00, 17:00 | Lịch hôm nay, kiểm tra mute |
| 19:00 hằng ngày | Lịch ngày mai |
| 19:00 thứ Hai | Course và THNN, mặc định 7 ngày |
| 04:00–22:00 đầu giờ | Cập nhật thời tiết khi bật, thêm lượt lúc khởi động |
| 06:00 | Retention maintenance |
| Mỗi 60 giây | Kiểm tra quét nguồn và maintenance Caldera khi cấu hình |
| 21:00–23:00 | Cửa sổ quét Portal tự động |
| 23:00–00:45 và 13:30–16:00 | Cửa sổ Course và THNN |
| 01:00–04:00 | Tạm dừng quét nguồn calendar kể cả yêu cầu thủ công |
| 03:00 đề xuất | Dọn dấu hoàn thành hết hạn |
| Theo run_at hoặc next_attempt_at | Kiểm tra PayOS, retry job và giao tin |

Quét Portal nhìn trước 30 ngày từ hôm sau. Deadline gần 14 ngày, đầy đủ 90 ngày theo nhóm quét cũ. Giữ kiểm tra coverage và độ mới, giới hạn gốc 4 scan mỗi tick và lease 4 phút. Tick mỗi phút không có nghĩa gọi trường cho mọi user mỗi phút. Chống chạy chồng theo khóa người dùng, nguồn và khung giờ. Cần chốt chính sách chạy bù sau downtime, tránh gửi tin quá giờ.
