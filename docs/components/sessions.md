# Phiên và cache

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Portal App lưu mã hóa trong DB, RAM là cache. Course và THNN chỉ dùng TTL cache ngắn, gợi ý 7200 giây hoặc ngắn hơn theo hạn nguồn.

## Luồng xử lý

Khi restart nạp phiên Portal còn hiệu lực. Khóa theo tài khoản khi cập nhật. Xóa cache khi thay tài khoản, phiên bị thu hồi hoặc user bị xóa. Tách cache thời tiết và trạng thái hội thoại.

## Điều kiện kiểm thử

Kiểm thử hai user đồng thời, restart và revoke. Không kéo dài phiên ngoài quyền được cấp.
