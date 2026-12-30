# Dữ liệu trả về và cách dùng ID

[API v1](index.md) · [Ví dụ gọi API](quickstart.md) · [OpenAPI](../../schemas/openapi.yaml) · [Sơ đồ DB nội bộ](../db/index.md)

Các ví dụ dưới đây dùng dữ liệu giả. Trừ khi có ghi chú, JSON minh họa trường `data` của phản hồi thành công. Thời điểm có múi giờ theo RFC 3339. Khi hiển thị ngày học, quy đổi về `Asia/Ho_Chi_Minh` trước khi tách ngày. Giữ nguyên giá trị ID và timestamp dùng cho đối chiếu.

## Chọn đúng khóa

| Giá trị | Lấy từ đâu | Dùng ở đâu |
|---|---|---|
| `client_id` | Tên do quản trị viên đặt trong `CLIENT_TOKENS` | Core suy ra từ Bearer, không gửi thêm trường này |
| `external_id` | ID người dùng đã xác thực bên ứng dụng | Header `X-End-User-Id`. Giữ dạng chuỗi kể cả `"0007"` |
| `updated_at` | GET account | Giữ nguyên để gửi `X-Account-Revision` khi xóa sau xác nhận |
| `source` và `id` | Nhánh `course` hoặc `thnn` cùng `items[].id` | Đánh dấu bài tập theo đúng cặp, kể cả khi hai nguồn trùng ID |
| `accounts[].id` | GET calendar/accounts | UUID trong đường dẫn lấy lịch và chọn đích |
| `calendars[].providerCalendarId` | GET danh sách lịch của một tài khoản | Giá trị `calendar_id` trong JSON chọn đích |
| `request_id` | Payload `retention.requested` | Xác nhận giữ hoặc xóa tài khoản theo đúng yêu cầu |
| `job_id` | Phản hồi 202 của lệnh admin | Ghép với `admin.report` |
| `delivery_id`, `attempt_id` | Trường `data` của SSE | ID tin trong đường dẫn ACK, ID lượt thử trong body |
| `trace_id` | `meta`, lỗi hoặc header `X-Trace-Id` | Đối chiếu log, không dùng để xác thực |

## Tài khoản và lịch

[GET account](account.md) có `registered` kiểu boolean và `updated_at` kiểu timestamp hoặc null. Trạng thái đã liên kết không đảm bảo phiên trường còn hiệu lực.

[Lịch tuần](schedules.md) có `start_date`, `end_date` và `days` gồm bảy đối tượng cùng kiểu với lịch ngày. Mỗi ngày có `date` và mảng `classes`. Một phần tử của `classes` có thể thiếu giờ hoặc phòng.

```json
{
  "date": "2027-01-05",
  "classes": [{
    "subject": "Cơ sở dữ liệu",
    "room": null,
    "campus": "CS1",
    "start_time": null,
    "end_time": null,
    "start_period": 2,
    "end_period": 4,
    "suspended": true,
    "course_url": null,
    "weather": null
  }]
}
```

| Trường | Kiểu | Cách hiển thị |
|---|---|---|
| `subject` | string | Tên môn. Escape trước khi ghép HTML |
| `start_time`, `end_time` | string hoặc null | Giờ địa phương `HH:MM`. Khi thiếu giờ, dùng tiết |
| `start_period`, `end_period` | integer hoặc null | Ví dụ trên hiển thị “Tiết 2–4 · Tạm ngưng” |
| `room`, `campus` | string hoặc null | Ẩn phần chưa biết. Không tự suy ra địa điểm |
| `suspended` | boolean | Giữ buổi học và đánh dấu tạm ngưng |
| `course_url` | string hoặc null | Kiểm tra URL trước khi gắn vào tên môn |
| `weather` | object hoặc null | Nếu có, đọc `temperature` (°C), `description` và `icon`. Lịch tuần trả null |

## Deadline và lỗi từng nguồn

[GET deadlines](deadlines.md) có hai nhánh độc lập. Ví dụ một nguồn trả dữ liệu và nguồn kia hết thời gian chờ.

```json
{
  "course": {
    "status": "SUCCESS",
    "items": [{
      "id": "12345",
      "title": "Báo cáo thực hành",
      "course_name": null,
      "due_at": "2027-01-08T23:59:00+07:00",
      "completed": false,
      "url": null
    }]
  },
  "thnn": {"status": "ERROR", "error": {"code": "THNN_TIMEOUT"}}
}
```

Hiển thị bài của Course kèm cảnh báo THNN. Chỉ kết luận một nguồn không có bài khi `status=SUCCESS` và `items=[]`. Khi gộp danh sách, lưu tên nhánh cùng mỗi bài rồi sắp theo thời điểm `due_at`. `completed` là dấu cá nhân. `course_name` và `url` có thể null.

Ví dụ đánh dấu bài trên bằng `PATCH /v1/deadlines/course/12345`. Body và phần `data` trả về đều có dạng sau.

```json
{"completed":true}
```

## Đồng bộ lịch và thông báo

- [Cài đặt](notifications.md) dùng hai cờ boolean `schedule_enabled`, `deadline_enabled` và `schedule_muted_date` dạng ngày hoặc null. Chỉ gửi cờ muốn đổi trong PATCH.
- [Calendar](calendar.md) dùng `sources.portal`, `sources.deadline` độc lập với nhắc nhở. `connected` cho biết đã có tài khoản ngoài. Kiểm tra `selected` trên từng lịch để xác định đích ghi.
- `POST /v1/calendar/sync` trả HTTP 202 với `{"status":"ACCEPTED"}` trong `data`. `last_synced_at` cho biết thời điểm Caldera nhận batch. Để xác minh lịch đã cập nhật, kiểm tra giao sự kiện ở Caldera và lịch đích.
- [SSE](sse.md) có `recipient_id` thuộc client đang kết nối. Dùng `delivery_id` chống gửi trùng. Khi phát lại, `attempt_id` có thể đổi. Không lấy dòng `id:` của SSE làm UUID tin. Xem [tất cả payload](events.md) và [ba mẫu ACK](ack.md).
