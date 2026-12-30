# Theo dõi Core và xử lý lỗi

[Triển khai](deployment.md) · [API và mã lỗi](../api/conventions.md)

Core ghi JSON ra stdout. Compose dùng logging driver `local`, xoay tối đa 3 file 10 MB cho mỗi dịch vụ ứng dụng. Không cần mount thư mục log.

```bash
docker compose ps -a
docker compose logs -f --tail=100 core telegram caldera
```

Tìm theo `X-Trace-Id` lấy từ response. Dùng jq để bỏ các dòng khởi động của Uvicorn và các lần kiểm tra sức khỏe.

```bash
TRACE=4bf92f3577b34da6a3ce929d0e0e4736
docker compose logs --no-log-prefix core | grep -F "$TRACE"
docker compose logs -f --no-log-prefix core |
  jq -Rrc --unbuffered 'fromjson? | select(.route != "/readyz" and .route != "/healthz")'
```

| Dấu hiệu | Kiểm tra |
|---|---|
| `uth.session.hit` | `source` cho biết phiên lấy từ RAM hay DB. Đây là phiên đăng nhập, dữ liệu học vẫn được lấy từ trường |
| `uth.request.completed` hoặc `uth.request.failed` | Ghép `provider`, `operation`, `upstream_status` và `duration_ms` với `http.completed` cùng trace. Một lần làm mới phiên có thể dẫn tới nhiều request |
| Deadline trả 200 nhưng trống | Đọc riêng `course.status` và `thnn.status` trước khi kết luận không có bài |
| HTTP 429 | Xem `code` và `Retry-After`. Cả request làm mới giao diện cũng có thể tính vào hạn mức |
| OAuth trả 503 | Kiểm tra `CALDERA_API_URL`, `CALDERA_API_KEY`, `CALDERA_REDIRECT_URI` và cấu hình provider |
| Đồng bộ 202 nhưng chưa thấy lịch | Kiểm tra `JOBS_ENABLED`, nguồn đang bật, lịch đích, [khung quét](../runtime/scheduler.md) và trạng thái Caldera |
| Không nhận nhắc | Kiểm tra cờ người dùng, ngày mute, worker, `TELEGRAM_SSE` và [ACK](../api/ack.md) |

Đếm trạng thái trong DB mà không in nội dung người dùng.

```bash
docker compose exec -T db psql -U uth -d uth <<'SQL'
SELECT type, status, count(*) FROM background_jobs GROUP BY 1, 2;
SELECT status, count(*) FROM notification_deliveries GROUP BY 1;
SELECT source, published, count(*) FROM calendar_events GROUP BY 1, 2;
SQL
```

Khi báo lỗi, chỉ gửi mốc giờ, phiên bản, mã HTTP, mã lỗi và trace ID. Che thông tin cá nhân, URL OAuth, token, cookie và mật khẩu. Không đăng toàn bộ `docker inspect`, `docker compose config` hoặc file môi trường.
