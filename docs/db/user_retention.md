# user_retention

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **users**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `user_id` | BIGINT | Không | — |
| `last_confirmed_at` | TIMESTAMPTZ | Không | now |
| `request_id` | UUID | Có | — |
| `delivered_at` | TIMESTAMPTZ | Có | — |
| `expires_at` | TIMESTAMPTZ | Có | — |
| `requested_at` | TIMESTAMPTZ | Có | — |

**Khóa chính** — user_id

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

request_id và requested_at cùng có hoặc cùng null. delivered_at và expires_at cùng null khi chưa giao, chỉ có giá trị với yêu cầu đã giao. expires_at = delivered_at + 48 giờ. UNIQUE(request_id). Index last_confirmed_at khi request_id null và expires_at khi khác null. ACK lặp không gia hạn. Xem [retention](../components/retention.md).

Xem [quy ước và ERD](index.md).
