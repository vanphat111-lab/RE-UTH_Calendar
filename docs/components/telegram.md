# Telegram frontend

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

aiogram 3, HTTPX và httpx-sse. Một event loop cho polling và SSE. Giữ /start, /help, /login, /feedback, menu, keyboard, hội thoại và chỉnh tin trạng thái.

## Luồng xử lý

Handler gọi Core bằng REST. Renderer tái sử dụng model cho phản hồi trực tiếp và SSE. Chuyển callback done, undone, mute và retention về Core. Frontend quản lý ID tin nhắn.

## Điều kiện kiểm thử

SSE ngắt không làm polling chết. Kiểm tra HTML escape, nút cũ, tin dài và lỗi từng phần.
