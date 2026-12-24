# calendar_portal_duplicates

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **ics_portal_duplicates**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `duplicate_uid` | UUID | Không | — |
| `keep_uid` | UUID | Không | — |

**Khóa chính** — external_id, duplicate_uid

**Quan hệ** — external_id → calendar_subscriptions.external_id, ON DELETE CASCADE.

Giữ ánh xạ bản trùng sang bản cần giữ qua migration và retry.

Xem [quy ước và ERD](index.md).
