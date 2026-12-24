# calendar_portal_aliases

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **ics_portal_aliases**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `alias_uid` | UUID | Không | — |
| `event_uid` | UUID | Không | — |
| `is_slot` | BOOLEAN | Không | — |
| `observed_at` | TIMESTAMPTZ | Không | — |

**Khóa chính** — external_id, alias_uid

**Quan hệ** — external_id → calendar_subscriptions.external_id, ON DELETE CASCADE.

Gộp nhận diện cùng buổi. Index external_id và event_uid khi is_slot. Không thêm FK tới uid đơn lẻ vì khóa event còn có mode.

Xem [quy ước và ERD](index.md).
