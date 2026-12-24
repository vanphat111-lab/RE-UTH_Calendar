# Migration, cutover và rollback

[← Mục lục](../README.md) · uthCalendar / Vận hành và bàn giao

1. Chốt commit nguồn, snapshot database và TTL Redis. Ghi số lượng user, trạng thái thông báo, retention, dữ liệu đang chờ, phiên và UID. Xác minh restore trên môi trường riêng với quyền truy cập giới hạn.
2. Tạo bảng và cột mới bằng Alembic. Lập mapping chat_id dạng text sang cặp telegram và external_id. Không ép về số. Xác minh kiểu thời gian TIMESTAMP cũ theo timezone phiên DB trước khi chuyển sang TIMESTAMPTZ.
3. Backfill tài khoản, cờ thông báo, mute trong ngày, ban còn hiệu lực và mốc retention. Kiểm tra giải mã bằng key hiện tại mà không in giá trị. Chuyển phiên Portal còn hiệu lực nếu định dạng tương thích. Course và THNN có thể cache lại.
4. Giữ completed_tasks chưa xác định nguồn trong vùng legacy có kiểm soát. Không nhân đôi trạng thái sang cả hai nguồn. Chạy thử logic dọn trên dữ liệu sao trước khi bật.
5. Bảo toàn external_id, uid, mode, component, version, vị trí sequence, trạng thái published, opt-in, alias, duplicate, coverage, lease và cleanup. Không tái phát hành mọi sự kiện. Không xóa source/ics trước khi chuyển đủ logic.
6. Chạy thử luồng lịch ngày end-to-end trên fixture. Tắt gửi thật và ghi ra hệ thống ngoài ở môi trường đối chiếu. Đối chiếu định dạng, callback cũ và thông báo tự động.
7. Dừng phát sinh công việc cũ, drain hoặc đối soát hàng Celery, giao dịch PayOS và batch pending. Chỉ một poller, một scheduler và một bên gửi thật. Chuyển traffic sau khi đối soát. Gỡ Redis và Celery khi không còn trạng thái cần chuyển.
8. Khi sai lệch user, quyền, UID, gửi trùng hoặc mất dữ liệu, dừng dispatcher mới. Đối chiếu side effect ngoài trước khi rollback. Chỉ trở lại phiên bản cũ trên schema tương thích hoặc phục hồi bản sao có đối soát thay đổi sau cutover. Không replay mù.

Chưa có dữ liệu production để xác nhận key, TTL, timezone, provider đang chạy hay số job chưa hoàn tất.

Với yêu cầu retention cũ, giữ last_confirmed_at và đối chiếu bằng chứng giao thành công. Đề xuất cấp request_id mới và gửi lại nếu thiếu bằng chứng hoặc nút cũ không tương thích. Không suy ra delivered_at từ requested_at. Chưa cho cleanup tự động xử lý các dòng chưa đối soát.
