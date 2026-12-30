# Thông báo định kỳ

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Core quyết định người nhận, thời gian, mute và hạn. Telegram render rồi trả kết quả. Đồng bộ Caldera độc lập với cờ Telegram.

## Luồng xử lý

Tạo một delivery cho mỗi người và lượt. Khóa ví dụ schedule:123:2026-12-24:05:00. Deadline gom hai nguồn vào một đợt mỗi tuần. Ghi DB rồi đánh thức SSE. Không tạo thêm job giao tin song song.

## Điều kiện kiểm thử

Kiểm tra lại mute và điều kiện người nhận trước gửi. Tắt Telegram vẫn cho phép quét calendar. Khi frontend chết, không bỏ mất việc còn hạn.

## Mốc gửi và thời hạn

- Theo giờ Việt Nam, 05h, 12h và 17h nhắc hôm nay. 19h nhắc ngày mai, không có nút mute. Riêng 19h thứ Hai, Course và THNN dùng chung một delivery cho 7 ngày tính từ mốc này.
- Core có thể lập job trong 15 phút đầu sau mốc. Mỗi user, nguồn và mốc có một khóa duy nhất. Khởi động lại trong cửa sổ này không tạo trùng. Tin 05h, 12h, 17h lần lượt hết hạn lúc 12h, 17h, 19h. Tin 19h hết hạn lúc 00h hôm sau.
- Cần JOBS_ENABLED, ENCRYPTION_KEY, client có token, user đã liên kết và không bị ban. Kiểm tra cờ và ngày mute khi lập job, trước khi gọi trường, khi ghi delivery và khi cấp từng lượt SSE. Khi bật lại, tin còn hạn đã lưu có thể được phát tiếp. Tin đã phát ra ngoài không thể thu hồi.
- Worker lấy dữ liệu mới từ trường, lưu payload cho SSE và retry giao tin. Ngày nghỉ hoặc nguồn thành công nhưng trống có danh sách rỗng. Nguồn lỗi không phát tin thành công. Timeout hoặc dịch vụ tạm thời không khả dụng được thử lại trong giới hạn 3 lượt của worker. Hai Moodle chạy song song. Nếu chỉ một nguồn lỗi, giao ngay phần còn lại kèm trạng thái lỗi.
