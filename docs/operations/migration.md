# Chuyển người dùng từ uthCalendar sang Core

[← Mục lục](../README.md) · [Bảng đích](../db/index.md) · [Kiểm tra phát hành](implementation-plan.md)

Đây là kế hoạch triển khai. Chưa chạy trên production. Nguồn chốt là [main 989aeae](https://github.com/vanphat111-lab/uthCalendar/tree/989aeae83cb04059cd3dec5269b396d021f0c958/source), gồm database.py, utils.py và ics/repository.py. Đích C14 ở 2da1453 dùng [Alembic 0001–0005](../../migrations/versions). Khi triển khai phải kiểm tra lại revision và cấu trúc thực tế của cả hai DB.

## Phương án đề xuất

Dùng một database PostgreSQL mới và một công cụ chuyển dữ liệu chạy một lần, tách khỏi startup của Core. Hai schema cùng có bảng users nhưng khác khóa chính. Chỉ chạy Alembic trên đích trống đã xác minh, tuyệt đối tránh chạy trên DB cũ. Dùng tài khoản chỉ đọc cho nguồn và quyền ghi giới hạn cho đích. Giữ DB nguồn để quay lui.

Đề xuất nhánh local `feat(core-user-migration)`, chia commit theo các bước sau.

| Bước | Công việc | Điều kiện hoàn thành |
|---|---|---|
| M01 · Kiểm kê | So sánh cột, kiểu, ràng buộc, revision, timezone, key và số dòng. Nhận diện DB trùng nhau, đích có dữ liệu, client chưa cấu hình | Báo cáo dry-run chỉ chứa số lượng theo nhóm và mã lỗi. Dừng trước khi ghi nếu sai nguồn, sai khóa hoặc đích không an toàn |
| M02 · Tài khoản | Chuyển users, school_accounts, user_preferences, user_retention và bảng đối chiếu ID trong vùng tạm riêng | Một chat_id hợp lệ có đúng một bộ bốn dòng. Chạy lại và phục hồi sau lỗi giữa batch cho cùng kết quả |
| M04 · Calendar | Chuyển subscription, event, alias, duplicate, coverage, job scan, cleanup và sequence | Giữ UID, version và opt-in. Không gửi lại sự kiện đã published |
| M05 · Diễn tập | Chạy trên PostgreSQL tạm với fixture, sau đó bản sao có kiểm soát. Đo thời gian import, verify, khôi phục | Có biên bản đối soát, thời gian dừng dự kiến và một lần quay lui thành công |

### Cơ chế chạy lại

- Thiết kế CLI có các chế độ `preflight`, `dry-run`, `apply`, `verify`. Mặc định chỉ đọc. Cấp DSN và khóa qua secret, tránh đối số dòng lệnh, log, file CSV hoặc Git. Cấm log tham số SQL chứa dữ liệu người dùng.
- Mỗi lần chạy gắn với snapshot, revision và client cụ thể. Đọc theo khóa chat_id có thứ tự ổn định. Ghi theo lô giới hạn, commit cả bốn bảng, mapping và checkpoint trong cùng transaction. ID do DB đích sinh, lấy lại bằng RETURNING. Giữ mapping có giới hạn truy cập tới khi hết thời gian rollback.
- Chỉ resume đúng snapshot và đích đã tạo cho lần chạy đó. Khi gặp khóa đã tồn tại, đối chiếu ID và nội dung đã ghi. Dừng nếu khác. Không dùng PUT /v1/account vì đường này đăng nhập trường và có thể thay thế tài khoản. Lần chuyển thật dùng đích sạch, tách khỏi lần diễn tập.

## Ánh xạ dữ liệu

| Nguồn | Đích và quy tắc |
|---|---|
| users.chat_id TEXT | users.external_id giữ nguyên chuỗi, kể cả số 0 đầu. client_id lấy từ khóa thực tế trong CLIENT_TOKENS của frontend Telegram. Khóa duy nhất là cặp này. Hai chat cùng MSSV vẫn là hai user riêng |
| uth_user, uth_pass | school_accounts.username_encrypted, password_encrypted dạng BYTEA. Với cùng ENCRYPTION_KEY, lưu byte UTF-8 của chuỗi Fernet gốc. Xác minh từng cặp bằng Cipher của Core trong bộ nhớ. Nếu đổi khóa, giải mã bằng khóa cũ, mã hóa lại bằng khóa mới rồi đối chiếu. Không đăng nhập hàng loạt |
| created_at | Giữ mốc tạo user. Với TIMESTAMP cũ, xác minh TimeZone phiên ghi và dữ liệu mẫu trước khi dùng AT TIME ZONE. Không mặc định TZ của app cũng là TZ của PostgreSQL. Dùng thời điểm import cho updated_at nếu thiếu lịch sử |
| notify_enabled, notify_deadline | user_preferences.schedule_notifications, deadline_notifications. Bảo toàn false. Đếm NULL riêng, đề xuất tắt khi thiếu giá trị để tránh gửi ngoài ý muốn |
| last_retention_confirmed_at | user_retention.last_confirmed_at, dự phòng bằng created_at theo logic DB cũ. Nếu cả hai thiếu, cách ly để đối soát |
| retention_requested_at | Xử lý riêng theo mục retention bên dưới |

### Phạm vi loại trừ

Chỉ thực hiện M01 → M02 → M04 → M05. Công cụ chuyển dữ liệu chỉ cần PostgreSQL và khóa mã hóa. Redis cũ vẫn thuộc hệ thống nguồn trong thời gian dự phòng quay lui.

- Core tạo lại phiên Portal, Course và THNN khi có nhu cầu. Không chuyển session, mute trong ngày, ban, bộ đếm spam hoặc số lần vi phạm. Cờ bật/tắt thông báo lâu dài vẫn được giữ ở M02. Người đang mute có thể nhận nhắc lại trong ngày chuyển hệ thống.
- Không nhập completed_tasks và user_deletion_logs. Dấu hoàn thành cũ sẽ không xuất hiện trong Core. Sự kiện deadline thuộc Calendar vẫn chuyển ở M04 để giữ UID và trạng thái đồng bộ.
- Trước khi mở traffic, kiểm tra các bảng school_sessions, completed_deadlines, user_deletion_logs trống và các trường mute, ban, spam ở giá trị mặc định. Giữ dữ liệu nguồn nguyên vẹn.

### Retention và quyền sở hữu tại M02

- Hệ cũ không lưu bằng chứng giao trong retention_requested_at. Không dùng trường này làm delivered_at. Đề xuất đưa các yêu cầu cũ vào danh sách cấp lại riêng, tạo UUID mới bằng luồng C12 cho đúng nhóm, tránh request-all ảnh hưởng người khác. Đảm bảo không trùng đợt maintenance đầu tiên. Chỉ bắt đầu 48 giờ sau ACK thành công. Không suy diễn số lần bị block. Chưa bật cleanup khi chưa đối chiếu xong và frontend chưa hỗ trợ nút mới.
- Code cũ cập nhật thông tin đăng nhập ngay trên chat_id. Nếu từng đổi MSSV, không thể suy ra quyền sở hữu Calendar chỉ từ chat_id. Cách ly trường hợp nghi ngờ, đặc biệt khi có dấu hiệu đổi chủ liên kết. Không tự động gắn lại dữ liệu cũ.

### Calendar và tác vụ ngoài

1. Đổi ics_subscriptions.chat_id thành calendar_subscriptions.user_id qua mapping. Giữ nguyên external_id UUID Caldera, các cờ nguồn, mốc opt-in, trạng thái xóa, retry và lỗi. Đối chiếu đúng dịch vụ Caldera trước khi cho phép ghi.
2. Chuyển ics_events, ics_portal_aliases, ics_portal_duplicates, ics_scan_coverage và ics_scan_jobs sang các bảng calendar_ tương ứng. Giữ mode, source, uid, component, published, version, coverage và mốc scan. Đợi worker cũ dừng hẳn trước khi thu hồi lease hết hạn.
3. Lưu last_value và is_called của caldera_event_version. Đặt sequence đích sao cho lần cấp tiếp theo vừa không lùi so với nguồn vừa tạo version theo công thức 2 × nextval + 1 lớn hơn mọi version đã chuyển. Kiểm tra riêng trường hợp bảng rỗng. Đối soát sequence sau lần chạy lỗi vì thay đổi sequence không tự rollback.
4. Đối soát batch ngoài đang chạy trước khi đặt pending_batch trống. caldera_cleanups cũ dành cho DELETE, giữ requested, retry_at và attempts sau khi xác minh đúng ý định xóa. Không suy ra lệnh xóa từ thay đổi tài khoản. Tạm giữ trường hợp chưa rõ.
5. Drain hoặc đối soát Celery, giao dịch payOS và thông báo chưa gửi theo từng mã tác vụ. Không sao chép nguyên hàng đợi hoặc phát lại POST tạo giao dịch. Không dựng lịch sử ACK giả.

## Kiểm thử và chuyển hệ thống

- Fixture bắt buộc gồm chat_id có số 0 đầu, hai user cùng MSSV, khóa Fernet sai, cờ false và NULL, timezone khác nhau, retention thiếu ACK, đổi tài khoản và Calendar đã published. Mô phỏng mất kết nối giữa batch và chạy lại hai lần.
- Đối soát theo từng nhóm bằng số lượng và kiểm tra hai chiều theo khóa. Tổng nguồn trong phạm vi phải bằng đã nhập cộng loại trừ có lý do và chờ xử lý, không đếm trùng. Yêu cầu không thiếu user hợp lệ, không trùng định danh, không lỗi giải mã, không sai cờ, không FK mồ côi, không đổi UID hay version. Chặn chuyển thật nếu còn lỗi tài khoản, quyền sở hữu hoặc nguy cơ xóa nhầm.
- Diễn tập trên bản sao đã thử restore. Đặt JOBS_ENABLED=false, tắt frontend và cô lập kết nối ra ngoài. Kiểm tra bằng fixture và nhà cung cấp giả. Cờ worker riêng lẻ không ngăn request tương tác gọi dịch vụ thật.
- Khi chuyển thật, dừng nhận lệnh và tạo job cũ, drain worker, ngừng ghi, chụp PostgreSQL lần cuối. Chạy lại M01, M02 và M04 rồi verify theo M05. Chỉ mở traffic sau khi kiểm tra mẫu tài khoản được phép, quyền admin, lịch ngày, deadline và trạng thái Calendar. Chỉ một poller, một scheduler và một bên gửi tại mỗi thời điểm. Bật worker sau khi xử lý các điều kiện retention, scan và cleanup.
- Khi sai lệch, dừng hệ mới và giữ bản chụp đích. Trước khi có ghi mới, có thể chuyển lại DB và ứng dụng cũ. Sau khi có ghi mới, đối soát thay đổi tài khoản, xóa user, ACK, Caldera và payOS trước khi quay lui. Không phục hồi mù bản cũ, tránh hồi sinh tài khoản đã xóa hoặc gửi trùng. Giữ bản sao và mapping có thời hạn, hủy an toàn sau nghiệm thu.
