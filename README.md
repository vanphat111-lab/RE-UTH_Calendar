# ReUTH Calendar

[Kế hoạch Backend Core](docs/operations/implementation-plan.md)

Workspace Python 3.13 cho Core và Telegram. Hiện có khung package, hợp đồng API dự thảo, migration database trống và kiểm thử. Chưa có server hoặc bot chạy được.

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
