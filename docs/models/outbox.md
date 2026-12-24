# Transactional Outbox

[← Mục lục](../README.md) · uthCalendar / Các mô hình và đánh đổi

**Áp dụng theo nghiệp vụ.** Ghi trạng thái và công việc bền vững cùng transaction. Sau commit đánh thức coroutine. Bảng delivery và sự kiện chưa publish đóng vai trò outbox.

## Đánh đổi

Phải xử lý bản ghi trùng, lease quá hạn và retry.

## Phạm vi áp dụng

Không ghi cùng việc sang hai queue.
