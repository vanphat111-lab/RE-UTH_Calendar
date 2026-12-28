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
| `request_batch` | UUID | Có | — |
| `blocked_count` | SMALLINT | Không | 0 |

**Khóa chính** — user_id

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

request_id và requested_at cùng có hoặc cùng null. delivered_at và expires_at cùng null khi chưa giao, chỉ có giá trị với yêu cầu đã giao. expires_at = delivered_at + 48 giờ. UNIQUE(request_id). Index last_confirmed_at khi request_id null và expires_at khi khác null. ACK lặp không gia hạn. Xem [retention](../components/retention.md).

Xem [quy ước và ERD](index.md).

Migration 0005 gắn request_batch với UUID của job đã tạo đợt. Chỉ job trùng UUID mới được phát yêu cầu đó. blocked_count nhận giá trị 0–2 khi chưa giao. Khi đủ ba bằng chứng, Core xóa user và lưu [biên nhận](retention_receipts.md) trong cùng giao dịch.
