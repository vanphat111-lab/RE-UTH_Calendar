# completed_deadlines

[← Mục lục](../README.md) · uthCalendar / Database

Core tạo dữ liệu mới khi vận hành. Bảng này nằm ngoài [phạm vi chuyển dữ liệu](../operations/migration.md).

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `user_id` | BIGINT | Không | — |
| `source` | TEXT | Không | — |
| `external_id` | TEXT | Không | — |
| `due_at` | TIMESTAMPTZ | Có | — |
| `completed_at` | TIMESTAMPTZ | Không | now |
| `expires_at` | TIMESTAMPTZ | Không | — |

**Khóa chính** — user_id, source, external_id

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

source thuộc course hoặc thnn. Index expires_at.

Xem [quy ước và ERD](index.md).
