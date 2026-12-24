# Nguồn đối chiếu và điểm cần chốt

[← Mục lục](../README.md) · uthCalendar / Vận hành và bàn giao

Mốc refactor là [uthCalendar 989aeae83cb04059cd3dec5269b396d021f0c958](https://github.com/vanphat111-lab/uthCalendar/commit/989aeae83cb04059cd3dec5269b396d021f0c958), HEAD của main khi chốt. Các liên kết bên dưới dùng cùng mốc, cần đối chiếu hành vi bằng fixture. Tích hợp [Caldera Lite](https://github.com/vanphat111-lab/caldera-lite/blob/5c314405099f557715e063cbd6706d51b4fa8078/README.md) theo [contract giao lịch](https://github.com/vanphat111-lab/caldera-lite/blob/5c314405099f557715e063cbd6706d51b4fa8078/docs/concepts/event-delivery.md) tại 5c314405099f557715e063cbd6706d51b4fa8078.

- [main.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/main.py)
- [teleBot.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/teleBot.py)
- [teleFunc.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/teleFunc.py)
- [task.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/task.py)
- [cronService.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/cronService.py)
- [celeryApp.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/celeryApp.py)
- [portalService.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/portalService.py)
- [courseService.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/courseService.py)
- [database.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/database.py)
- [redisManager.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/redisManager.py)
- [rate_limit.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/rate_limit.py)
- [admin_handlers.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/admin_handlers.py)
- [retention_service.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/retention_service.py)
- [payosService.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/payosService.py)
- [ics/config.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/config.py)
- [ics/client.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/client.py)
- [ics/telegram.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/telegram.py)
- [ics/repository.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/repository.py)
- [ics/observations.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/observations.py)
- [ics/source_scan.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/source_scan.py)
- [ics/sync.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/sync.py)
- [ics/mapper.py](https://github.com/vanphat111-lab/uthCalendar/blob/989aeae83cb04059cd3dec5269b396d021f0c958/source/ics/mapper.py)

## Cần chốt trước khi đóng băng v1

- Kiểm tra provider thực sự được cấu hình, tracing và mapping deadline trên bản Caldera Lite triển khai.
- Đo dung lượng để chốt thời hạn lưu delivery, job và deletion log. Kiểm tra dữ liệu retention cũ theo [migration](migration.md).
- Đối chiếu dữ liệu legacy chưa có source, cách bảo toàn counter spam khi restart, thời hạn phiên thực tế và định dạng ciphertext.
- Chốt timeout, retry, giới hạn payload, cách phục hồi tin Telegram nhiều phần.
- Chốt phiên bản thư viện và OpenAPI chi tiết sau khi kiểm tra contract. Không tự mở rộng chức năng.
