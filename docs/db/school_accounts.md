# school_accounts

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **users**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `user_id` | BIGINT | Không | — |
| `username_encrypted` | BYTEA | Không | — |
| `password_encrypted` | BYTEA | Không | — |
| `created_at` | TIMESTAMPTZ | Không | now |
| `updated_at` | TIMESTAMPTZ | Không | now |

**Khóa chính** — user_id

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

Một liên kết trường. Giữ ciphertext và khóa tương thích. Xóa session cũ khi cập nhật credentials.

Xem [quy ước và ERD](index.md).
