# UTH Integration

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Gộp trong Core. Tách portal, course, thnn, sessions, transport, models và exceptions. Không phụ thuộc Telegram, ORM nghiệp vụ hay Caldera.

## Luồng xử lý

Tái sử dụng kết nối, cô lập phiên từng tài khoản. Gộp request đang chạy theo users.id, account, nguồn, phạm vi và tham số. Giới hạn hàng đợi, tốc độ và concurrency. Ưu tiên tương tác nhưng vẫn cấp lượt nền.

## Điều kiện kiểm thử

Timeout và 429 phải giảm tải, tôn trọng Retry-After. Proxy chỉ là cấu hình đường truyền. Không xoay IP để vượt giới hạn. Không coi dữ liệu lỗi là danh sách trống.

## Phạm vi C04

Đối chiếu [Portal App](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/uthMobile.py), [Moodle](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/courseService.py) và [Fernet](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/utils.py).

Mỗi lần đăng nhập có cookie jar riêng. Lifespan đóng các pool khi Core dừng. Portal dùng HTTPX. Course và THNN mỗi nguồn có một pool curl_cffi 0.15.0 cho đăng nhập, lấy sesskey, gọi lịch theo tháng và kiểm tra trạng thái. HTTPX vẫn đóng gói request, quản lý cookie theo user và kiểm tra redirect từng bước. Pool libcurl không lưu cookie giữa các request và không tự theo redirect. MoodleTransport mặc định dùng cấu hình Chrome của curl_cffi.

Khi Moodle trả `cf-mitigated: challenge`, Core dừng gọi nguồn đó trong ít nhất 60 giây trên tiến trình hiện tại, tôn trọng Retry-After dài hơn. Mọi user của nguồn đó cùng chờ. Log `uth.request.skipped` cho biết thời gian còn lại. HTTP 403 không kích hoạt đăng nhập lại. Mã 401 và lỗi phiên Moodle rõ ràng vẫn làm mới phiên một lần. Không có retry tự động khi hết thời gian chờ. Lần gọi tiếp theo do client khởi tạo.

Giới hạn UTH_CONCURRENCY mặc định 3 lượt mỗi nguồn, timeout mặc định 15 giây, riêng Moodle login lần lượt 20, 25 và 20 giây, tổng thời gian chờ 45 giây. 429 HTTP và 429 trong JSON Portal áp dụng Retry-After cho nguồn tương ứng. Không tự gửi lại credentials. Redirect Moodle ra ngoài origin bị từ chối.

Portal nhận verification tùy chọn từ luồng xác minh hợp lệ. Các trường thiết bị trong JSON giữ giá trị của uthMobile.py tại 989aeae, độc lập với môi trường Docker. Khi gặp challenge hoặc OTP, trả VERIFICATION_REQUIRED hoặc OTP_REQUIRED cho caller. Chưa có giao diện xác minh. Cần kiểm chứng trường bắt buộc, thiết bị và phản hồi thật bằng tài khoản được phép trước khi triển khai. Fixture tổng hợp không xác nhận khả năng đăng nhập production. Chuẩn hóa model nghiệp vụ lịch và deadline thuộc C06, C07.

## Đối chiếu giao thức với main của UTH_Calendar

Mốc 989aeae có [API UTH Android](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/docs/API_UTH_ANDROID.md) và [API Knowledge, mục Moodle](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/docs/API_KNOWLEDGE.md). Dùng endpoint Android cho lịch Portal. Không trộn đường dẫn web và mobile.

| Luồng nội bộ | Hành vi cần giữ |
|---|---|
| Portal login | Tạo deviceId ổn định theo external_id cũ và username.casefold(). Đọc token cấp cao nhất. Khi nạp phiên lấy hạn sớm hơn giữa exp và expires_at. |
| schedule | Gọi ngay với ngày chọn, tuan với thứ Hai, thang với ngày đầu tháng. Ngày truy vấn ISO. Chỉ coi danh sách rỗng là nghỉ khi success=true và body hợp lệ. |
| week | Bổ sung tuGio từ lịch ngày khi mã lớp và cặp tiết khớp duy nhất một giờ bắt đầu. Lỗi tra cứu bổ sung vẫn giữ lịch tuần. Dữ liệu tuần đã bổ sung chỉ dùng hiển thị. |
| months | Course và THNN dùng cookie, sesskey, POST /lib/ajax/service.php theo danh sách tháng. Giữ response riêng cho từng tháng để C11 kiểm tra coverage trước khi đồng bộ. |
| deadlines | Nhận datetime có múi giờ trường. Lấy đủ các tháng, lọc timesort gồm cả hai đầu, giữ ID xuất hiện đầu tiên và sắp tăng theo thời gian. |
| Phiên bị từ chối | Portal 401 hoặc Moodle báo hết phiên thì làm mới và đọc lại đúng một lần. Thất bại lần hai thu hồi phiên. Challenge và 429 không kích hoạt login lại. |

Các hàm nằm trong app.state.uth_calendar khi có ENCRYPTION_KEY. C06 và C07 dùng chung adapter này cho lịch và deadline. Không gọi trường trong CI.

### Khác biệt cần kiểm tra trước khi chạy thật

- Portal dùng HTTPX. JSON đăng nhập giữ deviceModel 2412DPC0AG, deviceName onyx, deviceVersion 15, platform Android và versionApp 2.0.26. Các request Portal dùng chung User-Agent. Thư viện mạng vẫn khác bản cũ. Không gửi hằng CAPTCHA cũ. Chưa có luồng tương tác để giải OTP hoặc challenge. Cần xác nhận khả năng đăng nhập qua kênh được UTH hỗ trợ.
- Trạng thái tạm ngừng login sai mật khẩu hoặc OTP được giữ trong RAM theo revision của liên kết. Challenge tạm ngừng 300 giây. Restart hoặc loại khỏi cache có thể làm mất trạng thái này. Giới hạn 429 hiện áp dụng theo nguồn.
- Khi Moodle thiếu tháng hoặc trả lỗi không liên quan xác thực, deadlines báo lỗi thay vì âm thầm bỏ tháng. Không suy ra mất sự kiện từ phản hồi thiếu.

## Đối chiếu Course và THNN với courseService.py

Cả hai nguồn dùng [moodle.py](../../src/uth_core/integrations/uth/moodle.py). Core chọn host theo Provider và giữ phiên riêng theo users.id và nguồn.

| Bước ở bản cũ | Điểm thực thi trong Core |
|---|---|
| scanAllMoodleDeadlines | Từ C07.1, Deadlines.read quét Course và THNN song song. Lỗi riêng từng nguồn vẫn có kết quả độc lập. |
| getValidCourseSession | Sessions.get dùng lại cookie và sesskey trong RAM tối đa 7200 giây, đến hạn cookie nếu sớm hơn. |
| fetchMoodleSession | moodle.login đọc form, gửi thông tin đăng nhập rồi lấy sesskey từ trang môn học. Chỉ cho phép chuyển hướng cùng origin. |
| prepareMonthlyPayload | prepare_window và monthly_payload chọn các tháng từ ngày bắt đầu tới tháng chứa thời điểm kết thúc. |
| _request_calendar | request_calendar dùng cookie và sesskey của đúng nguồn để lấy các tháng trong một POST. |
| getDeadlineMessages | deadline_events lọc timesort gồm hai đầu, giữ lần xuất hiện đầu tiên theo ID và sắp tăng theo thời gian. API trả giờ gốc, không trừ 30 phút như giao diện Telegram cũ. |
| scanAllDeadlines | UthCalendar._read làm mới một lần khi Moodle trả trang đăng nhập, HTTP 401 hoặc mã hết phiên. Khi thiếu dữ liệu, gặp 403 hoặc challenge, Core báo lỗi nguồn và không gửi lại mật khẩu. |

Chạy demo qua route thật của Core với phản hồi Moodle giả lập trong bộ nhớ. Test gọi hai lượt, mô phỏng Course trả lại form đăng nhập ở lượt hai và kiểm tra THNN vẫn dùng phiên ban đầu. Không cần .env, tài khoản trường hay PostgreSQL.

```sh
uv run --locked pytest -q -s tests/test_moodle_transport.py::test_course_thnn_demo
```
