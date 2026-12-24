# OOP, SOLID và quy tắc import

[← Mục lục](../README.md) · uthCalendar / Kiến trúc và dependency

Dùng class cho service có dependency và resource có vòng đời. Mapper, formatter, so sánh dữ liệu để dạng hàm thuần. Ưu tiên composition, constructor injection và Protocol nhỏ. Mỗi adapter thay thế phải vượt cùng bộ contract test. Không giữ dữ liệu người dùng hiện tại trong singleton.

```mermaid
flowchart TD
  R[Routes và jobs] --> A[Application]
  A --> M[Module public API]
  M --> P[Models và ports]
  I[HTTP và PostgreSQL adapters] --> P
  B[Bootstrap] --> I
  B --> A
```

Bootstrap khởi tạo HTTP client, pool và inject implementation. Module chỉ import public API của nhau theo một chiều. Dùng use case tầng trên khi hai module cần phối hợp. Không mở kết nối lúc import. Không dùng wildcard, sửa sys.path hay giấu vòng phụ thuộc bằng local import. Tách standard library, third-party và first-party.

Ruff kiểm tra import thừa và thứ tự. Pyright kiểm tra Protocol. Import Linter cấm modules phụ thuộc api, integrations, infrastructure, bootstrap và cấm application phụ thuộc api. __all__ chỉ mô tả export. CI chạy ruff check, ruff format --check, pyright, lint-imports và pytest.
