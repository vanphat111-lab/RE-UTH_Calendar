# Async worker nội bộ và phục hồi

[← Mục lục](../README.md) · uthCalendar / Runtime và lịch chạy

Dùng TaskGroup quản lý coroutine, Queue hữu hạn hoặc Event đánh thức, Semaphore giới hạn đồng thời. PostgreSQL là nguồn trạng thái bền vững. Request tương tác đi thẳng tới use case có timeout. Không tạo process Celery, Beat, Flower hay broker Redis.

1. Tạo job có khóa chống trùng trong transaction. Chỉ báo thức sau commit. Recovery loop lấy việc bị bỏ lỡ.
2. Claim việc đến hạn bằng transaction ngắn với FOR UPDATE SKIP LOCKED, tăng attempts, ghi PROCESSING và lease_until rồi commit.
3. Làm HTTP ngoài transaction. Mỗi coroutine dùng AsyncSession riêng. Kiểm tra quyền sở hữu lease khi kết thúc. Dùng attempts kết hợp lease để tránh ghi đè sau khi việc được nhận lại.
4. Ghi COMPLETED hoặc PENDING với run_at mới. Lỗi vĩnh viễn hay hết lượt chuyển FAILED. Thu hồi PROCESSING quá lease. Tenacity chỉ dùng retry ngắn cho thao tác an toàn, tránh nhân số lần thử.
5. Cô lập exception từng job, cho phép cancellation truyền ra. SIGTERM dừng scheduler và claim, chờ có giới hạn, trả việc hoặc để lease hết, đóng pool, HTTP và flush log.

Không đưa session hoặc password vào job. Các bảng calendar_scan_jobs, calendar_events và notification_deliveries đã sở hữu từng luồng riêng. Không ghi thêm một bản trùng vào background_jobs.
