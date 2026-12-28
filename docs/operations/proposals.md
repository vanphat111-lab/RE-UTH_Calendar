# Đề xuất kỹ thuật cần duyệt

[← Mục lục](../README.md) · Các mục dưới đây là phương án để thử nghiệm. PayOS giữ nguyên.

## P0 · Đã triển khai trong Core, cần đối soát trước production

1. **Ghi nhận giao tin.** Telegram gửi delivered_at trong ACK thành công của retention, lấy mốc Telegram nhận phần cuối. Lưu kết quả cục bộ trước khi retry ACK. Core kiểm tra timestamp và request_id, ghi ACK và cập nhật hạn trong cùng transaction. Khi ACK DELIVERED không kèm timestamp, Core dùng giờ DB tại lần ACK đầu. Thiếu ACK thì giữ user và chưa tính hạn. Giao nhưng chưa đọc vẫn tính hạn.
2. **Chặn bot.** Dùng RETRYABLE_FAILURE với error.code = BOT_BLOCKED riêng cho retention. Core đếm blocked_count trên yêu cầu hiện hành, mỗi attempt chỉ tính một lần. Thử lại sau 1 phút rồi 5 phút. Lần thứ ba khóa user và kiểm tra lại request_id trước khi xóa. Với lỗi hỗn hợp hết lượt, dừng để đối soát. Lưu last_result JSONB đã lọc trên delivery để ACK lặp so sánh được. Kiểm thử crash sau commit trước HTTP 204, kể cả khi xóa đã dọn delivery.
3. **Đợt admin.** Tuần tự hóa request-all theo client. C12 lưu UUID job hiện hành trong request_batch khi nhận lệnh và xóa trường này khi confirm. Worker chỉ phát khi UUID còn khớp. Bỏ qua job cũ chạy muộn hoặc chạy lại. Chỉ tính hạn từ lúc giao thành công yêu cầu mới nhất. Chạy cleanup mỗi 5 phút nếu cần giới hạn độ trễ sau hạn, giữ lượt 06h để tạo yêu cầu.
4. **Đổi MSSV.** Dùng users.id nội bộ làm khóa cho cache, request đang chạy và delivery cá nhân. Cho phép delivery admin ngoài users có user_id null. Kiểm tra ID trước khi phát, hủy nút cũ. Tin đã chuyển cho Telegram có thể đến muộn. Giữ ban còn hiệu lực theo danh tính Telegram qua lần đổi.
5. **Ngắt Caldera.** Trước khi xóa subscription, lưu UUID cũ và tác vụ PAUSE riêng, tách khỏi DELETE đã được xác nhận. Liệt kê và tạm dừng từng đích cũ, retry bằng UUID cũ. Liên kết mới dùng UUID mới và phải opt-in lại. Kiểm tra khả năng thu hồi credential mà vẫn giữ sự kiện trên provider. Tạm dừng đích không chứng minh credential đã bị thu hồi. Chưa bật tự động xóa trên production trước khi kiểm chứng điểm này.

## P1 · Trước khi chạy thử

| Phạm vi | Phương án và điều kiện nghiệm thu |
|---|---|
| SSE | Một stream sống trên mỗi client, trả 409 cho kết nối trùng. Lưu tiến độ từng phần theo delivery_id và số thứ tự. Retry ACK trước khi gửi lại. Đo thời gian gửi để chọn lease. Vẫn có thể trùng nếu crash trước khi lưu kết quả. |
| Caldera | C11 lưu batch trong calendar_subscriptions.pending_batch, tính digest từ danh sách thay đổi đã sắp xếp theo UID. calendar_events giữ trạng thái hiện tại. Mỗi version chỉ thuộc một batch đang chờ. Mất phản hồi thì gửi lại đúng batch. last_synced_at biểu thị Caldera đã nhận. |
| REST | Viết OpenAPI cho 34 operation. Bọc JSON thành công bằng data và meta, ví dụ nghiệp vụ là phần data. Tách 204, SSE và Problem Details. Một Moodle lỗi trả 200 kèm kết quả từng nguồn, cả hai lỗi tạm thời trả 503. |
| Scheduler | Chỉ claim khi còn slot. Giới hạn 4 scan mới mỗi tick và 3 scan đồng thời. Bỏ qua nhắc lịch đã hết hạn, gộp lượt quét bị lỡ. Mô phỏng restart lúc 19h thứ Hai, đo p95 tương tác, tuổi job lâu nhất, pool DB và số 429. |
| Phiên và spam | Gộp refresh theo users.id và provider. Giới hạn cache, nạp phiên theo nhu cầu. Đối chiếu cửa sổ spam cũ trước khi quyết định lưu counter vào DB. |
| Deadline | Giữ quy tắc dọn hiện tại, chạy dry-run trên bản sao. Kiểm tra gia hạn, ID đổi và legacy chưa có nguồn trước khi bật xóa. |
| Vận hành | Chốt phiên bản bằng lockfile. Kiểm tra lọc secret trong log, lỗi và payload job. Thử restore, đối soát Redis và Celery, diễn tập rollback khi đã có giao tin. |

## P2 · Trước bàn giao

Lập bảng đối chiếu từng lệnh, nút, callback và cron với commit gốc. Mỗi dòng có fixture ẩn danh, kết quả mong đợi và test tương ứng. Bổ sung cấu hình mẫu, hướng dẫn khôi phục, thời hạn lưu dữ liệu và quy trình xử lý job lỗi. Ưu tiên chạy xuyên suốt lịch ngày từ Telegram qua Core tới UTH giả lập trước khi mở rộng.
