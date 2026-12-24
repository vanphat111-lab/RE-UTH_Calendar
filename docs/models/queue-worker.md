# Web–Queue–Worker và Celery

[← Mục lục](../README.md) · uthCalendar / Các mô hình và đánh đổi

**Hiện trạng cũ.** Bot đẩy việc qua Redis, worker ưu tiên và worker nền cùng image, Beat chạy lịch. Có thể tăng worker riêng.

## Đánh đổi

Nhiều process, task gắn với TeleBot, khó lần lỗi qua queue.

## Phạm vi áp dụng

Chỉ gỡ sau khi đối soát việc đang chạy.
