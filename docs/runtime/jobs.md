# Async worker nội bộ và phục hồi

[← Mục lục](../README.md) · uthCalendar / Runtime và lịch chạy

Dùng TaskGroup quản lý coroutine, Queue hữu hạn hoặc Event đánh thức, kích thước nhóm giới hạn đồng thời. PostgreSQL là nguồn trạng thái bền vững. Request tương tác đi thẳng tới use case có timeout. Không tạo process Celery, Beat, Flower hay broker Redis.

1. Tạo job có khóa chống trùng trong transaction. Chỉ báo thức sau commit. Recovery loop lấy việc bị bỏ lỡ.
2. Claim việc đến hạn bằng transaction ngắn với FOR UPDATE SKIP LOCKED, tăng attempts, ghi PROCESSING và lease_until rồi commit.
3. Làm HTTP ngoài transaction. Mỗi coroutine dùng AsyncSession riêng. Kiểm tra quyền sở hữu lease khi kết thúc. Dùng attempts kết hợp lease để tránh ghi đè sau khi việc được nhận lại.
4. Ghi COMPLETED hoặc PENDING với run_at mới. Lỗi vĩnh viễn hay hết lượt chuyển FAILED. Thu hồi PROCESSING quá lease. Worker dùng run_at để retry, không lồng thêm vòng retry trong handler.
5. Cô lập exception từng job, cho phép cancellation truyền ra. SIGTERM dừng scheduler và claim, chờ có giới hạn, trả việc hoặc để lease hết, đóng pool, HTTP và flush log.

Không đưa session hoặc password vào job. Các bảng calendar_scan_jobs, calendar_events và notification_deliveries đã sở hữu từng luồng riêng. Không ghi thêm một bản trùng vào background_jobs.

## C08 trong Core

- `app.state.jobs.enqueue(job)` tạo việc độc lập. Để ghi cùng transaction nghiệp vụ, dùng `PostgresJobs.insert(conn, job)` rồi gọi `worker.wake.set()` sau commit. Khóa trùng không ghi đè payload hoặc trạng thái. Mỗi lần chạy cần khóa mới, ổn định khi gửi lại.
- Worker chỉ nhận các loại đã đăng ký, tối đa 4 việc mỗi nhóm. Kiểm tra lại sau 5 giây khi rảnh. Hạn thuê 60 giây, handler có tối đa 48 giây. Khi tắt Core, dừng lập lịch và nhận thêm việc, chờ tối đa 10 giây trước khi hủy nhóm đang chạy.
- Mặc định tối đa 3 lần nhận. Lỗi tạm thời lùi 5, 10 giây, tăng gấp đôi tới tối đa 300 giây nếu cấu hình nhiều lần hơn. PermanentFailure kết thúc ngay. Mất lease ở lần cuối chuyển FAILED khi worker quét lại. Log và last_error chỉ ghi tên loại lỗi.
- Điều kiện ghi trạng thái gồm id, PROCESSING, attempts, lease_until và giờ máy chủ DB. Nếu mất lease, log job.lease_lost. Tác động ngoài DB có thể xảy ra nhiều lần khi tiến trình chết giữa xử lý và ghi kết quả. Handler phải chịu được chạy lặp. Hai handler hiện tại là dọn theo expires_at và tải lại dự báo theo cơ sở.
- Dùng JOBS_ENABLED=false khi cần tạm dừng cả cron và worker. Các job đã ghi vẫn ở PostgreSQL. Không ghi mật khẩu, cookie hoặc khóa API vào payload.
