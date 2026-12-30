# Telegram v2

[← Mục lục](../README.md) · [REST](../api/index.md) · [SSE](../api/sse.md)

## Kế hoạch triển khai

| Bước | Phạm vi | Tiêu chí nghiệm thu |
|---|---|---|
| T01 | C10, C14 và hợp đồng SSE | Một đợt deadline có cả Course và THNN, giữ được lỗi từng nguồn và đọc được tin cũ |
| T02 | Frontend aiogram 3, HTTPX và bộ hiển thị | Lịch ngày, tuần, deadline dùng chung định dạng khi tra cứu và khi nhận SSE. Escape HTML và kiểm tra link |
| T03 | Điều hướng, hội thoại, quyền | Bàn phím chính theo liên kết, nút con inline, tên nút cũ, /cancel, tài khoản, thông báo, Calendar, donate, feedback, admin |
| T04 | Giao tin | Một stream cho client, ACK sau phần cuối, khôi phục tiến độ khi retry, xử lý chặn bot và quá giới hạn |
| T05 | Docker và kiểm thử | Tách tiến trình Telegram khỏi Core. Chạy test giả lập trước khi dùng bot thử nghiệm. Không tự kích hoạt polling hoặc broadcast production |

## Nguyên tắc giao diện

- Giữ /start, /login, /help, /feedback. Hôm nay, ngày mai và deadline vào thẳng kết quả. Chỉ hội thoại riêng được đọc dữ liệu cá nhân.
- Tra cứu mới luôn hỏi Core. Bỏ qua lần bấm trùng khi đang xử lý. Sau 0,8 giây hiện đang nhập, sau 2 giây gửi tin chờ im lặng, sau 6 giây cập nhật nếu cần. Sửa tin chờ thành kết quả hoặc lỗi. Nhắc tự động không có tin chờ.
- Một tin tổng quan, tiếp theo mỗi deadline một tin theo hạn tăng dần, trộn hai nguồn. Chỉ tiêu đề chứa link nếu hợp lệ. Tắt preview, một nút hoàn thành hoặc hoàn tác, không phân trang. Tin chi tiết im lặng. Phân biệt hạn trường và mốc khuyến nghị trước 30 phút.
- Lịch buổi trưa và chiều chỉ nhắc phần còn lại. Cờ mute hôm nay độc lập với nhắc ngày mai. Trạng thái hệ thống phản ánh kết nối, không suy ra đăng nhập thành công.
- Xác nhận trước thao tác ảnh hưởng tài khoản, Calendar và broadcast. Tin cũ thiếu nguồn hoặc định danh an toàn hướng dẫn mở lại. Không ghi nội dung riêng, token hay mật khẩu vào log.

## Cấu hình và chạy thử

Tạo bot thử nghiệm riêng. Dùng client thử nghiệm trong CLIENT_TOKENS và ADMIN_IDS. TELEGRAM_CORE_TOKEN là giá trị token của đúng client. TELEGRAM_BOT_TOKEN là token BotFather. Frontend chỉ nhận hai token này cùng các tùy chọn TELEGRAM_*, không cần DATABASE_URL hoặc khóa Fernet. Không chạy hai poller chung bot. Khi chuyển từ webhook cần dừng dịch vụ cũ và gỡ webhook có chủ đích trước.

- TELEGRAM_SSE mặc định false. Bật true để nhận delivery của toàn bộ client, kể cả các tin đã chờ sẵn. Tắt worker Core vẫn có thể còn delivery cũ. Chỉ bật trên dữ liệu thử khi diễn tập.
- TELEGRAM_DONATE mặc định false. Bật khi đã cấu hình payOS và xác định đúng môi trường. Sau xác nhận, bot tạo đơn thật nếu Core có khóa thật.
- JOBS_ENABLED của Core mặc định true. Trước khi test với bản sao có dữ liệu cá nhân, đặt false trong môi trường. Tránh gọi dịch vụ thật bằng cách dùng fixture. Không dùng bot production để thử dữ liệu đã chuyển.
- Docker dùng volume telegram_state. Mỗi môi trường bot dùng volume riêng. SQLite lưu mã nút, chủ sở hữu, nguồn, ID bài và hạn để xử lý callback dài. Mã nút hết hiệu lực sau 7 ngày kể từ mốc muộn hơn giữa lúc tạo và hạn bài. Tiến độ giao tin lưu 7 ngày. Nội dung bài và thông tin đăng nhập không được lưu vào SQLite.
- Hội thoại có hạn 120 giây. Khi restart, thao tác đang nhập cần bắt đầu lại. Bước mật khẩu yêu cầu xóa tin trước khi chuyển tới Core. Không nhập mật khẩu trong nhóm.

Chạy trong project thử nghiệm mới với .env đã cấu hình đủ hai token. Lệnh sau bắt đầu polling Telegram thật và cập nhật danh sách lệnh của bot.

```bash
export COMPOSE_PROJECT_NAME=reuth_telegram_test
export JOBS_ENABLED=false TELEGRAM_SSE=false
docker compose -f docker-compose.yaml -f docker-compose.telegram.yaml --profile telegram up -d --build --wait telegram
docker compose -f docker-compose.yaml -f docker-compose.telegram.yaml --profile telegram logs -f telegram
```

Nếu 8080 bị chiếm hoặc Core đã chạy riêng, có thể chạy frontend bằng Python từ thư mục dự án. Đặt TELEGRAM_CORE_URL tới Core phù hợp với hậu tố /v1/. Mặc định là http://127.0.0.1:8080/v1/.

```bash
PYTHONPATH=src uv run --locked --env-file .env python -m uth_telegram
```

## Kiểm tra trước phát hành

- `make check` kiểm thử dispatcher với Telegram giả, callback, thời điểm hiện tin chờ, lỗi từng nguồn, chặn bot, RetryAfter, phát lại SSE và các nút cũ. `make test-db` kiểm tra Core với PostgreSQL tạm.
- Chỉ một stream cho mỗi client. SSE mở lại sau lỗi có backoff. Với một đợt nhiều bài, frontend gửi tuần tự, ghi số phần đã gửi rồi ACK sau phần cuối. Nếu Telegram nhận tin trước lúc tiến độ được lưu mà tiến trình chết, phần đó có thể bị gửi lại. Nếu mất volume thì mất cả tiến độ và mã nút.
- Cần thử thực tế trên điện thoại trước khi chuyển bot. Kiểm tra hiển thị link, tin im lặng, đổi tài khoản, timeout, quyền admin, kết nối Google/Microsoft/iCloud, thanh toán và hành vi khi chặn bot. Khi nâng cấp, drain các job Moodle cũ trước mốc nhắc mới để tránh hai phiên bản cùng quét một đợt.
- Nút đánh dấu chỉ cập nhật ghi chú cá nhân. Nút cũ thiếu nguồn yêu cầu người dùng quét lại. Hai nguồn có cùng ID vẫn được xử lý độc lập. Các dòng đếm thời gian phản ánh thời điểm tải, người dùng có thể tải lại để xem dữ liệu mới.

## Nội dung thông báo ra mắt đề xuất

Dùng mục Quản trị → Broadcast, xem trước và chỉ xác nhận khi đã sẵn sàng phát hành.

> 🎉 uthCalendar có giao diện mới!
>
> Bạn có thể xem lịch hôm nay ngay từ menu chính. Deadline Course và THNN được xếp chung theo hạn nộp. Chạm tên bài để mở, dùng nút bên dưới để đánh dấu đã xong.
>
> Tài khoản đã liên kết và cài đặt nhắc vẫn được giữ. Dấu hoàn thành và tạm ngưng nhắc trong ngày trước khi chuyển hệ thống được đặt lại. Gõ /start để mở menu mới.
