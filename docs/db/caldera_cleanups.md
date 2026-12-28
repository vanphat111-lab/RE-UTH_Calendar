# caldera_cleanups

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **caldera_cleanups**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `action` | TEXT | Không | DELETE |
| `requested` | BOOLEAN | Không | false |
| `retry_at` | TIMESTAMPTZ | Không | now |
| `attempts` | INTEGER | Không | 0 |

**Khóa chính** — external_id

**Quan hệ** — Không tham chiếu user trực tiếp.

Không FK cascade. Tiếp tục cleanup đã được người dùng yêu cầu kể cả sau khi xóa user, retry theo retry_at. Không tạo yêu cầu xóa lịch chỉ vì user bị xóa.

Migration 0004 phân biệt PAUSE khi đổi tài khoản và DELETE khi người dùng yêu cầu xóa lịch. PAUSE giữ sự kiện và chỉ tạm dừng các đích đang bật. Phải xử lý hết PAUSE trước khi hạ migration để tránh diễn giải nhầm thành DELETE.

Xem [quy ước và ERD](index.md).
