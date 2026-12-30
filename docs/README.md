# Tài liệu UTH Calendar

[Trang chủ](../README.md) · [Đóng góp](../CONTRIBUTING.md) · [Schema](../schemas/README.md)

## Tích hợp API

1. [Gọi Core bằng Bash và Python](api/quickstart.md) và [xác thực, giới hạn, lỗi](api/conventions.md).
2. [Danh mục 35 thao tác REST và SSE](api/index.md) cùng [kiểu dữ liệu và quan hệ giữa các ID](api/data.md).
3. [Nhận sự kiện](api/sse.md), [các loại payload](api/events.md), [gửi ACK](api/ack.md) và [sơ đồ giao tin](runtime/delivery-flow.md).

## Phát triển và vận hành

| Chủ đề | Tài liệu |
|---|---|
| Mã nguồn | [Kiến trúc](architecture/system.md) · [Quy tắc import](architecture/dependencies.md) · [Phát triển và kiểm thử](development.md) |
| Dữ liệu | [ERD và từng bảng PostgreSQL](db/index.md) · [Alembic](../migrations/versions) |
| Triển khai | [Docker Compose và cấu hình](operations/deployment.md) · [Chuyển dữ liệu cũ](operations/migration.md) · [Log và chẩn đoán](operations/logging.md) |
| Xử lý nền | [Worker và phục hồi](runtime/jobs.md) · [Lịch chạy](runtime/scheduler.md) |

## Thành phần

- [Core](components/core.md) · [Telegram](components/telegram.md) · [Quản trị và góp ý](components/admin.md)
- [Kết nối UTH](components/uth.md) · [Phiên](components/sessions.md) · [Giới hạn yêu cầu](components/spam.md)
- [Lịch học](components/schedule.md) · [Deadline](components/deadline.md) · [Caldera Lite](components/calendar.md)
- [Thông báo](components/notification.md) · [Giữ và xóa tài khoản](components/retention.md) · [payOS](components/payment.md)
