# Chống spam

[← Mục lục](../README.md) · [Quy tắc cũ](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/rate_limit.py)

Mỗi thao tác user có giới hạn gọi dependency active_user một lần. Không áp dụng cho health, SSE, ACK hoặc job nền. Mỗi cặp client_id và external_id có ba cửa sổ độc lập bắt đầu từ lượt đầu tiên. Cho phép 10 lượt trong 60 giây, 50 trong 3600 giây và 80 trong 86400 giây.

Lượt vượt ngưỡng tăng số vi phạm n rồi ban 2^n phút, tối đa tới mốc biểu diễn được của datetime. Khi đang ban, trả 429 kèm Retry-After và không tăng counter. Hết ban vẫn giữ số vi phạm. PostgreSQL giữ counter qua restart bằng [users.spam_windows](../db/users.md). User chưa đăng ký có thể bị ban mà không tạo school_accounts hay user_retention.
