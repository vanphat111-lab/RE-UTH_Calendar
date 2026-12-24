# Schema

- [0001.sql](0001.sql) là DDL cho [16 bảng](../docs/db/index.md), được Alembic chạy trực tiếp. Giữ nguyên baseline sau khi phát hành. Tạo revision tiếp theo bằng `uv run alembic revision -m "describe change"` và viết upgrade, downgrade. Không chạy SQL riêng trước Alembic.
- [openapi.yaml](openapi.yaml) là bản nháp OpenAPI 3.1 cho [34 operation](../docs/api/index.md). Dùng Bearer, X-End-User-Id cho thao tác user và admin. Response JSON thành công dùng data và meta. Ví dụ nghiệp vụ minh họa phần data. Một số object như thống kê admin, trạng thái cleanup và kết quả kết nối provider còn mở.
- [delivery.schema.json](delivery.schema.json) kiểm tra phần data của [SSE](../docs/api/sse.md). Kiểm tra thêm payload bằng $defs theo tên event của frame, như trong [test](../tests/test_contracts.py). Bỏ qua heartbeat và stream.connected. ACK dùng components.schemas.Ack trong OpenAPI.

Các trường đề xuất như blocked_count và last_result chưa nằm trong baseline. Chưa bật tự động xóa trước khi có cơ chế lưu bằng chứng bị chặn và đối soát giao tin.

Schema hiện hành gồm baseline 0001 và [revision 0002](../migrations/versions/0002_spam_windows.py) bổ sung users.spam_windows. Dùng Alembic để áp dụng cả hai.
