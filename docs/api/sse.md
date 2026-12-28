# SSE và phục hồi kết nối

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

GET /v1/events/stream dùng Bearer của client, Accept text/event-stream, Cache-Control no-cache. Frontend mở một stream chung và phân phối theo recipient_id. Core lọc theo client đã xác thực. Tắt buffering ở proxy nếu có. Không giữ transaction DB trong vòng đời stream.

```text
id: 18492
event: schedule.reminder
data: {"delivery_id":"ae65e230-262b-42dd-a6cc-582bc3bd5629","attempt_id":"cf536a15-9ea2-4a38-81b8-2624227b19b1","recipient_id":"123456789","schema_version":1,"created_at":"2026-12-24T05:00:00+07:00","expires_at":"2026-12-24T12:00:00+07:00","trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","payload":{"date":"2026-12-24","classes":[],"allow_mute":true}}

: heartbeat

```

Kết thúc mỗi frame bằng dòng trống. id là stream_id của delivery, delivery_id giữ nguyên, attempt_id đổi khi retry. expires_at có thể null. Heartbeat mỗi 20 giây. Client reconnect từ 1 tới 30 giây với jitter và gửi Last-Event-ID nếu có. ID có thể lặp khi phát lại. Không bỏ qua bản ghi chưa ACK chỉ vì ID nhỏ hơn cursor. DB quyết định việc cần phát lại sau lease.

Mỗi client có một stream trong một tiến trình Core. Kết nối trùng trả 409, Accept không phù hợp trả 406. Triển khai một replica và một worker. Core lấy từng tin từ PostgreSQL, tối đa 16 tin còn lease chờ ACK mỗi client. Khi có tin mới hoặc ACK, Core đánh thức stream và kiểm tra DB định kỳ mỗi 2 giây khi rảnh. Ngắt kết nối giải phóng stream, các tin chưa ACK chờ hết lease để phát lại.

Xem [payload](events.md) và [kết quả giao tin](ack.md).
