# Thông báo định kỳ

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Core quyết định người nhận, thời gian, mute và hạn. Telegram render rồi trả kết quả. Đồng bộ Caldera độc lập với cờ Telegram.

## Luồng xử lý

Tạo một delivery cho mỗi người và lượt. Khóa ví dụ schedule:123:2026-12-24:05:00. Deadline tách theo nguồn và tuần. Ghi DB rồi đánh thức SSE. Không tạo thêm job giao tin song song.

## Điều kiện kiểm thử

Kiểm tra lại mute và điều kiện người nhận trước gửi. Tắt Telegram vẫn cho phép quét calendar. Khi frontend chết, không bỏ mất việc còn hạn.
