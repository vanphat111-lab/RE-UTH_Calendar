# Kiến trúc hệ thống

[← Mục lục](../README.md) · uthCalendar / Kiến trúc và dependency

```mermaid
flowchart TD
  U[Người dùng] <--> T[Telegram]
  T -->|REST và kết quả giao tin| C[Core]
  C -->|SSE| T
  B[Backend của client khác] -->|REST và ACK| C
  C -->|SSE| B
  C --> P[(PostgreSQL)]
  T --> J[(SQLite Telegram)]
  L --> D[(SQLite Caldera)]
  C --> A[UTH trong Core]
  A --> S[Portal, Course, THNN]
  C --> L[Caldera Lite]
  C --> X[PayOS và thời tiết]
```

Core sở hữu nghiệp vụ, lịch chạy và dữ liệu. Telegram giữ bot token, polling, hội thoại và hiển thị. Caldera quản lý kết nối lịch đích. Mỗi ứng dụng Python chạy một process. Phạm vi này không áp dụng cho PostgreSQL hay nội bộ Caldera.

Ví dụ kiểm tra ranh giới khi trường đổi JSON, sửa parser UTH và fixture. Khi Telegram đổi keyboard, sửa frontend. Khi thay lịch quét, sửa cấu hình Core. Khi một luồng cần cả ba thay đổi, xem lại contract trước khi sửa.
