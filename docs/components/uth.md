# UTH Integration

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Gộp trong Core. Tách portal, course, thnn, sessions, transport, models và exceptions. Không phụ thuộc Telegram, ORM nghiệp vụ hay Caldera.

## Luồng xử lý

Tái sử dụng kết nối, cô lập phiên từng tài khoản. Gộp request đang chạy theo users.id, account, nguồn, phạm vi và tham số. Giới hạn hàng đợi, tốc độ và concurrency. Ưu tiên tương tác nhưng vẫn cấp lượt nền.

## Điều kiện kiểm thử

Timeout và 429 phải giảm tải, tôn trọng Retry-After. Proxy chỉ là cấu hình đường truyền. Không xoay IP để vượt giới hạn. Không coi dữ liệu lỗi là danh sách trống.

## Phạm vi C04

Đối chiếu [Portal App](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/uthMobile.py), [Moodle](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/courseService.py) và [Fernet](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/utils.py).

Mỗi lần đăng nhập có cookie jar riêng, dùng chung pool HTTP do lifespan đóng. Giới hạn UTH_CONCURRENCY mặc định 3 lượt mỗi nguồn, timeout HTTP 15 giây, tổng thời gian chờ 45 giây. 429 HTTP và 429 trong JSON Portal áp dụng Retry-After cho nguồn tương ứng. Không tự gửi lại credentials. Redirect Moodle ra ngoài origin bị từ chối.

Portal nhận verification tùy chọn từ luồng xác minh hợp lệ. Không dùng hằng CAPTCHA hoặc thông tin thiết bị Android giả. Khi gặp challenge hoặc OTP, trả VERIFICATION_REQUIRED hoặc OTP_REQUIRED cho caller. Chưa có giao diện xác minh. Cần kiểm chứng trường bắt buộc, thiết bị và phản hồi thật bằng tài khoản được phép trước khi triển khai. Fixture tổng hợp không xác nhận khả năng đăng nhập production. Parser lịch và deadline thuộc C06, C07.
