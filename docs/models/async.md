# Async I/O một process

[← Mục lục](../README.md) · uthCalendar / Các mô hình và đánh đổi

**Chọn.** Coroutine nhường event loop khi chờ HTTP hoặc DB. Dùng giới hạn riêng cho quét nền và giao tin.

## Đánh đổi

await vẫn chờ kết quả. Task trong RAM mất khi restart. CPU nặng làm chậm cả API.

## Phạm vi áp dụng

Việc cần phục hồi phải có bản ghi DB.
