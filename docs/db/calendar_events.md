# calendar_events

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **ics_events**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `source` | TEXT | Không | — |
| `mode` | TEXT | Không | — |
| `uid` | UUID | Không | — |
| `component` | JSONB | Không | — |
| `observed_at` | TIMESTAMPTZ | Không | — |
| `published` | BOOLEAN | Không | false |
| `version` | BIGINT | Không | 2 * nextval('caldera_event_version') + 1 |

**Khóa chính** — external_id, mode, uid

**Quan hệ** — external_id → calendar_subscriptions.external_id, ON DELETE CASCADE.

Giữ JSONB và version cũ. Default version theo 2 * nextval('caldera_event_version') + 1. Index partial cho published=false. Chỉ đánh dấu phiên bản đã gửi.

Xem [quy ước và ERD](index.md).
