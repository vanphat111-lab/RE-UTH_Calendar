# Backend Core

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

FastAPI và Uvicorn một process. Lifespan mở settings, logging, pool, HTTP clients, scheduler và coroutine.

## Luồng xử lý

api/v1 → application → modules. integrations gồm uth, caldera, payos, weather. infrastructure gồm database, jobs, delivery, scheduler, logging, tracing. bootstrap lắp dependency.

## Điều kiện kiểm thử

Không có TeleBot, SQL trong route hoặc mã giao diện ở Core. Test use case bằng fake port.
