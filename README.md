# UTH Calendar

Tra cứu lịch học, theo dõi deadline Course và THNN, nhận nhắc nhở và đồng bộ sự kiện lên Google Calendar, Outlook hoặc iCloud. **Telegram là một client của Core.** Bạn có thể viết thêm bot Discord, website hay ứng dụng di động bằng cùng API.

[Chạy thử Core](#chạy-thử-core) · [Tích hợp client](docs/api/quickstart.md) · [API v1](docs/api/index.md) · [Triển khai](docs/operations/deployment.md) · [Đóng góp](CONTRIBUTING.md)

## Core cung cấp gì?

| Nhu cầu | Cách dùng |
|---|---|
| Xem lịch hôm nay hoặc cả tuần | [Lịch học](docs/api/schedules.md) có giờ, tiết, phòng, cơ sở, trạng thái tạm ngưng và dự báo khi có |
| Tổng hợp bài tập | [Deadline](docs/api/deadlines.md) trả kết quả từng nguồn, cho phép đánh dấu hoàn thành cá nhân |
| Nhận nhắc nhở | [Cài đặt](docs/api/notifications.md), [nhận sự kiện qua SSE](docs/api/sse.md) và [xác nhận giao tin](docs/api/ack.md) |
| Đưa sự kiện lên lịch cá nhân | [Calendar](docs/api/calendar.md) cho phép chọn nguồn và lịch đích qua Caldera Lite |
| Vận hành cộng đồng | [Góp ý](docs/api/feedback.md), [ủng hộ](docs/api/donations.md), [quản trị](docs/api/admin.md) và [xác nhận giữ tài khoản](docs/api/retention.md) |

Core đọc lịch và deadline từ trường khi tra cứu. Phiên đăng nhập được dùng lại theo từng tài khoản. Nếu một nguồn Moodle lỗi, client vẫn có thể hiển thị kết quả của nguồn còn lại.

## Chạy thử Core

Cần Docker Compose v2 và máy Linux x86-64 hoặc Docker hỗ trợ `linux/amd64`. Từ thư mục repo, chạy đoạn Bash sau để tạo **môi trường thử riêng**. Chỉ PostgreSQL, Alembic và Core khởi động. Không cần bot token, tài khoản trường hay khóa Caldera. Cổng `127.0.0.1:8080` cần còn trống.

```bash
demo=$(mktemp -d)
cp docker-compose.yaml "$demo/"
cd "$demo" || exit 1
umask 077
TOKEN=$(openssl rand -hex 32)
cat > .env <<EOF
POSTGRES_PASSWORD=$(openssl rand -hex 32)
CLIENT_TOKENS='{"demo":"$TOKEN"}'
JOBS_ENABLED=false
EOF
docker compose up -d --wait core
curl -fsS http://127.0.0.1:8080/readyz
curl -fsS http://127.0.0.1:8080/v1/account \
  -H "Authorization: Bearer $TOKEN" -H 'X-End-User-Id: demo-001'
```

Với người dùng mới, `data.registered` là `false` và `data.updated_at` là `null`. Mở [Swagger UI](http://127.0.0.1:8080/docs) để xem các route. Nếu GHCR yêu cầu xác thực, đăng nhập bằng tài khoản có quyền đọc package. Dừng bản thử bằng `docker compose down` trong thư mục `$demo`.

- **Viết client** — [Thử cURL và Python](docs/api/quickstart.md), [kiểu dữ liệu](docs/api/data.md), [OpenAPI](schemas/openapi.yaml).
- **Tự vận hành** — [Cấu hình Telegram, Caldera, worker và backup](docs/operations/deployment.md). Nếu đang dùng uthCalendar cũ, đọc [chuyển dữ liệu](docs/operations/migration.md) trước khi bật bot.
- **Phát triển** — [Cách gửi PR hoặc dự án độc lập](CONTRIBUTING.md), [quy chuẩn code](docs/development.md), [kiến trúc](docs/architecture/system.md).

## Bảo vệ tài khoản

Giữ Bearer token trong backend của từng client. Backend xác thực người dùng rồi tự đặt `X-End-User-Id`. Không nhúng token vào JavaScript phía trình duyệt, app phát hành hoặc repository. Cùng một MSSV trên hai client vẫn là hai liên kết độc lập.

Xem [mục lục tài liệu](docs/README.md) và [giấy phép GPL phiên bản 3](LICENSE).
