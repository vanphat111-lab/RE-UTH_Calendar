# PostgreSQL và 17 bảng nghiệp vụ

[← Mục lục](../README.md) · uthCalendar / Database

PostgreSQL 15+, schema public. Dùng Alembic quản lý DDL. Xem [các revision hiện hành](../../migrations/versions) để đối chiếu kiểu và ràng buộc. now tương ứng NOW(). UUID do ứng dụng cấp khi tạo mới, giữ ID hiện hữu khi chuyển. updated_at do repository cập nhật. Số lần thử và vi phạm không âm. Timestamp lưu theo thời điểm tuyệt đối, tính ngày nghiệp vụ ở Asia/Ho_Chi_Minh.

```mermaid
erDiagram
  USERS ||--o| SCHOOL_ACCOUNTS : owns
  SCHOOL_ACCOUNTS ||--o{ SCHOOL_SESSIONS : stores
  USERS ||--o| USER_PREFERENCES : configures
  USERS ||--o| USER_RETENTION : tracks
  USERS ||--o{ COMPLETED_DEADLINES : marks
  USERS ||--o| CALENDAR_SUBSCRIPTIONS : enables
  USERS o|--o{ BACKGROUND_JOBS : requests
  CALENDAR_SUBSCRIPTIONS ||--o{ CALENDAR_EVENTS : contains
  CALENDAR_SUBSCRIPTIONS ||--o{ CALENDAR_PORTAL_ALIASES : maps
  CALENDAR_SUBSCRIPTIONS ||--o{ CALENDAR_PORTAL_DUPLICATES : resolves
  CALENDAR_SUBSCRIPTIONS ||--o{ CALENDAR_SCAN_COVERAGE : tracks
  CALENDAR_SUBSCRIPTIONS ||--o{ CALENDAR_SCAN_JOBS : schedules
```

Delivery định tuyến theo cặp client và recipient, có cả admin ngoài users. Deletion log và Caldera cleanup sống độc lập sau khi xóa user. Preferences và retention khởi tạo lúc liên kết để tránh tính user bị ban trước đăng ký vào quét tự động. Không lưu toàn bộ lịch hay deadline người dùng vào bảng mới. Calendar events phục vụ đồng bộ.

| Bảng|Nguồn |
|---|---|
| [users](users.md) | users |
| [school_accounts](school_accounts.md) | users |
| [school_sessions](school_sessions.md) | Core tạo mới khi vận hành |
| [user_preferences](user_preferences.md) | users, chỉ hai cờ thông báo |
| [user_retention](user_retention.md) | users |
| [retention_receipts](retention_receipts.md) | ACK lần chặn thứ ba |
| [user_deletion_logs](user_deletion_logs.md) | Core tạo mới khi vận hành |
| [completed_deadlines](completed_deadlines.md) | Core tạo mới khi vận hành |
| [calendar_subscriptions](calendar_subscriptions.md) | ics_subscriptions |
| [calendar_events](calendar_events.md) | ics_events |
| [calendar_portal_aliases](calendar_portal_aliases.md) | ics_portal_aliases |
| [calendar_portal_duplicates](calendar_portal_duplicates.md) | ics_portal_duplicates |
| [calendar_scan_coverage](calendar_scan_coverage.md) | ics_scan_coverage |
| [calendar_scan_jobs](calendar_scan_jobs.md) | ics_scan_jobs |
| [caldera_cleanups](caldera_cleanups.md) | caldera_cleanups |
| [background_jobs](background_jobs.md) | Celery |
| [notification_deliveries](notification_deliveries.md) | Giao tin từ worker |
