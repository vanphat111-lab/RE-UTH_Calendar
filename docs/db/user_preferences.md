# user_preferences

[← Mục lục](../README.md) · uthCalendar / Database

Khi chuyển dữ liệu, Core giữ hai cờ thông báo từ users và để trống ngày mute.

| Cột                      | Kiểu        | Cho NULL | Mặc định |
| ------------------------ | ----------- | -------- | -------- |
| `user_id`                | BIGINT      | Không    | —        |
| `schedule_notifications` | BOOLEAN     | Không    | true     |
| `deadline_notifications` | BOOLEAN     | Không    | true     |
| `schedule_muted_date`    | DATE        | Có       | —        |
| `updated_at`             | TIMESTAMPTZ | Không    | now      |

**Khóa chính** — user_id

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

Khởi tạo cùng đăng ký. Mute chỉ so với hôm nay theo múi giờ trường.

Xem [quy ước và ERD](index.md).
