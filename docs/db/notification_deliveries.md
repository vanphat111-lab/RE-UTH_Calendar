# notification_deliveries

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **Giao tin từ worker**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `id` | UUID | Không | — |
| `stream_id` | BIGINT | Không | — |
| `client_id` | TEXT | Không | — |
| `recipient_id` | TEXT | Không | — |
| `event_type` | TEXT | Không | — |
| `schema_version` | INTEGER | Không | 1 |
| `payload` | JSONB | Không | — |
| `deduplication_key` | TEXT | Không | — |
| `status` | TEXT | Không | — |
| `attempt_id` | UUID | Có | — |
| `attempts` | INTEGER | Không | 0 |
| `next_attempt_at` | TIMESTAMPTZ | Có | — |
| `lease_until` | TIMESTAMPTZ | Có | — |
| `expires_at` | TIMESTAMPTZ | Có | — |
| `trace_id` | TEXT | Không | — |
| `last_error` | TEXT | Có | — |
| `created_at` | TIMESTAMPTZ | Không | now |
| `delivered_at` | TIMESTAMPTZ | Có | — |

**Khóa chính** — id

**Quan hệ** — Không tham chiếu user trực tiếp.

stream_id identity unique. UNIQUE(client_id, deduplication_key). Index client_id và next_attempt_at cho PENDING, RETRY_WAIT và lease_until cho IN_FLIGHT. Dọn theo client_id và recipient_id khi xóa user. Hỗ trợ admin ngoài users.

Xem [quy ước và ERD](index.md).
