# school_sessions

[← Mục lục](../README.md) · uthCalendar / Database

Core tạo dữ liệu mới khi vận hành. Bảng này nằm ngoài [phạm vi chuyển dữ liệu](../operations/migration.md).

| Cột                 | Kiểu        | Cho NULL | Mặc định |
| ------------------- | ----------- | -------- | -------- |
| `user_id`           | BIGINT      | Không    | —        |
| `provider`          | TEXT        | Không    | —        |
| `session_encrypted` | BYTEA       | Không    | —        |
| `issued_at`         | TIMESTAMPTZ | Có       | —        |
| `expires_at`        | TIMESTAMPTZ | Có       | —        |
| `created_at`        | TIMESTAMPTZ | Không    | now      |
| `updated_at`        | TIMESTAMPTZ | Không    | now      |

**Khóa chính** — user_id, provider

**Quan hệ** — user_id → school_accounts.user_id, ON DELETE CASCADE.

FK user_id tới school_accounts. Ưu tiên Portal UTH App. Hạn null nghĩa là chưa biết, vẫn kiểm tra thu hồi. Index expires_at khác null.

Xem [quy ước và ERD](index.md).
