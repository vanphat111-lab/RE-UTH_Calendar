# uthCalendar · Hồ sơ thiết kế refactor v1

[Workspace](../README.md) · [Quy chuẩn code](development.md) · [Schema](../schemas/README.md)

24/12/2026 · Tài liệu thiết kế, chưa phải bản triển khai.

**Đọc trước** — [Kiến trúc đích](architecture/system.md) · [35 operation](api/index.md) · [SSE](api/sse.md) · [ACK](api/ack.md) · [17 bảng](db/index.md) · [Migration](operations/migration.md) · [Điểm còn mở](operations/sources.md)

Các file trong models ghi cả phương án đã loại. Khi có khác biệt, ưu tiên kiến trúc đích và contract ở api, db, runtime. Mọi TTL, giới hạn concurrency và retry mới là giá trị thử nghiệm.

## Kiến trúc và dependency

- [Kiến trúc đích và phạm vi refactor](architecture/system.md)
- [OOP, SOLID và quy tắc import](architecture/dependencies.md)

## Các mô hình và đánh đổi

- [Monolith truyền thống](models/monolith.md)
- [Kiến trúc phân tầng](models/layered.md)
- [Modular Monolith](models/modular.md)
- [Vertical Slice](models/vertical-slice.md)
- [Ports and Adapters](models/hexagonal.md)
- [Client–Server và API-first](models/client-server.md)
- [Service-Oriented Architecture](models/soa.md)
- [Microservices theo từng nghiệp vụ](models/microservices.md)
- [Web–Queue–Worker và Celery](models/queue-worker.md)
- [Async I/O một process](models/async.md)
- [Điều phối tường minh](models/orchestration.md)
- [Event-Driven Architecture](models/event-driven.md)
- [Transactional Outbox](models/outbox.md)
- [Plugin Architecture](models/plugin.md)
- [SDK-first](models/sdk.md)
- [Serverless](models/serverless.md)

## Thành phần ứng dụng

- [Telegram frontend](components/telegram.md)
- [Backend Core](components/core.md)
- [UTH Integration](components/uth.md)
- [Phiên và cache](components/sessions.md)
- [Chống spam](components/spam.md)
- [Lịch và thời tiết](components/schedule.md)
- [Deadline và tự dọn](components/deadline.md)
- [Caldera Lite](components/calendar.md)
- [Thông báo định kỳ](components/notification.md)
- [Donate và PayOS](components/payment.md)
- [Retention và xóa user](components/retention.md)
- [Quản trị và feedback](components/admin.md)

## REST, SSE và ACK

- [REST v1 và định danh client](api/conventions.md)
- [Danh mục 35 operation v1](api/index.md)
- [Tài khoản trường](api/account.md)
- [Lịch ngày và tuần](api/schedules.md)
- [Deadline Course và THNN](api/deadlines.md)
- [Tùy chọn thông báo](api/notifications.md)
- [Đồng bộ Caldera](api/calendar.md)
- [Donate PayOS](api/donations.md)
- [Góp ý](api/feedback.md)
- [Trạng thái hệ thống](api/system.md)
- [Xác nhận giữ hoặc xóa tài khoản](api/retention.md)
- [Quản trị](api/admin.md)
- [SSE và phục hồi kết nối](api/sse.md)
- [Danh mục payload SSE](api/events.md)
- [ACK và kết quả giao tin](api/ack.md)

## Database

- [users](db/users.md)
- [school_accounts](db/school_accounts.md)
- [school_sessions](db/school_sessions.md)
- [user_preferences](db/user_preferences.md)
- [user_retention](db/user_retention.md)
- [retention_receipts](db/retention_receipts.md)
- [user_deletion_logs](db/user_deletion_logs.md)
- [completed_deadlines](db/completed_deadlines.md)
- [calendar_subscriptions](db/calendar_subscriptions.md)
- [calendar_events](db/calendar_events.md)
- [calendar_portal_aliases](db/calendar_portal_aliases.md)
- [calendar_portal_duplicates](db/calendar_portal_duplicates.md)
- [calendar_scan_coverage](db/calendar_scan_coverage.md)
- [calendar_scan_jobs](db/calendar_scan_jobs.md)
- [caldera_cleanups](db/caldera_cleanups.md)
- [background_jobs](db/background_jobs.md)
- [notification_deliveries](db/notification_deliveries.md)
- [PostgreSQL và 17 bảng đích](db/index.md)

## Runtime và lịch chạy

- [Lịch chạy tập trung](runtime/scheduler.md)
- [Async worker nội bộ và phục hồi](runtime/jobs.md)
- [Từ lịch chạy tới ACK](runtime/delivery-flow.md)

## Vận hành và bàn giao

- [Kế hoạch Backend Core](operations/implementation-plan.md)

- [Công nghệ và triển khai](operations/stack.md)
- [Structured logging và trace xuyên dịch vụ](operations/logging.md)
- [Migration, cutover và rollback](operations/migration.md)
- [Tiêu chí nghiệm thu và bàn giao](operations/tests.md)
- [Nguồn đối chiếu và điểm cần chốt](operations/sources.md)
- [Đề xuất kỹ thuật cần duyệt](operations/proposals.md)
