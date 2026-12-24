# Phiên và cache

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Portal App lưu mã hóa trong DB, RAM là cache. Course và THNN chỉ dùng TTL cache ngắn, gợi ý 7200 giây hoặc ngắn hơn theo hạn nguồn.

## Luồng xử lý

Khi restart nạp phiên Portal còn hiệu lực. Khóa theo tài khoản khi cập nhật. Xóa cache khi thay tài khoản, phiên bị thu hồi hoặc user bị xóa. Tách cache thời tiết và trạng thái hội thoại.

## Điều kiện kiểm thử

Kiểm thử hai user đồng thời, restart và revoke. Không kéo dài phiên ngoài quyền được cấp.

## Triển khai C04

Bootstrap tạo Sessions khi ENCRYPTION_KEY được cấu hình. Dữ liệu cũ dùng Fernet dạng chuỗi UTF-8. Chuyển nguyên byte của ciphertext vào BYTEA và giữ nguyên khóa. Không dùng khóa mới để đọc bản ghi cũ. Thử nghiệm tương thích dùng dữ liệu giả.

- get(user_id, provider) dùng users.id và Provider.PORTAL, COURSE hoặc THNN. Chỉ một login đang chạy cho mỗi cặp. Hủy một caller không hủy các caller còn chờ. Core giới hạn số phiên RAM và số nhóm đang xử lý bằng UTH_CACHE_SIZE, mặc định 1024.
- Mỗi lần get đối chiếu school_accounts.updated_at. C05 cần cập nhật mốc này và xóa school_sessions trong cùng transaction khi thay credentials. Gọi clear_user khi ngắt liên kết. Login ngoài transaction, sau đó kiểm tra lại revision dưới khóa dòng. Không lưu kết quả cho tài khoản đã đổi hoặc bị xóa.
- Portal dùng provider 'portal'. Khi chuyển từ Redis portal-mobile, chỉ nhập token còn hạn với expires_at không vượt exp. Core đọc lại theo nhu cầu sau restart. Token không rõ hạn cần xác thực lại. Moodle giữ cookie và sesskey trong RAM tối đa 7200 giây và rút ngắn theo hạn cookie.
- Nếu nguồn báo phiên hết hiệu lực, gọi refresh(user_id, rejected_session) một lần. Khi nhận 401 muộn, so khớp phiên trước khi thu hồi, kể cả sau khi cache đã loại phiên. Khi logout dùng revoke(user_id, provider).
