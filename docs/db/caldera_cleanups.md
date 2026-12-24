# caldera_cleanups

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **caldera_cleanups**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `requested` | BOOLEAN | Không | false |
| `retry_at` | TIMESTAMPTZ | Không | now |
| `attempts` | INTEGER | Không | 0 |

**Khóa chính** — external_id

**Quan hệ** — Không tham chiếu user trực tiếp.

Không FK cascade. Tiếp tục cleanup đã được người dùng yêu cầu kể cả sau khi xóa user, retry theo retry_at. Không tạo yêu cầu xóa lịch chỉ vì user bị xóa.

Xem [quy ước và ERD](index.md).
