# Lịch và thời tiết

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Use case ngày và tuần gọi cùng adapter. Portal trả phòng, cơ sở, giờ hoặc tiết, tạm ngưng và liên kết môn khi có.

## Luồng xử lý

Tra dự báo theo cơ sở và giờ học nếu có dữ liệu. Giữ trạng thái ngày nghỉ. Lịch tuần cần bổ sung giờ còn thiếu theo hành vi cũ. Ghi nhận dữ liệu cho Caldera khi bật.

## Điều kiện kiểm thử

Khi lỗi Portal, không gửi nhầm tin nghỉ. Khi thiếu thời tiết, vẫn trả lịch. Nhắc hôm nay có nút mute.
