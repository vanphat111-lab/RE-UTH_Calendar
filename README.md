# ReUTH Calendar

[Kế hoạch Backend Core](docs/operations/implementation-plan.md)

Workspace Python 3.13 cho Core và Telegram. Core có app factory, health check và migration. Các API nghiệp vụ đang phát triển.

## Khởi tạo

Cần uv, Make và Node.js cho Pyright. Chạy từ thư mục gốc.

```sh
make setup
make check
make test-db
```

Lệnh cuối cần PostgreSQL 15+ với initdb, pg_ctl và psql trong PATH, chạy bằng user thường. Test tạo database tạm qua Unix socket riêng và tự dọn. Dùng `make format` để sửa định dạng.

## Bản đồ workspace

| Đường dẫn | Mục đích |
|---|---|
| [src/uth_core](src/uth_core) | REST, SSE, use case, tích hợp và hạ tầng |
| [src/uth_telegram](src/uth_telegram) | Polling, hội thoại và hiển thị |
| [docs](docs/README.md) | Thiết kế, quyết định và [đề xuất](docs/operations/proposals.md) |
| [Quy chuẩn](docs/development.md) | Viết code, kiểm thử và review |
| [schemas](schemas/README.md) | PostgreSQL, OpenAPI và SSE |
| [migrations](migrations) | Alembic |
| [tests](tests) | Kiểm thử contract và database |
| [docs/archive](docs/archive) | Hai ZIP lịch sử trước khi tổ chức lại workspace |

## Database dev

Tạo database trống riêng, sao chép [.env.example](.env.example) thành `.env` và chỉnh DATABASE_URL. Chỉ dùng cấu hình local tin cậy.

```sh
uv run --env-file .env alembic upgrade head
uv run --env-file .env alembic current
```

Baseline chưa chuyển dữ liệu legacy. Không áp dụng lên database cũ. Xem [kế hoạch chuyển đổi](docs/operations/migration.md).

## Chạy Core

Dùng Docker Compose v2 trên database mới. Sao chép .env.example thành .env nếu chưa có và đặt POSTGRES_PASSWORD bằng kết quả `openssl rand -hex 32`. Compose tự dựng DATABASE_URL trỏ tới db nội bộ. DATABASE_URL trong .env dành cho chạy trực tiếp.

```sh
docker compose up --build --wait
curl -f http://127.0.0.1:8080/readyz
docker compose down
```

Compose chờ PostgreSQL, chạy migration một lần rồi khởi động Core. Volume pgdata giữ dữ liệu sau khi dừng. /healthz chỉ kiểm tra tiến trình, /readyz cần truy vấn được bảng users. Xem API tại http://127.0.0.1:8080/docs.

Chạy ngoài Docker sau khi nâng schema trên DB dev bằng lệnh sau.

```sh
PYTHONPATH=src uv run --env-file .env uvicorn uth_core.bootstrap.app:create_app --factory --port 8080 --no-access-log
```

## Backend Core

App hiện phục vụ /healthz, /readyz, /docs và /openapi.json. Core đã triển khai 5/34 operation trong schemas/openapi.yaml, gồm hai thao tác tài khoản, lịch ngày, lịch tuần và trạng thái hệ thống.

CLIENT_TOKENS là JSON ánh xạ client_id sang Bearer token riêng. ADMIN_IDS ánh xạ client_id sang danh sách external_id dạng chuỗi. Mặc định cả hai là đối tượng rỗng. Không commit .env. Chỉ cấp token cho frontend tin cậy vì frontend xác nhận X-End-User-Id.

| Dependency trong api/v1/dependencies.py | Dùng cho |
|---|---|
| client_id | SSE và ACK, không cần header user |
| identity | Xác nhận client và header user, chưa ghi DB |
| active_user | Thao tác người dùng có giới hạn, trả users.id hoặc 429 |
| admin | Đối chiếu cặp client và user với cấu hình, không yêu cầu admin đã đăng ký |

Migration 0002 thêm spam_windows. Khi nâng từ baseline cần chạy lại alembic upgrade head trước khi Core sẵn sàng.

## Image phát hành trên GHCR

Mỗi push vào main chạy kiểm tra code và PostgreSQL. Khi các bước này đạt, GitHub Actions build một image linux/amd64 bằng Buildx, chạy migration và kiểm tra /healthz, /readyz với chính image đó. Workflow dùng cache GitHub Actions và GITHUB_TOKEN với quyền packages:write cho job phát hành.

- `ghcr.io/vanphat111-lab/re-uth_calendar:<sha>` dùng 7 ký tự đầu của SHA tại đầu nhánh trong lần push.
- `ghcr.io/vanphat111-lab/re-uth_calendar:latest` chỉ cập nhật nếu SHA vẫn là đầu main. Push nhánh khác và pull request chỉ kiểm thử.

Sau lần phát hành đầu tiên, trên máy x86-64 có Docker Compose và .env đã cấu hình, dùng lệnh sau để chạy image đã build. Với package private, đăng nhập GHCR bằng tài khoản có quyền đọc package trước khi pull.

```sh
export CORE_IMAGE=ghcr.io/vanphat111-lab/re-uth_calendar:latest
docker compose pull
docker compose up --no-build --pull never --wait
```

Có thể thay latest bằng SHA ngắn để chọn phiên bản cụ thể. Kiểm tra tương thích schema trước khi hạ phiên bản. Workflow phát hành lên registry. Việc cập nhật container trên máy chủ là bước riêng.

## C04 · Kết nối UTH

Core đọc ENCRYPTION_KEY từ môi trường. Dùng khóa Fernet hiện tại khi có dữ liệu cũ. Với database mới, có thể tạo khóa bằng lệnh sau và lưu kín trong .env hoặc kho secret của môi trường triển khai.

```sh
uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Không thay khóa khi khởi động lại. Thiếu khóa thì app.state.sessions là None, health và các chức năng Core độc lập vẫn chạy. Khóa sai định dạng làm startup thất bại. Xem [phiên UTH](docs/components/sessions.md) và [adapter](docs/components/uth.md). C04 chỉ cung cấp dịch vụ nội bộ. API liên kết tài khoản thuộc C05.

## C05 · Tài khoản trường

[GET và PUT /v1/account](docs/api/account.md) dùng Bearer của client và X-End-User-Id. GET chỉ đọc trạng thái liên kết sau khi kiểm tra hạn mức. PUT xác thực qua Portal thật, cần ENCRYPTION_KEY. Khi thử, hãy dùng một ID local riêng. Đổi MSSV sẽ thay toàn bộ dữ liệu cá nhân của ID đó.

Chạy `make test-db` để kiểm tra đăng ký, cập nhật, thay tài khoản, xung đột và rollback trên PostgreSQL tạm với Portal giả lập.

## C06 · Lịch học và trạng thái hệ thống

Sau khi liên kết tài khoản, dùng cùng Bearer và X-End-User-Id để [đọc lịch](docs/api/schedules.md) qua `GET /v1/schedules/day?date=2027-01-01` hoặc `GET /v1/schedules/week?date=2027-01-01`. Có thể đặt `WEATHER_API_KEY` trong .env để bật dự báo cho lịch ngày.

[GET /v1/system/status](docs/api/system.md) kiểm tra riêng Portal, Course, THNN và PostgreSQL. Client cần gửi cả hai header trên và có thể kiểm tra trước khi liên kết tài khoản.
