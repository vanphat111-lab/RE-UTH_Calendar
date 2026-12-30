# Triển khai bằng Docker Compose

[Trang chủ](../../README.md) · [Cấu hình mẫu](../../.env.example) · [Chuyển hệ thống cũ](migration.md) · [Chẩn đoán](logging.md)

## Chọn môi trường

- Thử API riêng bằng [hướng dẫn tối thiểu](../../README.md#chạy-thử-core).
- Cài đặt mới cần Docker Compose v2, máy x86-64, OpenSSL, [docker-compose.yaml](../../docker-compose.yaml) và `.env`. Compose tải image đã build cho `linux/amd64`.
- Nếu chuyển từ hệ thống cũ, [chuyển dữ liệu](migration.md) và khôi phục SQLite trước khi mở bot. Giữ cùng tên Compose project giữa các bước để dùng đúng volume.

## Cấu hình lần đầu

Chạy trong thư mục dành riêng cho hệ thống. Đặt `COMPOSE_PROJECT_NAME` riêng cho từng môi trường. Nếu package riêng tư, đăng nhập `docker login ghcr.io` bằng tài khoản có quyền đọc package.

```bash
umask 077
test -e .env || cp .env.example .env
chmod 600 .env
```

Chỉnh trực tiếp `.env`. Core, Telegram và Caldera cùng nạp file này, kể cả các khóa của dịch vụ khác. Chỉ chạy image tin cậy trong project. Dùng `docker compose config -q` để kiểm tra mà không in secret.

| Biến | Cách thiết lập |
|---|---|
| `POSTGRES_PASSWORD` | Tạo bằng `openssl rand -hex 32` trước khi tạo DB. Compose tự đặt `DATABASE_URL` nội bộ |
| `ENCRYPTION_KEY` | Khóa Fernet cố định để mã hóa thông tin trường. Tạo mới bằng `openssl rand -base64 32 \| tr '+/' '-_'`. Giữ khóa gốc khi phục hồi |
| `CLIENT_TOKENS` | Đối tượng JSON, ví dụ `'{"telegram":"TOKEN_RIENG"}'`. Thay giá trị mẫu bằng token ngẫu nhiên duy nhất |
| `ADMIN_IDS` | Ví dụ `'{"telegram":["123456789"]}'`. Thay ID mẫu bằng ID admin thực, dạng chuỗi |
| `TELEGRAM_CORE_TOKEN`, `TELEGRAM_BOT_TOKEN` | Giá trị token ứng với client telegram và token BotFather. Chỉ chạy một poller cho mỗi bot |
| `JOBS_ENABLED` | Đặt false khi diễn tập. Khi tắt, scheduler, worker, quét và đẩy lịch đều dừng, kể cả yêu cầu đồng bộ thủ công đã nhận |
| `TELEGRAM_SSE` | Bật để bot nhận và ACK tin đang chờ. Tắt không ngăn Core tạo job |
| `TELEGRAM_DONATE` | Hiển thị chức năng ủng hộ. Cần bộ ba `PAYOS_CLIENT_ID`, `PAYOS_API_KEY`, `PAYOS_CHECKSUM_KEY`. Gọi API bằng khóa thật tạo đơn thật |
| `WEATHER_API_KEY` | Tùy chọn. Khi thiếu, lịch vẫn hoạt động |
| `CORE_IMAGE`, `TELEGRAM_IMAGE` | Mặc định `latest`. Khi phát hành, có thể ghim cả hai theo cùng SHA 7 ký tự, giữ đúng tên package trong file mẫu |

## Caldera Lite

Tạo riêng `CALDERA_ENCRYPTION_KEY` và `STATE_HMAC_SECRET` bằng hai lần chạy `openssl rand -hex 32`. Core dùng `CALDERA_API_URL=http://caldera:3000`. SQLite lưu trong volume `caldera_data`. Cổng 3000 mặc định chỉ lắng nghe ở loopback của host.

| Địa chỉ | Ví dụ và mục đích |
|---|---|
| `PUBLIC_BASE_URL` | `https://calendar.example.org` trỏ qua reverse proxy đến Caldera. Phải truy cập được từ trình duyệt người dùng |
| Callback Google | `https://calendar.example.org/v1/auth/google/callback` trong cấu hình Google OAuth |
| Callback Microsoft | `https://calendar.example.org/v1/auth/microsoft/callback` trong cấu hình Microsoft |
| `CALDERA_REDIRECT_URI` | Trang frontend sau khi cấp quyền, ví dụ `https://t.me/ten_bot`. Thiếu biến này, Core từ chối tạo URL OAuth |

Điền client ID và secret cho từng provider sử dụng. Với iCloud, người dùng nhập mật khẩu ứng dụng qua luồng liên kết. Nếu proxy nằm trên máy khác, kiểm tra địa chỉ lắng nghe và chỉ cho phép proxy truy cập.

Chỉ chạy lệnh tạo ứng dụng sau trên **SQLite mới**, thay tên và email quản trị. Lưu giá trị API Key vào `CALDERA_API_KEY` và không chia sẻ đầu ra.

```bash
docker compose up -d --wait caldera
docker compose exec -T caldera /nodejs/bin/node dist/db/seed.js "ReUTH" "admin@example.com"
```

## Khởi động và cập nhật

```bash
docker compose config -q
docker compose pull
docker compose up -d --wait
docker compose ps -a
curl -fsS http://127.0.0.1:8080/readyz
curl -fsS http://127.0.0.1:3000/readyz
```

`migrate` chạy Alembic sau khi PostgreSQL sẵn sàng và thoát với mã 0. Core chạy một worker Uvicorn. Telegram chờ Core sẵn sàng. Xác nhận đúng môi trường rồi bật các cờ cần dùng trong `.env`. Chạy lại `docker compose up -d --wait` để nạp cấu hình mới.

CI kiểm thử code và PostgreSQL. Khi merge vào `main`, [workflow image](../../.github/workflows/core-image.yml) build và thử Core cùng Telegram, đẩy tag SHA lên GHCR, sau đó cập nhật `latest` nếu commit vẫn là đầu nhánh. Máy chủ cần pull và chạy lại Compose để nhận phiên bản mới.

## Backup và phục hồi

Trước khi cập nhật, lưu phiên bản image, Compose, cấu hình và khóa trong nơi bảo mật. Dừng các bên ghi khi cần bản chụp đồng nhất. Sao lưu PostgreSQL (`pgdata`), SQLite của Caldera (`caldera_data`) và nhật ký giao tin Telegram (`telegram_state`). Với SQLite đang chạy dùng SQLite Backup API hoặc dừng dịch vụ trước khi sao chép toàn bộ volume. Không chỉ chép file chính khi còn WAL.

Kiểm tra khả năng restore trong project riêng, không bật poller hay worker. Khi quay lui, đối chiếu phiên bản schema và các thay đổi phát sinh sau backup trước khi chuyển traffic. `docker compose down` giữ volume có tên. Tránh tùy chọn `-v` trên hệ thống có dữ liệu.
