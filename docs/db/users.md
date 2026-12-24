# users

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **users**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `id` | BIGINT | Không | — |
| `client_id` | TEXT | Không | — |
| `external_id` | TEXT | Không | — |
| `banned_until` | TIMESTAMPTZ | Có | — |
| `ban_reason` | TEXT | Có | — |
| `spam_violations` | INTEGER | Không | 0 |
| `spam_windows` | JSONB | Không | {} |
| `last_violation_at` | TIMESTAMPTZ | Có | — |
| `created_at` | TIMESTAMPTZ | Không | now |
| `updated_at` | TIMESTAMPTZ | Không | now |

**Khóa chính** — id identity, UNIQUE(client_id, external_id)

**Quan hệ** — Không tham chiếu user trực tiếp.

Cho phép tồn tại trước đăng ký. Chỉ quét và tính retention cho user đủ điều kiện đã liên kết. Không dùng external_id làm khóa toàn cục.

Xem [quy ước và ERD](index.md).

Đổi MSSV tạo users.id mới theo [quy tắc tài khoản](../api/account.md). Không tái sử dụng ID cũ.

Revision 0002 lưu mỗi cửa sổ minute, hour, day dưới dạng [số lượt, thời điểm hết hạn Unix tính bằng microsecond]. Cập nhật dưới khóa dòng cùng ban và số vi phạm.
