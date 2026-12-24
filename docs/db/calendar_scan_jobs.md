# calendar_scan_jobs

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **ics_scan_jobs**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `source` | TEXT | Không | — |
| `due_at` | TIMESTAMPTZ | Không | now |
| `requested_at` | TIMESTAMPTZ | Có | — |
| `lease_until` | TIMESTAMPTZ | Có | — |

**Khóa chính** — external_id, source

**Quan hệ** — external_id → calendar_subscriptions.external_id, ON DELETE CASCADE.

Nguồn portal, course, thnn. Index source và due_at. Điều kiện ghi kết quả phải khớp lease đã nhận.

Xem [quy ước và ERD](index.md).
