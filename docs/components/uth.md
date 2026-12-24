# UTH Integration

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Gộp trong Core. Tách portal, course, thnn, sessions, transport, models và exceptions. Không phụ thuộc Telegram, ORM nghiệp vụ hay Caldera.

## Luồng xử lý

Tái sử dụng kết nối, cô lập phiên từng tài khoản. Gộp request đang chạy theo users.id, account, nguồn, phạm vi và tham số. Giới hạn hàng đợi, tốc độ và concurrency. Ưu tiên tương tác nhưng vẫn cấp lượt nền.

## Điều kiện kiểm thử

Timeout và 429 phải giảm tải, tôn trọng Retry-After. Proxy chỉ là cấu hình đường truyền. Không xoay IP để vượt giới hạn. Không coi dữ liệu lỗi là danh sách trống.
