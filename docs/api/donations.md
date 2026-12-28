# Donate PayOS

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Giữ mức 20k, 50k, 100k, 200k và số tùy chọn theo validator cũ. Frontend hiển thị link. Core theo dõi giao dịch, chống gửi lại cảm ơn cho cùng đơn và người nhận.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| POST | `/v1/donations` | amount VND từ 2.000 | 200 order_code, amount, payment_url |

## Ví dụ trường data

```json
{
  "order_code": "123456",
  "amount": 50000,
  "payment_url": "https://example.com/payment"
}
```

## Tạo link

Cần Bearer và X-End-User-Id. Người dùng chưa liên kết UTH vẫn có thể donate. Header X-End-User-Username là tùy chọn, chỉ dùng để tạo mô tả thanh toán. Nếu bỏ trống, Core lấy User và tối đa 4 ký tự đầu của ID. Chỉ gửi số nguyên VND từ 2000 trong trường amount. Không gửi mã đơn, URL trả về hoặc khóa payOS từ frontend.

Ví dụ body hợp lệ với mức tùy chọn.

```json
{"amount":25000}
```

Phản hồi 200 cho biết đã tạo link và lưu job kiểm tra. Chỉ ghi nhận thanh toán thành công sau sự kiện payment.confirmed. Với payment.closed, CANCELLED và EXPIRED là kết quả từ payOS, còn TIMED_OUT cho biết Core đã hết lượt kiểm tra mà chưa xác minh được thanh toán.

| HTTP | Code | Xử lý |
|---|---|---|
| 422 | VALIDATION_ERROR | Kiểm tra số tiền, header và các trường lạ |
| 503 | PAYOS_NOT_CONFIGURED | Kiểm tra ba biến môi trường trên Core |
| 409 | PAYOS_ORDER_CONFLICT, ACCOUNT_CHANGED | Đối soát đơn hoặc người dùng trước khi yêu cầu lại |
| 429 | PAYOS_RATE_LIMITED | Dừng yêu cầu tạo link |
| 502 | PAYOS_CREATE_FAILED, PAYOS_INVALID_RESPONSE | Kiểm tra trạng thái tại payOS |
| 503 | PAYOS_TRACKING_FAILED | Đơn có thể đã tạo nhưng chưa được lưu để kiểm tra |
| 504 | PAYOS_CREATE_TIMEOUT | Đối soát trước khi tạo lại |

Không tự động lặp POST. Mỗi yêu cầu riêng có thể tạo một giao dịch mới. Mã đơn theo giây có thể trùng nếu có nhiều yêu cầu cùng giây.
