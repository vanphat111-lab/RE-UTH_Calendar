# Structured logging và trace xuyên dịch vụ

[← Mục lục](../README.md) · uthCalendar / Vận hành và bàn giao

structlog và logging đi qua bộ xử lý context, lọc bí mật trước QueueHandler. QueueListener dùng thread trong cùng process, ghi console dễ đọc ra stdout và JSON Lines vào RotatingFileHandler. Mỗi service một thư mục logs riêng. Đề xuất 20 MiB mỗi file, 5 bản cũ, Docker local 10m × 3. Giới hạn queue và kiểm soát log bị bỏ nếu quá tải. Không cần Grafana, Loki hay Collector.

DEBUG cho chi tiết, INFO cho kết quả bình thường, WARNING cho lỗi phục hồi, ERROR cho thao tác thất bại, CRITICAL khi không phục vụ được. Đặt tên domain.operation.state. Log stack trace một lần tại ranh giới chịu trách nhiệm. Tổng hợp lỗi qua code thay vì ghi raw response.

```json
{"timestamp":"2026-12-24T01:00:00.000Z","level":"info","service":"core","module":"schedules","event":"schedule.fetch.completed","trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","span_id":"00f067aa0ba902b7","duration_ms":734,"records":3}
```

Tạo contextvars mới cho mỗi request, job và delivery. Gắn context trước khi chuyển thread. Dùng traceparent trên HTTP nội bộ. Mỗi message SSE có trace_id nghiệp vụ riêng, tránh dùng ID của stream cho mọi việc. Lưu liên kết trace khi enqueue, gắn request_id, job_id, delivery_id, attempt_id hoặc batch_id theo luồng. Không truyền thông tin nội bộ cho trường. Kiểm chứng Caldera thực sự tiếp tục trace, nếu chưa thì đối chiếu bằng batch_id.

Không ghi MSSV, Telegram ID thật, password, token, cookie, OAuth code, URL nhạy cảm, payload thô hay locals. Kiểm tra access log Uvicorn, HTTPX và SQLAlchemy. Chỉ cho phép field cần thiết.

```bash
docker compose logs | grep -F '4bf92f3577b34da6a3ce929d0e0e4736'
jq -s 'map(select(.trace_id == "4bf92f3577b34da6a3ce929d0e0e4736")) | sort_by(.timestamp)[]' logs/*/application.jsonl
jq -c 'select(.level == "error" or .duration_ms > 3000 or .upstream_status == 429)' logs/*/application.jsonl
```
