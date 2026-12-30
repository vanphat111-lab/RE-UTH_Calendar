# Deadline Course và THNN

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Gửi Bearer và X-End-User-Id đã liên kết qua PUT /v1/account. Thiếu liên kết trả 409. GET mặc định lấy 7 ngày tính từ lúc gọi. Có `start_date=YYYY-MM-DD` thì bắt đầu lúc 00:00 theo Asia/Ho_Chi_Minh. `days` từ 1 đến 366 để giới hạn số tháng gửi trong một request Moodle. Tính cả hai đầu khoảng thời gian. Ngày hoặc khoảng không hợp lệ trả 422.

`due_at` lấy từ `timesort` gốc theo múi giờ trường. Quy tắc hiển thị sớm 30 phút của Telegram cũ nằm ngoài API. Mỗi nguồn sắp tăng theo hạn, giữ một mục cho mỗi ID. Chỉ trả URL cùng nguồn, giữ tham số ID điều hướng và loại sesskey.

Mỗi nguồn có status, items hoặc error. Một nguồn lỗi vẫn trả kết quả nguồn kia. PATCH chỉ thay đánh dấu cá nhân. Mỗi lần tra cứu mới lấy dữ liệu từ trường. Chỉ các truy vấn đồng thời có cùng request Moodle và tài khoản mới chia sẻ lượt gọi đang chạy. Dấu mới có thời hạn lưu dự phòng 90 ngày cho tới khi GET gặp lại mục đó và tính lại theo hạn Moodle.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/deadlines` | start_date và days tùy chọn | 200 course, thnn |
| PATCH | `/v1/deadlines/{source}/{id}` | completed boolean | 200 completed |

## Ví dụ trường data

```json
{
  "course": {
    "status": "SUCCESS",
    "items": [
      {
        "id": "12345",
        "title": "Bài tập",
        "course_name": "Lập trình mạng",
        "due_at": "2026-12-27T23:59:00+07:00",
        "completed": false,
        "url": null
      }
    ]
  },
  "thnn": {
    "status": "ERROR",
    "error": {
      "code": "THNN_UNAVAILABLE"
    }
  }
}
```

## Thử trên máy local

Đặt [các biến Bash](quickstart.md) `BASE`, `TOKEN`, `TEST_USER` theo client và user đã liên kết. Lấy giá trị `ID` từ `data.course.items[].id` trước khi chạy PATCH. Đổi `course` thành `thnn` nếu chọn mục từ THNN.

```bash
curl -sS -H "Authorization: Bearer $TOKEN" -H "X-End-User-Id: $TEST_USER" \
  "$BASE/v1/deadlines?start_date=$(TZ=Asia/Ho_Chi_Minh date +%F)&days=14" | jq

curl -sS -X PATCH -H "Authorization: Bearer $TOKEN" -H "X-End-User-Id: $TEST_USER" \
  -H 'Content-Type: application/json' --data '{"completed":true}' \
  "$BASE/v1/deadlines/course/${ID:?Chưa đặt ID}" | jq
```

Đặt `completed` thành `false` để bỏ dấu. PATCH lặp lại giữ nguyên thời điểm đánh dấu ban đầu. Chỉ nhận boolean JSON, không nhận hạn từ client. PATCH không gửi bài hoặc cập nhật trạng thái trên Moodle.

HTTP 200 có thể chứa lỗi của cả hai nguồn. Ví dụ `COURSE_TIMEOUT`, `THNN_INVALID_DATA` hoặc `THNN_RATE_LIMITED`. Chỉ coi nguồn không có deadline khi nhận `SUCCESS` và `items=[]`.
