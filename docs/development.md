# Quy chuẩn code

[Workspace](../README.md) · [Quy tắc dependency](architecture/dependencies.md)

## Python

- Dùng Python 3.13, UTF-8, 4 dấu cách, Ruff 100 ký tự. Đặt tên tiếng Anh, snake_case cho module, hàm và biến, PascalCase cho lớp, UPPER_SNAKE_CASE cho hằng.
- Khai báo kiểu tham số và kết quả, kể cả hàm async. Biến đổi dữ liệu ngoài thành model có kiểm tra tại adapter. Mô tả điều kiện bất biến hoặc lý do khó thấy trong docstring.
- Route xác thực và chuyển đổi HTTP. Application điều phối use case. Module sở hữu quy tắc nghiệp vụ và Protocol. Integrations triển khai client ngoài. Infrastructure quản lý persistence và worker. Bootstrap lắp dependency và quản lý lifespan.
- Core và Telegram giao tiếp qua REST, SSE, ACK. Không import chéo package. Dùng import tuyệt đối. Khi chạy Python trực tiếp đặt PYTHONPATH=src như trong Makefile.
- Mỗi coroutine dùng AsyncSession riêng. Giữ transaction ngắn. Commit trước khi đánh thức worker. Đặt timeout cho I/O, giới hạn concurrency và truyền cancellation. Chỉ retry thao tác an toàn.
- Lưu timestamp có timezone. Tính ngày nghiệp vụ ở Asia/Ho_Chi_Minh. Phân vùng dữ liệu theo user, không dùng MSSV làm khóa cache chung.
- Dùng mã lỗi ổn định và trace_id. Không ghi password, token, cookie, nội dung request hoặc dữ liệu cá nhân vào log và fixture.

## Khi thay đổi

1. Đối chiếu [API](api/index.md) và [kiến trúc](architecture/system.md). Thêm dependency bằng uv add và cập nhật uv.lock.
2. Thêm test cho luồng thành công, lỗi và trường hợp chạy lặp. Dùng fake adapter hoặc fixture ẩn danh. Không gửi tin thật, tạo đơn hoặc thay đổi lịch thật khi chạy test.
3. Thay đổi giao thức phải cập nhật schema, ví dụ và test tương ứng. Thay đổi DB cần revision Alembic mới, kiểm tra nâng và hạ trên DB tạm.
4. Chạy make format, make check và make test-db nếu liên quan DB. Mô tả ảnh hưởng, cách kiểm chứng và rollback khi gửi review.

## Luồng Git

`main ↔ dev ↔ feat(<scope>)`

- Xem [hướng dẫn đóng góp](../CONTRIBUTING.md) nếu gửi PR từ fork. Nhánh dev nhận thay đổi để tích hợp và kiểm thử.
- Tạo nhánh tính năng từ dev mới nhất. Ví dụ `git switch -c 'feat(core-bootstrap)'` khi đang ở dev. Dùng dấu nháy khi gõ tên có ngoặc trong shell.
- Commit theo dạng `feat(core-bootstrap): khởi tạo FastAPI lifespan`. Giữ các commit nhỏ trên nhánh local. Trước khi push, đồng bộ bằng `git pull --ff-only origin dev` và chạy kiểm thử. Dùng `git push origin HEAD:dev` để giữ từng commit trên dev. Không cần push nhánh feat riêng. Nếu dev đã tiến lên và không thể fast-forward, tích hợp thay đổi rồi kiểm thử lại, không force push.
- Phát hành bằng pull request từ dev sang main. Đồng bộ main về dev sau phát hành hoặc sửa lỗi trên main. Không merge nhánh tính năng trực tiếp vào main.

## Phát triển cho Docker

- Cấu hình qua biến môi trường. Giữ secret bên ngoài image. Cập nhật .env.example và docker-compose.yaml khi thêm biến.
- Core chạy một worker, filesystem chỉ đọc, ghi log JSON ra stdout. Dùng /tmp cho file tạm và PostgreSQL cho trạng thái cần phục hồi. Không dùng localhost để gọi service khác trong Compose.
- Mở resource trong lifespan và đóng khi nhận SIGTERM. Migration chạy riêng trước Core. Cập nhật danh sách COPY và .dockerignore nếu thêm tài nguyên runtime.
- Trước khi tích hợp, pull origin/dev vào feature. Chạy test cả ngoài container và smoke test Compose trên database riêng trong CI.
