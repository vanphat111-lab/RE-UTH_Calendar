# ReUTH Calendar

[Kế hoạch Backend Core](docs/operations/implementation-plan.md)

Workspace Python 3.13 cho Core và Telegram. Core có app factory, health check và migration. Frontend Telegram dùng aiogram 3 và chạy trong tiến trình riêng.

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

Alembic chỉ tạo schema trên đích. Không áp dụng lên database cũ. Để chuyển user và Calendar từ legacy.dump, xem [hướng dẫn migration M01, M02, M04, M05](docs/operations/migration.md).

## Chạy hệ thống mới

Chỉ cần `docker-compose.yaml` và `.env` trên máy chủ khi các image đã phát hành. Nếu chuyển từ hệ thống cũ, hãy [chạy migration và kiểm tra dữ liệu](docs/operations/migration.md) trước khi mở bot.

Compose chính có [Caldera Lite](#caldera-lite) để đồng bộ lịch. Trên máy mới, tạo hai khóa riêng và khởi tạo ứng dụng trước khi chạy toàn bộ dịch vụ. File .env được chia sẻ với cả Caldera, Core và Telegram.

Đặt `CLIENT_TOKENS='{"telegram":"TOKEN_RIENG"}'`, `TELEGRAM_CORE_TOKEN` bằng cùng token và `TELEGRAM_BOT_TOKEN` từ BotFather. Thay TOKEN_RIENG bằng chuỗi ngẫu nhiên. Đặt ENCRYPTION_KEY bằng khóa Fernet để liên kết UTH. Dừng poller cũ trước khi dùng lại token bot.

Dùng Docker Compose v2 trên database mới. Sao chép .env.example thành .env nếu chưa có và đặt POSTGRES_PASSWORD bằng kết quả `openssl rand -hex 32`. Compose tự dựng DATABASE_URL trỏ tới db nội bộ. DATABASE_URL trong .env dành cho chạy trực tiếp.

```sh
docker compose up -d --pull always --wait
curl -f http://127.0.0.1:8080/readyz
docker compose ps
```

Khi PostgreSQL sẵn sàng, service migrate chạy Alembic một lần để cập nhật schema rồi thoát. Core và Telegram nhận toàn bộ biến từ `.env`, kể cả khóa riêng của dịch vụ khác. Đặt các cờ ứng dụng trực tiếp trong file này. Nếu Alembic lỗi, API không khởi động. Telegram chờ Core trả /readyz thành công. Volume pgdata giữ dữ liệu sau khi dừng. /healthz chỉ kiểm tra tiến trình, /readyz cần truy vấn được users.spam_windows, notification_deliveries.last_result và calendar_subscriptions.pending_batch. Xem API tại http://127.0.0.1:8080/docs.

Chạy ngoài Docker sau khi nâng schema trên DB dev bằng lệnh sau.

```sh
PYTHONPATH=src uv run --env-file .env uvicorn uth_core.bootstrap.app:create_app --factory --port 8080 --no-access-log
```

## Backend Core

App hiện phục vụ /healthz, /readyz, /docs và /openapi.json. Core đã triển khai 35/35 operation trong schemas/openapi.yaml, gồm ba thao tác tài khoản, lịch ngày, lịch tuần, trạng thái hệ thống, hai thao tác deadline, ba thao tác cài đặt thông báo, SSE, ACK, chín thao tác Calendar, sáu thao tác retention, tạo link donate, góp ý và năm thao tác quản trị khác.

CLIENT_TOKENS là JSON ánh xạ client_id sang Bearer token riêng. ADMIN_IDS ánh xạ client_id sang danh sách external_id dạng chuỗi. Mặc định cả hai là đối tượng rỗng. Không commit .env. Chỉ cấp token cho frontend tin cậy vì frontend xác nhận X-End-User-Id.

| Dependency trong api/v1/dependencies.py | Dùng cho |
|---|---|
| client_id | SSE và ACK, không cần header user |
| identity | Xác nhận client và header user, chưa ghi DB |
| active_user | Thao tác người dùng có giới hạn, trả users.id hoặc 429 |
| admin | Đối chiếu cặp client và user với cấu hình, không yêu cầu admin đã đăng ký |

Migration 0002 thêm spam_windows. Migration 0003 thêm last_result và index hết hạn delivery. Migration 0004 thêm pending_batch và phân biệt PAUSE với DELETE. Migration 0005 thêm dữ liệu retention và biên nhận ACK. Khi nâng từ baseline cần chạy lại alembic upgrade head trước khi Core sẵn sàng.

## Image phát hành trên GHCR

Mỗi push vào main chạy kiểm tra code và PostgreSQL. Khi các bước này đạt, GitHub Actions build song song hai image linux/amd64 bằng Buildx. Job Core chạy migration và kiểm tra /healthz, /readyz. Cả hai image dùng 7 ký tự đầu của SHA làm tag. Workflow dùng cache GitHub Actions và GITHUB_TOKEN với quyền packages:write cho job phát hành.

- Core và công cụ nhập dữ liệu dùng `ghcr.io/vanphat111-lab/re-uth_calendar:<sha>`.
- Bot dùng `ghcr.io/vanphat111-lab/re-uth_calendar-telegram:<sha>`, kiểm tra khởi tạo SQLite offline.
- Cả hai tag `latest` chỉ cập nhật nếu SHA vẫn là đầu main. Push nhánh khác và pull request chỉ kiểm thử.

Sau lần phát hành đầu tiên, trên máy x86-64 có Docker Compose và .env đã cấu hình, dùng lệnh sau để chạy image đã build. Với package private, đăng nhập GHCR bằng tài khoản có quyền đọc package trước khi pull.

```sh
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

## C07 · Deadline Course và THNN

[GET /v1/deadlines và PATCH dấu hoàn thành](docs/api/deadlines.md) dùng cùng Bearer và X-End-User-Id đã liên kết tài khoản. Mặc định lấy 7 ngày từ thời điểm gọi. Kiểm tra riêng `data.course.status` và `data.thnn.status`. Khi một nguồn lỗi, nguồn kia vẫn có thể trả danh sách.

Không cần biến môi trường hay migration mới. Chạy `make test-db` để kiểm tra login Moodle giả lập, đọc lịch qua năm mới, gia hạn, đánh dấu và dọn trên PostgreSQL tạm.

Course và THNN dùng curl_cffi để gửi HTTP. Xem [kết nối Moodle](docs/components/uth.md) để kiểm tra session và thời gian chờ xác minh. Khi nâng cấp bản local cần build lại image để cài thư viện mới.

## C08 · Job nền và lịch chạy

Core bật `JOBS_ENABLED=true` mặc định, chạy [worker PostgreSQL](docs/runtime/jobs.md) và [APScheduler](docs/runtime/scheduler.md) trong cùng process. Core dọn dấu deadline hết hạn lúc 03:00 theo giờ Việt Nam và kiểm tra mốc dọn gần nhất khi khởi động. Nếu có `WEATHER_API_KEY`, Core cập nhật dự báo ba cơ sở lúc khởi động và mỗi đầu giờ từ 04:00 đến 22:00. Không cần migration mới.

Xem trạng thái gần nhất mà không in payload.

```sh
docker compose exec -T db psql -U uth -d uth -c 'SELECT type,status,attempts,run_at,lease_until,last_error FROM background_jobs ORDER BY created_at DESC LIMIT 12'
```

## C09 · Giao thông báo qua SSE và ACK

Chạy `docker compose up -d --pull always --wait` để cập nhật image và migration. Đặt TOKEN bằng token của client trong CLIENT_TOKENS. Hai endpoint này xác thực theo client, không cần X-End-User-Id.

```sh
curl -N -H "Authorization: Bearer $TOKEN" -H 'Accept: text/event-stream' \
  http://127.0.0.1:8080/v1/events/stream
```

Khi chưa có tin, stream chỉ trả comment kết nối và heartbeat. C10 tạo thông báo theo lịch. Để thử đầy đủ với tin giả và PostgreSQL tạm, chạy `PYTEST_ADDOPTS=tests/test_delivery.py make test-db`.

Sau khi nền tảng nhận đủ tin, lấy DELIVERY_ID và ATTEMPT_ID từ data của frame rồi chạy ở terminal khác với cùng TOKEN.

```sh
curl -i -X PUT -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"attempt_id\":\"$ATTEMPT_ID\",\"status\":\"DELIVERED\"}" \
  "http://127.0.0.1:8080/v1/deliveries/$DELIVERY_ID/result"
```

Xem [kết nối lại SSE](docs/api/sse.md) và [ACK khi gửi lỗi](docs/api/ack.md).

## C10 · Cài đặt và lịch nhắc

C10 dùng các bảng hiện có. Chạy `docker compose up -d --pull always --wait` để cập nhật Core. Khi bật JOBS_ENABLED và có ENCRYPTION_KEY, Core tự gọi UTH cho tài khoản đủ điều kiện của client có trong CLIENT_TOKENS, kể cả khi chưa mở SSE. Để chỉ thử API thủ công, đặt JOBS_ENABLED=false trước khi khởi động.

Đặt TOKEN và END_USER_ID của tài khoản đã liên kết, rồi chạy trong Bash. Hai lệnh cuối thay đổi cài đặt thực và tắt nhắc lịch cho hôm nay.

```bash
BASE=http://127.0.0.1:8080/v1/notifications
headers=(-H "Authorization: Bearer ${TOKEN:?}" -H "X-End-User-Id: ${END_USER_ID:?}" -H 'Content-Type: application/json')
curl -sS "${headers[@]}" "$BASE/settings"
curl -sS "${headers[@]}" -X PATCH "$BASE/settings" -d '{"deadline_enabled":true}'
curl -i "${headers[@]}" -X PUT "$BASE/schedules/mute" \
  -d "{\"date\":\"$(TZ=Asia/Ho_Chi_Minh date +%F)\"}"
```

Xem [quy tắc thông báo](docs/components/notification.md) và [hợp đồng API](docs/api/notifications.md). Chạy `PYTEST_ADDOPTS=tests/test_notifications.py make test-db` để thử bằng dữ liệu giả.

## C11 · Calendar và Caldera Lite

### Caldera Lite

Compose dùng `ghcr.io/vanphat111-lab/caldera:0.1.0` theo commit `5c31440` của Caldera Lite. SQLite nằm trong volume `caldera_data`. API chỉ mở ở `127.0.0.1:3000`. Core trong Compose dùng `CALDERA_API_URL=http://caldera:3000`.

Với bản cài mới, chạy `openssl rand -hex 32` hai lần, lưu hai giá trị khác nhau vào `CALDERA_ENCRYPTION_KEY` và `STATE_HMAC_SECRET` trong .env. Đặt `PUBLIC_BASE_URL=http://localhost:3000` để thử local hoặc URL HTTPS công khai qua reverse proxy cho OAuth. Chỉ tạo ứng dụng một lần trên SQLite mới.

```bash
docker compose up -d --wait caldera
docker compose exec -T caldera /nodejs/bin/node dist/db/seed.js "ReUTH" "admin@example.com"
```

Giữ bí mật dòng API Key và lưu giá trị vào `CALDERA_API_KEY` trong .env. Chạy `docker compose up -d --wait` để nạp cấu hình. Khi chuyển máy, phục hồi SQLite cùng khóa mã hóa, HMAC và API key gốc trước khi khởi động. Dump PostgreSQL của UTH không chứa tài khoản provider của Caldera. Tạo ứng dụng mới sẽ dùng vùng dữ liệu riêng.

Đặt `CALDERA_API_URL` là URL gốc Core truy cập được, bỏ phần /v1. Đặt `CALDERA_API_KEY` bằng khóa ứng dụng Caldera. Google và Microsoft cần thêm `CALDERA_REDIRECT_URI` trỏ về frontend sau OAuth. Dùng HTTPS khi đi qua mạng ngoài. Không đặt mật khẩu iCloud trong .env. Core chạy được khi chưa cấu hình Caldera.

Chạy `docker compose up -d --pull always --wait` để cập nhật migration. Đặt TOKEN và END_USER_ID của tài khoản UTH đã liên kết rồi thử trong Bash.

```bash
BASE=http://127.0.0.1:8080/v1
headers=(-H "Authorization: Bearer ${TOKEN:?}" -H "X-End-User-Id: ${END_USER_ID:?}" -H 'Content-Type: application/json')
curl -sS "${headers[@]}" "$BASE/calendar"
curl -sS "${headers[@]}" -X POST "$BASE/calendar/connect/google"
```

Mở URL nhận được và cấp quyền. Tiếp tục theo [hướng dẫn chọn lịch và bật nguồn](docs/api/calendar.md). Sau khi bật, mỗi lần tra lịch hoặc deadline đều có thể cập nhật Calendar. JOBS_ENABLED=true bật worker gửi batch và quét nền. Việc ghi nhận từ API vẫn chạy khi tắt worker. Chạy `PYTEST_ADDOPTS=tests/test_calendar.py make test-db` để kiểm tra bằng HTTP giả lập.

## C12 · Retention

Chạy `docker compose up -d --pull always --wait` để cập nhật Core và migration 0005. Khi JOBS_ENABLED=true, Core tạo yêu cầu sau 30 ngày tại lượt 06h và kiểm tra hết hạn mỗi 5 phút. Thời hạn 48 giờ bắt đầu sau [ACK giao thành công](docs/api/ack.md). Khi chuyển dữ liệu cũ, đối soát mốc giao trước khi bật job.

Kiểm tra bằng dữ liệu giả với `PYTEST_ADDOPTS=tests/test_retention.py make test-db`. Để xem thống kê trên máy local, dùng token và ID admin thuộc cùng client.

```bash
curl -sS -H "Authorization: Bearer ${TOKEN:?}" -H "X-End-User-Id: ${ADMIN_ID:?}" \
  http://127.0.0.1:8080/v1/admin/retention/stats
```

Xem [xác nhận hoặc xóa](docs/api/retention.md) và [quản trị](docs/api/admin.md). Lệnh request-all thay toàn bộ yêu cầu hiện hành trong client. Không chạy lệnh này để thử trên dữ liệu thật.

## C13 · Donate qua payOS

Đặt `PAYOS_CLIENT_ID`, `PAYOS_API_KEY` và `PAYOS_CHECKSUM_KEY` trong .env của Core. Thiếu một giá trị, API donate trả 503. Bật `JOBS_ENABLED=true` để theo dõi đơn và cấu hình ADMIN_IDS để nhận thông báo. C13 dùng lại job và delivery của Core. Không cần migration mới.

Chạy `docker compose up -d --pull always --wait` để cài SDK và nạp cấu hình. Xem [POST /v1/donations](docs/api/donations.md) và [luồng kiểm tra đơn](docs/components/payment.md). Gọi API khi cấu hình khóa thật sẽ tạo đơn payOS thật. Để thử bằng payOS giả lập và PostgreSQL tạm, chạy lệnh sau.

```bash
PYTEST_ADDOPTS=tests/test_payments.py make test-db
```

## Xem log giao tiếp với trường

Mặc định Core ghi JSON ở mức INFO. Để xem các lần gọi trường, đăng nhập, session và dự báo, chạy lệnh sau trong một terminal rồi gọi API ở terminal khác.

```sh
docker compose logs -f --no-log-prefix core |
  jq -Rc 'fromjson? | select((.event // "") | test("^(uth|weather)\\."))'
```

Để xem cả request vào Core và các lần gọi ra ngoài, lấy `meta.trace_id` hoặc header `X-Trace-Id` từ phản hồi rồi thay giá trị bên dưới.

```sh
docker compose logs --no-log-prefix core |
  jq -Rc --arg id 'TRACE_ID' 'fromjson? | select(.trace_id == $id)'
```

| Sự kiện | Cách đọc |
|---|---|
| `uth.request.completed`, `uth.request.failed` | Mỗi lần gửi HTTP, kể cả redirect. `transport` cho biết thư viện mạng. `duration_ms` của HTTPX tính tới lúc nhận header, curl_cffi tính tới lúc nhận xong body hoặc gặp lỗi. `upstream_status` là mã HTTP khi đã nhận phản hồi. HTTP thành công vẫn có thể gặp lỗi khi đọc dữ liệu. |
| `uth.request.join` | Dùng chung lượt tra tháng Moodle đang chạy. Lượt tra sau khi hoàn tất sẽ gọi lại trường. |
| `uth.request.skipped` | Core đang chờ xác minh Moodle, chưa gửi request. `retry_after` tính bằng giây. |
| `uth.access.denied` | Trường trả 403 hoặc challenge. |
| `uth.login.completed`, `uth.login.failed` | Kết quả xác thực sau khi xử lý phản hồi. |
| `uth.session.hit` | `source=database` khi lấy phiên Portal từ PostgreSQL, `source=memory` khi dùng lại phiên trong RAM. |
| `uth.session.join`, `uth.session.miss` | Đang chờ tác vụ lấy phiên của request khác hoặc không có phiên hợp lệ. Tác vụ chung giữ trace của request khởi tạo. |
| `uth.session.refresh`, `uth.session.revoked`, `uth.request.retry` | Bắt đầu làm mới, đã thu hồi phiên hoặc thử đọc lại sau khi phiên bị từ chối. |
| `weather.request.completed`, `weather.request.failed`, `weather.cache.hit` | Tra dự báo theo cơ sở. Cache có thể chứa kết quả rỗng trong 60 giây. |
| `http.completed` | Tổng thời gian Core xử lý. Với /healthz và /readyz, HTTP 200 chỉ xuất hiện khi đặt LOG_LEVEL=DEBUG. |

Khi lấy lịch tuần, `schedule.week` có thể đi kèm `schedule.day` để bổ sung giờ thiếu. Riêng `operation=status`, Portal trả 401 vẫn xác nhận được kết nối vì phép kiểm tra không gửi phiên.

## C14 · Quản trị và góp ý

Cấu hình `ADMIN_IDS` theo từng client. Ví dụ với client telegram, đặt `ADMIN_IDS={"telegram":["123456"]}`. Bật `JOBS_ENABLED=true` để worker xử lý các lệnh quản trị. Quét lịch và deadline cần `ENCRYPTION_KEY`, cập nhật thời tiết cần `WEATHER_API_KEY`. C14 dùng các bảng hiện có.

Xem [API quản trị](docs/api/admin.md) và [góp ý](docs/api/feedback.md). Lệnh quét và broadcast có thể đưa tin thật vào hàng đợi của toàn bộ client.

## Telegram v2

Xem [kế hoạch, cấu hình bot và hướng dẫn chạy thử](docs/components/telegram.md). Frontend aiogram 3 chạy độc lập qua REST và SSE. Compose mặc định chạy cả Core và Telegram. Dùng riêng một bot và client thử nghiệm trước khi chuyển production.
