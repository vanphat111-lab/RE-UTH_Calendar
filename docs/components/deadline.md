# Deadline và tự dọn

[← Mục lục](../README.md) · uthCalendar / Thành phần ứng dụng

Course và THNN có cùng quy trình với session cách ly, kết quả độc lập và trạng thái hoàn thành theo nguồn.

## Luồng xử lý

Dọn đề xuất lúc 03h. expires_at bằng max(due_at, completed_at) cộng 7 ngày. Không rõ hạn thì cộng 90 ngày từ lúc đánh dấu. Cập nhật khi quan sát gia hạn trước lúc dọn.

## Điều kiện kiểm thử

Chỉ xóa completed_deadlines. Quét quá khứ sau cleanup sẽ mất dấu hoàn thành. Hoãn dọn legacy đến khi xử lý nguồn.
