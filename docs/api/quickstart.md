# Tích hợp một client với Core

[Danh mục API](index.md) · [Quy ước HTTP](conventions.md) · [Dữ liệu](data.md)

Ví dụ dùng client `demo` và dữ liệu giả. Bạn cần một backend giữ Bearer token, xác thực người dùng của ứng dụng rồi ánh xạ họ sang ID ổn định. Để thử trên máy cá nhân, chạy [Core tối thiểu](../../README.md#chạy-thử-core) trước. Các đoạn Bash bên dưới dùng cùng một terminal.

## 1. Tạo danh tính cho client

Người vận hành cấp một token ngẫu nhiên riêng cho mỗi backend. Hai biến trên Core là chuỗi JSON. Ví dụ cấu trúc sau cần thay bằng token thật do bạn tạo.

```dotenv
CLIENT_TOKENS='{"telegram":"token-rieng-cua-bot","demo":"token-rieng-cua-demo"}'
ADMIN_IDS='{"demo":["demo-admin"]}'
```

Giữ nguyên các client hiện có khi bổ sung client mới. Một client mới không tự thừa hưởng tài khoản, lịch hay quyền admin từ Telegram. Khi dùng Docker, nạp lại cấu hình bằng `docker compose up -d core`. Không cấp file môi trường chung cho bên tích hợp.

## 2. Thử một request không cần mật khẩu UTH

```bash
BASE=http://127.0.0.1:8080
TEST_USER=demo-001
if [[ -z "${TOKEN:-}" ]]; then
  read -rs -p 'Token của demo: ' TOKEN
  echo
fi
headers=(-H "Authorization: Bearer $TOKEN" -H "X-End-User-Id: $TEST_USER" -H 'Content-Type: application/json')
curl -sS -i "${headers[@]}" "$BASE/v1/account"
```

HTTP 200 cho tài khoản chưa liên kết

```json
{
  "data": {"registered": false, "updated_at": null},
  "meta": {"trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"}
}
```

Giữ `BASE` ở địa chỉ gốc, chưa có `/v1`. Header chỉ cần gửi một lần cho mỗi request. Khi phục vụ nhiều người, backend phải lấy ID từ phiên đăng nhập đã xác minh và bỏ header người dùng tự truyền.

## 3. Liên kết tài khoản thử nghiệm

Bước này gọi Portal thật. Chỉ dùng tài khoản được phép và ID thử riêng. Cấu hình `ENCRYPTION_KEY` theo [hướng dẫn triển khai](../operations/deployment.md) trước khi liên kết. **PUT với MSSV khác sẽ thay dữ liệu liên kết hiện tại**. Hiển thị xác nhận cho người dùng trước khi đổi.

Dùng Python 3 và curl để mật khẩu không nằm trong lịch sử lệnh. Python đọc mật khẩu từ terminal và chuyển JSON qua stdin.

```bash
python3 -c '
import getpass, json, sys
print("MSSV", file=sys.stderr)
user = input().strip()
print(json.dumps({"username": user, "password": getpass.getpass("Portal: ")}))
' | curl -sS -X PUT "${headers[@]}" --data-binary @- "$BASE/v1/account"
```

Khi `data.registered=true`, có thể đọc lịch. Nếu cần OTP hoặc xác minh, dừng gửi lại và xem [lỗi tài khoản](account.md).

## 4. Đọc lịch, deadline và cài đặt

```bash
TODAY=$(TZ=Asia/Ho_Chi_Minh date +%F)
curl -sS "${headers[@]}" "$BASE/v1/schedules/day?date=$TODAY"
curl -sS "${headers[@]}" "$BASE/v1/schedules/week?date=$TODAY"
curl -sS "${headers[@]}" "$BASE/v1/deadlines?start_date=$TODAY&days=7"
curl -sS "${headers[@]}" "$BASE/v1/notifications/settings"
```

Đọc [cách xử lý deadline lỗi một phần](data.md) trước khi hiển thị trạng thái rỗng. Mỗi lượt đọc dữ liệu trường có thể cập nhật Calendar nếu người dùng đã bật nguồn.

Ví dụ ghi cấu hình chỉ thay cờ nhắc deadline, giữ nguyên cờ lịch học.

```bash
curl -sS -X PATCH "${headers[@]}" --data '{"deadline_enabled":true}' \
  "$BASE/v1/notifications/settings"
```

Xem [cách đánh dấu bài tập](deadlines.md) và [chọn lịch đích](calendar.md). Các lệnh ghi có tác dụng thật trên tài khoản đang chọn.

## 5. Đọc deadline bằng Python

Ví dụ chạy ở backend với `httpx`. Trong shell trên, chạy `export BASE TOKEN TEST_USER` rồi dùng `uv run python` ở thư mục repo hoặc môi trường đã cài httpx.

```python
import os
import httpx

headers = {
    "Authorization": "Bearer " + os.environ["TOKEN"],
    "X-End-User-Id": os.environ["TEST_USER"],
}
with httpx.Client(base_url=os.environ["BASE"], headers=headers, timeout=60) as api:
    response = api.get("/v1/deadlines", params={"days": 7})
    if response.is_error:
        print(response.status_code, response.headers.get("x-trace-id"))
        if response.status_code == 429:
            print("Chờ theo Retry-After", response.headers.get("retry-after"))
        response.raise_for_status()
    data = response.json()["data"]
    for source in ("course", "thnn"):
        result = data[source]
        if result["status"] == "ERROR":
            print(source, result["error"]["code"])
            continue
        print(source, len(result["items"]), "bài")
        for item in result["items"]:
            print(item["due_at"], item["title"], item["completed"])
```

## 6. Nhận thông báo

Chỉ mở stream với token thử riêng. Một client dùng một kết nối chung. Mở stream có thể nhận và giữ lượt giao tin đang chờ của toàn client.

```bash
curl -N -sS -H "Authorization: Bearer $TOKEN" \
  -H 'Accept: text/event-stream' "$BASE/v1/events/stream"
```

Đọc từng [frame SSE](sse.md), chọn người nhận bằng `recipient_id` và lưu tiến độ theo `delivery_id`. Sau khi nền tảng xác nhận đã nhận đủ nội dung, gửi [ACK](ack.md) bằng `attempt_id` của lượt hiện tại. Nếu nền tảng từ chối, báo đúng loại lỗi. Client chỉ tra cứu dữ liệu có thể bỏ qua bước này.

Đọc [client Telegram](../../src/uth_telegram/client.py) và [vòng nhận sự kiện](../../src/uth_telegram/events.py) để tham khảo triển khai.
