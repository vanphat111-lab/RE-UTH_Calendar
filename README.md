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

## Phạm vi giai đoạn 1

App hiện phục vụ /healthz, /readyz, /docs và /openapi.json. Các dependency xác thực, quyền và chống spam đã kiểm thử bằng route chỉ có trong test. 34 operation trong schemas/openapi.yaml là mục tiêu các giai đoạn sau.

CLIENT_TOKENS là JSON ánh xạ client_id sang Bearer token riêng. ADMIN_IDS ánh xạ client_id sang danh sách external_id dạng chuỗi. Mặc định cả hai là đối tượng rỗng. Không commit .env. Chỉ cấp token cho frontend tin cậy vì frontend xác nhận X-End-User-Id.

| Dependency trong api/v1/dependencies.py | Dùng cho |
|---|---|
| client_id | SSE và ACK, không cần header user |
| identity | Xác nhận client và header user, chưa ghi DB |
| active_user | Thao tác người dùng có giới hạn, trả users.id hoặc 429 |
| admin | Đối chiếu cặp client và user với cấu hình, không yêu cầu admin đã đăng ký |

Migration 0002 thêm spam_windows. Khi nâng từ baseline cần chạy lại alembic upgrade head trước khi Core sẵn sàng.
