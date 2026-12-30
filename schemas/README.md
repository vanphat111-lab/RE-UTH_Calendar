# Schema và ví dụ

| Tệp | Dùng khi |
|---|---|
| [openapi.yaml](openapi.yaml) | Tra [35 thao tác API v1](../docs/api/index.md), header, tham số, body, mã HTTP và schema phản hồi |
| [delivery.schema.json](delivery.schema.json) | Kiểm tra JSON trong dòng `data` của [SSE](../docs/api/sse.md), sau đó kiểm tra `payload` với `$defs` tương ứng tên event |
| [0001.sql](0001.sql) | Đọc cấu trúc DB ban đầu. [Alembic](../migrations/versions) áp dụng các thay đổi tiếp theo |

Tích hợp từ bên ngoài dùng [kiểu dữ liệu API](../docs/api/data.md). [17 bảng nghiệp vụ](../docs/db/index.md) là chi tiết nội bộ. Chạy `uv run alembic upgrade head` với DATABASE_URL của DB đích hoặc để dịch vụ migrate trong Compose thực hiện. Không chạy riêng SQL baseline trước Alembic.

Dùng `uv run pytest -q tests/test_contracts.py` để kiểm tra tài liệu với schema và danh sách route của Core. Khi thêm bảng hoặc cột, tạo revision mới thay vì sửa baseline đã phát hành.
