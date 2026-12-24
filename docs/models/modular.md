# Modular Monolith

[← Mục lục](../README.md) · uthCalendar / Các mô hình và đánh đổi

**Chọn cho Core.** Schedule, Deadline và Calendar có API Python riêng, dùng chung process và transaction khi cần. Một thay đổi lịch có thể ghi dữ liệu và việc cần gửi trong cùng giao dịch.

## Đánh đổi

Một event loop bị nghẽn ảnh hưởng toàn Core. Cần kiểm soát import.

## Phạm vi áp dụng

Tách tiến trình khi đo được nhu cầu cô lập tải.
