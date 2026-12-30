# Đồng bộ Caldera

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Hai công tắc portal và deadline. Các giá trị của `provider` là `google`, `microsoft`, `apple`. Google và Microsoft dùng OAuth, Apple dùng email và mật khẩu ứng dụng. Giữ luồng chọn tài khoản rồi chọn lịch, xác nhận xóa và trạng thái cleanup. Không tạo feed ICS.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| GET | `/v1/calendar` | Trạng thái | 200 sources, connected, delete_pending, last_synced_at |
| PATCH | `/v1/calendar/sources` | portal và/hoặc deadline boolean | 200 sources |
| POST | `/v1/calendar/connect/{provider}` | Bắt đầu kết nối theo provider | 200 URL cấp quyền hoặc trạng thái liên kết |
| GET | `/v1/calendar/accounts` | Tài khoản đã kết nối | 200 accounts[] |
| GET | `/v1/calendar/accounts/{id}/calendars` | ID tài khoản | 200 calendars[] |
| PUT | `/v1/calendar/destinations/{id}` | ID tài khoản và body calendar_id | 204 |
| POST | `/v1/calendar/sync` | Đồng bộ nguồn đang bật | 202 ACCEPTED |
| DELETE | `/v1/calendar` | Xóa sự kiện và ngắt kết nối | 202 delete_pending |
| GET | `/v1/calendar/cleanup` | Đọc tiến độ dọn | 200 trạng thái |

## Ví dụ trường data

```json
{
  "sources": {
    "portal": true,
    "deadline": true
  },
  "connected": true,
  "delete_pending": false,
  "last_synced_at": null
}
```

DELETE /v1/calendar cần xác nhận rõ phạm vi xóa cả sự kiện đồng bộ trên lịch đích cũ. Đây là thao tác riêng, độc lập với xóa user. Xem [Caldera Lite](../components/calendar.md).

## Dùng thử với Bash

Tiếp tục với BASE và headers từ [bước chuẩn bị Bash](quickstart.md) (cần jq). Lấy id tài khoản từ accounts và providerCalendarId từ calendars. Core chỉ liệt kê lịch ghi được. selected cho biết đích đang bật.

```bash
curl -sS "${headers[@]}" "$BASE/v1/calendar/accounts"
read -r -p 'Account UUID: ' ACCOUNT
curl -sS "${headers[@]}" "$BASE/v1/calendar/accounts/$ACCOUNT/calendars"
read -r -p 'providerCalendarId: ' DEST
curl -i "${headers[@]}" -X PUT "$BASE/v1/calendar/destinations/$ACCOUNT" \
  -d "$(jq -nc --arg id "$DEST" '{calendar_id:$id}')"
curl -sS "${headers[@]}" -X PATCH "$BASE/v1/calendar/sources" -d '{"portal":true,"deadline":true}'
curl -sS "${headers[@]}" -X POST "$BASE/v1/calendar/sync"
```

PATCH chỉ cập nhật cờ được gửi. Bật nguồn tạo yêu cầu quét. Tắt nguồn giữ sự kiện đã đồng bộ. Đặt `JOBS_ENABLED=true` để chạy quét và đẩy sự kiện, kể cả khi đồng bộ thủ công. POST sync trả 202 khi ghi yêu cầu, kể cả trong giờ bảo trì. GET calendar trả connected khi có tài khoản từ Caldera. last_synced_at là mốc Caldera chấp nhận batch gần nhất.

Google và Microsoft dùng POST connect không body. Riêng Apple cần JSON gồm email và app_specific_password. Core chuyển tiếp tới Caldera, không lưu mật khẩu. Chỉ gọi DELETE /v1/calendar sau khi người dùng xác nhận xóa các sự kiện do Caldera quản lý ở mọi đích. Khi đang dọn, GET cleanup cho biết tiến độ. Có thể kết nối lại tài khoản bị mất quyền để Caldera dọn tiếp.

## Ví dụ Google OAuth

Sau khi cấu hình [callback và URL quay lại](../operations/deployment.md), dùng các biến từ [quickstart](quickstart.md).

```bash
curl -sS -X POST "${headers[@]}" "$BASE/v1/calendar/connect/google"
```

Mở `data.url` cho đúng người dùng. Khi trình duyệt về frontend, gọi lại `GET /v1/calendar/accounts` để nhận ID đã liên kết. Không ghi URL cấp quyền vào log.

Ví dụ người dùng chọn lịch có `providerCalendarId` là `primary`. UUID trên đường dẫn là `accounts[].id`.

```http
PUT /v1/calendar/destinations/7e070f85-4891-4d84-8c26-3d0ae1c4317a HTTP/1.1
Authorization: Bearer <token>
X-End-User-Id: demo-001
Content-Type: application/json

{"calendar_id":"primary"}
```

Thành công trả 204. Luôn dùng ID từ kết quả thực tế, không gán cố định `primary`.
