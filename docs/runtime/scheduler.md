# Lịch chạy tập trung

[← Mục lục](../README.md) · uthCalendar / Runtime và lịch chạy

Một APScheduler trong Core, timezone Asia/Ho_Chi_Minh. Giữ mốc cũ trừ mục đánh dấu đề xuất. C08 dùng APScheduler 3.11.4 trong lifespan. Cron đánh thức bộ lập lịch mỗi phút và một lần khi khởi động. Bảng bên dưới là kế hoạch toàn Core. C09 dọn delivery hết hạn, C10 thêm nhắc lịch và deadline.

- Khi khởi động, Core kiểm tra mốc 03:00 gần nhất, kể cả mốc hôm trước nếu bây giờ chưa tới 03:00. Cùng một ngày chỉ tạo một job dọn. Các ngày cũ hơn không cần chạy bù vì lượt dọn xử lý mọi dấu đã hết hạn tại lúc chạy.
- Nếu có WEATHER_API_KEY, mỗi lần khởi động tạo một lượt mới cho ba cơ sở do RAM trống. Từ 04:00 đến 22:00 tạo một job mỗi cơ sở vào đầu giờ. Không phát lại tất cả các giờ đã bỏ lỡ. Job đã ghi DB vẫn được xử lý. Khi mất DB, cron thử ghi lại ở phút tiếp theo.
- C10 chạy theo [quy tắc thông báo](../components/notification.md). Nếu khởi động muộn, Core chỉ tạo job nhắc trong 15 phút đầu kể từ mốc. Các job đã ghi DB được xử lý đến hạn tin.
- C12 kiểm tra mốc 06:00 gần nhất khi khởi động. Mỗi client có khóa job riêng cho từng ngày và từng mốc dọn 5 phút. Worker có thể xử lý muộn khi đang bận, nút hết hiệu lực ngay tại expires_at.

| Giờ địa phương|Việc |
|---|---|
| 05:00, 12:00, 17:00 | Lịch hôm nay, kiểm tra mute |
| 19:00 hằng ngày | Lịch ngày mai |
| 19:00 thứ Hai | Course và THNN, mặc định 7 ngày |
| 04:00–22:00 đầu giờ | Cập nhật thời tiết khi bật, thêm lượt lúc khởi động |
| 06:00 | Retention maintenance |
| Mỗi 5 phút | Dọn yêu cầu retention đã giao và quá hạn, dọn biên nhận cũ |
| Mỗi 60 giây | Kiểm tra quét nguồn và maintenance Caldera khi cấu hình |
| 21:00–23:00 | Cửa sổ quét Portal tự động |
| 23:00–00:45 và 13:30–16:00 | Cửa sổ Course và THNN |
| 01:00–04:00 | Tạm dừng quét nguồn calendar kể cả yêu cầu thủ công |
| 03:00 | Dọn dấu hoàn thành hết hạn |
| Theo run_at hoặc next_attempt_at | Kiểm tra PayOS, retry job và giao tin |

Quét Portal nhìn trước 30 ngày từ hôm sau. Deadline gần 14 ngày, đầy đủ 90 ngày theo nhóm quét cũ. Giữ kiểm tra coverage và độ mới, giới hạn gốc 4 scan mỗi tick và lease 4 phút. Tick mỗi phút không có nghĩa gọi trường cho mọi user mỗi phút. Chống chạy chồng theo khóa người dùng, nguồn và khung giờ. Job đến hạn được quét ở khung tiếp theo. Yêu cầu thủ công chờ qua giờ bảo trì.
