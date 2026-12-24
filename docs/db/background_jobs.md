# background_jobs

[← Mục lục](../README.md) · uthCalendar / Database

Nguồn chuyển đổi **Celery**.

| Cột|Kiểu|Cho NULL|Mặc định |
|---|---|---|---|
| `id` | UUID | Không | — |
| `user_id` | BIGINT | Có | — |
| `type` | TEXT | Không | — |
| `payload` | JSONB | Không | — |
| `status` | TEXT | Không | — |
| `deduplication_key` | TEXT | Không | — |
| `attempts` | INTEGER | Không | 0 |
| `max_attempts` | INTEGER | Không | — |
| `run_at` | TIMESTAMPTZ | Không | — |
| `lease_until` | TIMESTAMPTZ | Có | — |
| `trace_id` | TEXT | Không | — |
| `last_error` | TEXT | Có | — |
| `created_at` | TIMESTAMPTZ | Không | now |
| `completed_at` | TIMESTAMPTZ | Có | — |

**Khóa chính** — id

**Quan hệ** — user_id → users.id, ON DELETE CASCADE.

UNIQUE deduplication_key theo phạm vi nghiệp vụ và lần chạy. Index run_at khi PENDING và lease_until khi PROCESSING. Job toàn hệ thống có user_id null. Hủy việc cá nhân khi xóa user.

Xem [quy ước và ERD](index.md).
