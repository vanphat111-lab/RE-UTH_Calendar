# Chống spam

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Core kiểm tra banned_until, spam_violations và last_violation_at. Frontend có thể hạn chế tương tác rác cục bộ.

## Luồng xử lý

Giữ ngưỡng và quy tắc reset từ rate_limit.py. Counter phút, giờ, ngày có thể nằm RAM. Ghi ban và vi phạm vào users, kiểm tra hết hạn tại lúc đọc.

## Điều kiện kiểm thử

Counter RAM mất khi restart. Nếu cần giữ chính xác cửa sổ cũ, bổ sung trạng thái PostgreSQL trước chuyển đổi. Chưa giả định ngưỡng mới.
