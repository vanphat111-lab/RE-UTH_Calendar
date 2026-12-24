# Donate PayOS

[← Mục lục](../README.md) · uthCalendar / REST, SSE và ACK

Giữ mức 20k, 50k, 100k, 200k và số tùy chọn theo validator cũ. Frontend hiển thị link. Core theo dõi giao dịch, chống gửi lại cảm ơn cho cùng đơn và người nhận.

| Method|Endpoint|Đầu vào|Đầu ra |
|---|---|---|---|
| POST | `/v1/donations` | amount VND | 200 order_code, amount, payment_url |

## Ví dụ trường data

```json
{
  "order_code": "123456",
  "amount": 50000,
  "payment_url": "https://example.com/payment"
}
```
