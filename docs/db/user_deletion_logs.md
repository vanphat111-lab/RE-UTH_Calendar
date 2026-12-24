# user_deletion_logs

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **user_deletion_logs**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `id` | BIGINT | Không | — |
| `subject_ref` | TEXT | Không | — |
| `reason` | TEXT | Không | — |
| `deleted_at` | TIMESTAMPTZ | Không | now |

**Khóa chính** — id identity

**Quan hệ** — Không tham chiếu user trực tiếp.

Độc lập user. Đề xuất pseudonymize subject_ref, xác nhận thời hạn lưu và nhu cầu truy vết trước chuyển đổi.

Xem [quy ước và ERD](index.md).
