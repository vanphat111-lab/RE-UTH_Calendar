# Kiến trúc đích và phạm vi refactor

[← Mục lục](../README.md) · uthCalendar / Kiến trúc và dependency

Giữ các thao tác đang có trên [uthCalendar 989aeae](https://github.com/vanphat111-lab/uthCalendar/tree/989aeae83cb04059cd3dec5269b396d021f0c958/source). Mục tiêu là giảm logic trùng, dò lỗi qua các dịch vụ và để người tiếp quản có thể thay adapter UTH độc lập. Đây là thiết kế ngày 24/12/2026, chưa triển khai.

```mermaid
flowchart TD
  U[Người dùng] <--> T[Telegram]
  T -->|REST và kết quả giao tin| C[Core]
  C -->|SSE| T
  C --> P[(PostgreSQL)]
  C --> A[UTH trong Core]
  A --> S[Portal, Course, THNN]
  C --> L[Caldera Lite]
  C --> X[PayOS và thời tiết]
```

Core sở hữu nghiệp vụ, lịch chạy và dữ liệu. Telegram giữ bot token, polling, hội thoại và hiển thị. Caldera quản lý kết nối lịch đích. Mỗi ứng dụng Python chạy một process. Phạm vi này không áp dụng cho PostgreSQL hay nội bộ Caldera.

Đã gộp uth-api vào Core, bỏ icsd và feed .ics. Giữ logic Caldera trong thư mục cũ source/ics. Không thêm điểm, học kỳ, lịch thi, đăng ký học phần, dashboard, liên kết danh tính đa nền tảng hoặc API quản trị job mới.

Ví dụ kiểm tra ranh giới khi trường đổi JSON, sửa parser UTH và fixture. Khi Telegram đổi keyboard, sửa frontend. Khi thay lịch quét, sửa cấu hình Core. Khi một luồng cần cả ba thay đổi, xem lại contract trước khi sửa.
