# user_deletion_logs

[← Mục lục](../README.md) · uthCalendar / Database

Core tạo dữ liệu mới khi vận hành. Bảng này nằm ngoài [phạm vi chuyển dữ liệu](../operations/migration.md).

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `id` | BIGINT | Không | — |
| `subject_ref` | TEXT | Không | — |
| `reason` | TEXT | Không | — |
| `deleted_at` | TIMESTAMPTZ | Không | now |

**Khóa chính** — id identity

**Quan hệ** — Không tham chiếu user trực tiếp.

Độc lập user. Core ghi subject_ref bằng ID nội bộ khi xóa user.

Xem [quy ước và ERD](index.md).
