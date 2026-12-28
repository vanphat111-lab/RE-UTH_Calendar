# calendar_subscriptions

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **ics_subscriptions**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `user_id` | BIGINT | Không | — |
| `external_id` | UUID | Không | — |
| `caldera_enabled` | BOOLEAN | Không | true |
| `portal_since` | TIMESTAMPTZ | Có | — |
| `deadline_since` | TIMESTAMPTZ | Có | — |
| `delete_pending` | BOOLEAN | Không | false |
| `last_synced_at` | TIMESTAMPTZ | Có | — |
| `last_error` | TEXT | Có | — |
| `retry_at` | TIMESTAMPTZ | Có | — |
| `failures` | INTEGER | Không | 0 |
| `pending_batch` | JSONB | Có | — |

**Khóa chính** — user_id, UNIQUE(external_id) là ràng buộc riêng

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

Giữ UUID và trạng thái opt-in cũ. Thời điểm since null nghĩa là nguồn tắt. Không kích hoạt người chưa đồng ý.

Xem [quy ước và ERD](index.md).
