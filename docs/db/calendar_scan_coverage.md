# calendar_scan_coverage

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **ics_scan_coverage**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `external_id` | UUID | Không | — |
| `scope` | TEXT | Không | — |
| `period` | DATE | Không | — |
| `observed_at` | TIMESTAMPTZ | Không | — |
| `details` | JSONB | Không | — |

**Khóa chính** — external_id, scope, period

**Quan hệ** — external_id → calendar_subscriptions.external_id, ON DELETE CASCADE.

Chứng minh phạm vi ngày hoặc tháng đã quan sát đầy đủ. Không suy diễn mất sự kiện từ lỗi hoặc kết quả thiếu.

Xem [quy ước và ERD](index.md).
