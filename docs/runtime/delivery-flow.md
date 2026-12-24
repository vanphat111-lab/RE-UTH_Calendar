# Từ lịch chạy tới ACK

[← Mục lục](../README.md) · uthCalendar / Runtime và lịch chạy

```mermaid
sequenceDiagram
  participant T as Telegram frontend
  participant C as Core
  participant D as PostgreSQL
  participant A as Telegram API
  T->>C: GET /v1/events/stream
  Note over C: Tới giờ nhắc lịch
  C->>D: Lấy người nhận và kiểm tra mute
  C->>C: Dùng lại use case lấy lịch
  C->>D: Commit delivery
  C-->>T: SSE schedule.reminder
  T->>A: Gửi tin
  A-->>T: Thành công
  T->>C: PUT kết quả với attempt_id
  C->>D: Cập nhật có điều kiện
  C-->>T: 204
```

REST phục vụ thao tác tay. SSE phù hợp vì chỉ cần đẩy từ Core xuống client đã chủ động mở kết nối. WebSocket có thêm kênh hai chiều nhưng vẫn cần quy ước ACK và phục hồi. Webhook có thể dùng HTTP response làm ACK nhưng frontend phải lắng nghe port. Long polling cần lặp request. Bộ thiết kế chọn SSE và PUT result chung cổng.

Khi mất kết nối sau nhận frame, mở lại stream, ưu tiên thử lại ACK đã biết. Nếu chưa có kết quả, backend cho thuê lại sau timeout. Khi tắt nhắc lịch kiểm tra điều kiện trước phát. Phân biệt luồng này với [đồng bộ Caldera](../components/calendar.md).
