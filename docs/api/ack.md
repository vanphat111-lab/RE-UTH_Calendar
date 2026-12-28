# ACK và kết quả giao tin

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

PUT /v1/deliveries/{id}/result dùng chính REST Core. Chỉ ACK thành công khi nền tảng nhận đủ các phần của tin. Không suy diễn người dùng đã đọc. Ba body thay thế nhau cho một lần thử.

```json
{"attempt_id":"cf536a15-9ea2-4a38-81b8-2624227b19b1","status":"DELIVERED"}
```

```json
{"attempt_id":"cf536a15-9ea2-4a38-81b8-2624227b19b1","status":"RETRYABLE_FAILURE","error":{"code":"RATE_LIMITED","retry_after":30}}
```

```json
{"attempt_id":"cf536a15-9ea2-4a38-81b8-2624227b19b1","status":"PERMANENT_FAILURE","error":{"code":"RECIPIENT_UNREACHABLE"}}
```

```mermaid
stateDiagram-v2
  [*] --> PENDING
  PENDING --> IN_FLIGHT
  IN_FLIGHT --> DELIVERED
  IN_FLIGHT --> RETRY_WAIT
  RETRY_WAIT --> IN_FLIGHT
  IN_FLIGHT --> FAILED
  IN_FLIGHT --> IN_FLIGHT
  PENDING --> EXPIRED
  RETRY_WAIT --> EXPIRED
  IN_FLIGHT --> EXPIRED
```

Khóa hoặc cập nhật có điều kiện theo client, delivery, attempt và trạng thái. Trả 204 cho kết quả hợp lệ hoặc lặp giống lần hiện hành đã ghi, 409 nếu attempt cũ hoặc kết quả mâu thuẫn, 404 ngoài phạm vi, 422 sai payload. Giữ kết quả gần nhất để so sánh. Mất HTTP response thì retry PUT cùng attempt, tránh gửi lại Telegram.

Lease 60 giây, tối đa 5 lần, backoff có jitter và tôn trọng retry_after. Kiểm tra hạn tin trước khi gửi lại. Khi tin dài cần chia phần, theo dõi phần đã gửi và đặt timeout phù hợp. Crash sau Telegram success trước khi lưu ACK có thể gây trùng. Chấp nhận giao lại trong giới hạn retry, không hứa exactly-once.

C12 sẽ xử lý riêng retention.requested, phân biệt lỗi bị chặn với RECIPIENT_UNREACHABLE chung. Áp dụng [quy tắc ba lần bị chặn](../components/retention.md) trước khi kết thúc delivery. Không dùng tổng attempts để suy ra số lần bị chặn. Xem [đề xuất payload](../operations/proposals.md).

C09 nhận ACK muộn nếu tin còn hạn và attempt vẫn đang IN_FLIGHT. Khi cấp attempt mới, ACK cũ trả 409. Scheduler chuyển tin quá hạn sang EXPIRED và tin hết lease lần cuối sang FAILED. error.code dài 1–64 ký tự ASCII gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang. retry_after là số giây nguyên từ 0 đến 2147483647, mặc định 0.
