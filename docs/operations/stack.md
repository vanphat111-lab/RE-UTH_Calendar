# Công nghệ và triển khai

[← Mục lục](../README.md) · uthCalendar / Vận hành và bàn giao

| Phạm vi|Lựa chọn đề xuất |
|---|---|
| Runtime | Python 3.13, asyncio, uv |
| Core | FastAPI, Uvicorn một worker, Pydantic và pydantic-settings |
| Telegram | aiogram 3, HTTPX, httpx-sse |
| SSE | sse-starlette |
| Persistence | PostgreSQL 15+, SQLAlchemy 2 Async, asyncpg, Alembic |
| Nền | APScheduler, TaskGroup, Queue, Semaphore, Tenacity khi cần |
| Log | structlog, logging, contextvars, OpenTelemetry API và SDK hoặc propagator tương thích W3C |
| Test | pytest, pytest-asyncio, RESPX, PostgreSQL test |
| Chất lượng | Ruff, Pyright, Import Linter, GitHub Actions |
| Triển khai | Docker Compose, Core và Telegram mỗi ứng dụng một process, Caldera riêng |

Cấu hình khởi điểm để đo, chưa benchmark. Xác minh khả năng tương thích SDK PayOS, thư viện HTTP UTH và provider Caldera trước khi khóa dependencies. Dùng thread giới hạn cho thư viện blocking chưa thay được. Một process vẫn có thể có thread phụ.

```dotenv
APP_TIMEZONE=Asia/Ho_Chi_Minh
API_WORKERS=1
ASYNC_SCAN_CONCURRENCY=3
ASYNC_SYNC_CONCURRENCY=2
ASYNC_NOTIFICATION_CONCURRENCY=3
SHUTDOWN_TIMEOUT_SECONDS=30
LOG_LEVEL=INFO
LOG_FILE_PATH=/app/logs/application.jsonl
LOG_FILE_MAX_BYTES=20971520
LOG_FILE_BACKUP_COUNT=5
```

Core dùng một replica với scheduler tích hợp. Chạy migration một lần trước khi khởi động. Giữ DB, log và dữ liệu Caldera trên volume ổn định. Không mở port nhận webhook Telegram. Tách secret khỏi repo và ví dụ. Compose là mục tiêu cho VPS đơn. Swarm hoặc Kubernetes tăng công điều phối, chưa cần scale nhiều máy.
