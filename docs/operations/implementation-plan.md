# Kế hoạch triển khai Backend Core

[Workspace](../../README.md) · [Quy ước Git](../development.md) · [35 operation](../api/index.md) · [Nghiệm thu](tests.md)

**Mục tiêu hiện tại** là hoàn thành Core độc lập với mọi frontend. Core chạy một process cùng PostgreSQL, phục vụ REST, SSE và ACK. Dùng client HTTP trong tests để gọi API, đọc stream và gửi kết quả giả lập. Không cần bot token, polling, renderer, callback hay mã trong src/uth_telegram. Lập kế hoạch frontend riêng sau khi Core đạt mốc 5.

Đã triển khai C01–C14, 34 API và DELETE account bổ sung ở T03. Mỗi dòng tương ứng một nhánh từ dev, push các commit trực tiếp lên dev sau khi kiểm thử. Các đường dẫn code tính từ src/uth_core.

## 1. Khởi động Core và định danh

| Mã | Nhánh | Cần | Phạm vi và điều kiện nghiệm thu |
|---|---|---|---|
| C01 | feat(core-bootstrap) | Workspace | Thêm FastAPI, Uvicorn, settings, HTTPX. Tạo bootstrap/app.py, bootstrap/settings.py, infrastructure/database và logging. Lifespan mở và đóng pool, HTTP client. /healthz hoạt động khi DB mất kết nối, /readyz trả 503. Test startup, shutdown và lọc secret |
| C02 | feat(core-api) | C01 | api/v1, trace_id, Problem Details, Bearer → client_id, X-End-User-Id và quyền admin. Phân biệt 401, 403, 422. Không buộc SSE và ACK có header user |
| C03 | feat(core-users) | C02 | modules/users, modules/spam và repository. Test tạo đồng thời, cách ly client, ban trước đăng ký, hết ban. Đối chiếu ngưỡng spam ở [commit gốc](sources.md) |

**C01–C14 đã có test. Tiếp theo là kiểm tra trước phát hành.** Dùng app factory và cấu hình test, chạy Core từ môi trường sạch. Bốn đường dẫn hạ tầng nằm ngoài 35 operation. Không thêm SDK provider ở bước này.

## 2. Liên kết tài khoản và tra cứu

| Mã | Nhánh | Cần | Phạm vi và điều kiện nghiệm thu |
|---|---|---|---|
| C04 | feat(core-uth) | C03 | integrations/uth, modules/sessions. Đối chiếu parser, ciphertext và TTL cũ, tạo fixture ẩn danh. Tách phiên theo users.id và nguồn. Test refresh đồng thời, thu hồi, timeout, 429 và restart |
| C05 | feat(core-account) | C04 | GET và PUT account. Xác thực trước khi thay. Đổi MSSV tạo ID mới, sai mật khẩu giữ user cũ. Hai user cùng MSSV độc lập. Chặn kết quả cũ ghi vào user mới |
| C06 | feat(core-schedules) | C05 | Lịch ngày, tuần, weather và system/status. Test HTTP từ PUT account đến GET lịch sau restart trên PostgreSQL tạm. Phân biệt nguồn lỗi, ngày nghỉ, tạm ngưng và thiếu dự báo |
| C07 | feat(core-deadlines) | C05 | Course và THNN, GET và PATCH deadline. Test lỗi từng nguồn, ID trùng, gia hạn và hạn chưa biết. Viết use case dọn dấu hoàn thành để C08 gọi |

**Mốc kiểm chứng đầu tiên về nghiệp vụ** là C06. Client HTTP đăng ký, đọc lịch, khởi động lại Core rồi đọc lại lịch bằng phiên đã lưu. C07 đã kiểm tra bằng Moodle giả lập. Cần đối soát đăng nhập, cookie và dữ liệu thật của cả hai nguồn.

## 3. Công việc nền và giao thông báo

| Mã | Nhánh | Cần | Phạm vi và điều kiện nghiệm thu |
|---|---|---|---|
| C08 | feat(core-jobs) | C07 | infrastructure/jobs và scheduler. Claim, lease, retry, shutdown, khôi phục sau commit trước enqueue. Worker mất lease không ghi đè. Chạy thử cron thời tiết và dọn deadline bằng đồng hồ giả |
| C09 | feat(core-delivery) | C08 | infrastructure/delivery, GET stream, PUT result. Client test đọc frame qua socket HTTP cục bộ và gửi ACK. Kiểm tra reconnect, cursor vượt tin chưa ACK, sai client, ACK lặp, attempt cũ, hết hạn và hàng đợi đầy |
| C10 | feat(core-notifications) | C06, C09 | Settings, mute và lịch nhắc. Kiểm tra điều kiện trước khi phát. Test hai lịch 19h thứ Hai, mute hôm nay và lịch ngày mai, client offline rồi kết nối lại |

Core chịu trách nhiệm tới khi ghi kết quả giao tin. Việc chia tin, hiển thị và gửi tới nền tảng thuộc giai đoạn frontend sau này.

## 4. Tích hợp và vòng đời dữ liệu

| Mã | Nhánh | Cần | Phạm vi và điều kiện nghiệm thu |
|---|---|---|---|
| C11 | feat(core-calendar) | C06, C08 | 9 operation Calendar. Tách commit theo kết nối và đích, scan và coverage, batch và cleanup. Test [Caldera Lite](../components/calendar.md) với HTTP giả lập. Giữ UID, retry cùng batch, không xóa do nguồn thiếu. Sync hoạt động khi không có SSE client |
| C12 | feat(core-retention) | C09, C11 | Confirm, delete, request-all, cleanup và maintenance. Dùng chung quy trình dọn với C05. Test 48 giờ từ giao thành công, chỉ đợt mới nhất có hiệu lực, ba lần xác nhận block, timeout, restart, không tự xóa sự kiện ngoài |
| C13 | feat(core-payment) | C09 | Giữ luồng PayOS hiện tại. Fake tạo link, PAID, hủy và hết lượt. Kiểm tra delivery riêng cho người dùng và admin |
| C14 | feat(core-admin) | C10, C12 | Feedback và 5 operation admin còn lại, 4 operation quản trị retention đã có ở C12. Kiểm tra phân quyền, thống kê, quét, broadcast, resume, lỗi từng phần và admin.report |

## 5. Nghiệm thu Backend Core trên dev

Nhánh **feat(core-release-checks)** sau C10–C14. Chỉ đưa dev lên main khi đạt các tiêu chí sau.

- [ ] Đối chiếu **route thực tế** và schema của request, response, quyền, mã lỗi với OpenAPI. Đủ 8 operation tra cứu và tài khoản, 5 notification/SSE/ACK, 9 Calendar, 2 retention, 1 donate, 1 feedback, 9 admin.
- [ ] Chạy [bộ nghiệm thu Core](tests.md) với PostgreSQL tạm, fixture UTH và provider giả. Kiểm thử mất kết nối, restart, trace từ HTTP đến job và delivery. Ghi riêng hành vi provider chưa xác minh thực tế.
- [ ] Cung cấp Compose Core + PostgreSQL, env mẫu và hướng dẫn chạy sạch. Đo p95, tuổi job lâu nhất, pool và 429 khi mô phỏng 19h thứ Hai.
- [ ] Diễn tập [migration và rollback](migration.md) trên bản sao với side effect ngoài bị tắt. Ghi rõ dữ liệu chưa đối soát trước khi chuyển production. Phát hành Core và chuyển traffic production là hai bước riêng.

## Điểm cần chốt trước khi triển khai từng phần

- C04 đã kiểm thử tương thích Fernet bằng fixture. Cần đối soát khóa và dữ liệu thật trước migration. Khi đổi MSSV, C11 lưu PAUSE cho UUID cũ nếu đã cấu hình Caldera. C12 dùng lại quy tắc này khi xóa user.
- C09 lưu kết quả ACK trong last_result từ migration 0003. C12 dùng migration 0005 để lưu số lần chặn, UUID đợt hiện hành và biên nhận ACK sau xóa. Các [đề xuất](proposals.md) cần revision Alembic mới nếu thay đổi schema.
- Mỗi nhánh bổ sung test thành công, lỗi và chạy lặp khi phù hợp. Cập nhật tài liệu cùng code, chạy `make check` và `make test-db` nếu thay đổi persistence.
