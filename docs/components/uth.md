# UTH Integration

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Gộp trong Core. Tách portal, course, thnn, sessions, transport, models và exceptions. Không phụ thuộc Telegram, ORM nghiệp vụ hay Caldera.

## Luồng xử lý

Tái sử dụng kết nối, cô lập phiên từng tài khoản. Gộp request đang chạy theo users.id, account, nguồn, phạm vi và tham số. Giới hạn hàng đợi, tốc độ và concurrency. Ưu tiên tương tác nhưng vẫn cấp lượt nền.

## Điều kiện kiểm thử

Timeout và 429 phải giảm tải, tôn trọng Retry-After. Proxy chỉ là cấu hình đường truyền. Không xoay IP để vượt giới hạn. Không coi dữ liệu lỗi là danh sách trống.

Mỗi lần đăng nhập có cookie jar riêng. Lifespan đóng các pool khi Core dừng. Portal dùng HTTPX. Course và THNN mỗi nguồn có một pool curl_cffi 0.15.0 cho đăng nhập, lấy sesskey, gọi lịch theo tháng và kiểm tra trạng thái. HTTPX vẫn đóng gói request, quản lý cookie theo user và kiểm tra redirect từng bước. Pool libcurl không lưu cookie giữa các request và không tự theo redirect. MoodleTransport mặc định dùng cấu hình Chrome của curl_cffi.

Khi Moodle trả `cf-mitigated: challenge`, Core dừng gọi nguồn đó trong ít nhất 60 giây trên tiến trình hiện tại, tôn trọng Retry-After dài hơn. Mọi user của nguồn đó cùng chờ. Log `uth.request.skipped` cho biết thời gian còn lại. HTTP 403 không kích hoạt đăng nhập lại. Mã 401 và lỗi phiên Moodle rõ ràng vẫn làm mới phiên một lần. Không có retry tự động khi hết thời gian chờ. Lần gọi tiếp theo do client khởi tạo.

Giới hạn UTH_CONCURRENCY mặc định 3 lượt mỗi nguồn, timeout mặc định 15 giây, riêng Moodle login lần lượt 20, 25 và 20 giây, tổng thời gian chờ 45 giây. 429 HTTP và 429 trong JSON Portal áp dụng Retry-After cho nguồn tương ứng. Không tự gửi lại credentials. Redirect Moodle ra ngoài origin bị từ chối.

Portal nhận verification tùy chọn từ luồng xác minh hợp lệ. Các trường thiết bị trong JSON giữ giá trị của uthMobile.py tại 989aeae, độc lập với môi trường Docker. Khi gặp challenge hoặc OTP, trả VERIFICATION_REQUIRED hoặc OTP_REQUIRED cho caller. Chưa có giao diện xác minh.

| Luồng nội bộ | Hành vi cần giữ |
|---|---|
| Portal login | Tạo deviceId ổn định theo external_id cũ và username.casefold(). Đọc token cấp cao nhất. Khi nạp phiên lấy hạn sớm hơn giữa exp và expires_at. |
| schedule | Gọi ngay với ngày chọn, tuan với thứ Hai, thang với ngày đầu tháng. Ngày truy vấn ISO. Chỉ coi danh sách rỗng là nghỉ khi success=true và body hợp lệ. |
| week | Bổ sung tuGio từ lịch ngày khi mã lớp và cặp tiết khớp duy nhất một giờ bắt đầu. Lỗi tra cứu bổ sung vẫn giữ lịch tuần. Dữ liệu tuần đã bổ sung chỉ dùng hiển thị. |
| months | Course và THNN dùng cookie, sesskey, POST /lib/ajax/service.php theo danh sách tháng. Giữ response riêng cho từng tháng để Calendar kiểm tra phạm vi dữ liệu trước khi đồng bộ. |
| deadlines | Nhận datetime có múi giờ trường. Lấy đủ các tháng, lọc timesort gồm cả hai đầu, giữ ID xuất hiện đầu tiên và sắp tăng theo thời gian. |
| Phiên bị từ chối | Portal 401 hoặc Moodle báo hết phiên thì làm mới và đọc lại đúng một lần. Thất bại lần hai thu hồi phiên. Challenge và 429 không kích hoạt login lại. |

Các hàm nằm trong app.state.uth_calendar khi có ENCRYPTION_KEY. Lịch và deadline dùng chung adapter này. Không gọi trường trong CI.
