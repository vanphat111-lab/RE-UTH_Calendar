# Chuyển người dùng từ uthCalendar sang Core

[← Mục lục](../README.md) · [Bảng đích](../db/index.md) · [Kiểm tra phát hành](implementation-plan.md)

Đây là kế hoạch triển khai. Chưa chạy trên production. Nguồn chốt là [main 989aeae](https://github.com/vanphat111-lab/uthCalendar/tree/989aeae83cb04059cd3dec5269b396d021f0c958/source), gồm database.py, utils.py, redisManager.py, rate_limit.py, portalService.py và ics/repository.py. Đích C14 ở 2da1453 dùng [Alembic 0001–0005](../../migrations/versions). Khi triển khai phải kiểm tra lại revision và cấu trúc thực tế của cả hai DB.

## Phương án đề xuất

Dùng một database PostgreSQL mới và một công cụ chuyển dữ liệu chạy một lần, tách khỏi startup của Core. Hai schema cùng có bảng users nhưng khác khóa chính. Chỉ chạy Alembic trên đích trống đã xác minh, tuyệt đối tránh chạy trên DB cũ. Dùng tài khoản chỉ đọc cho nguồn và quyền ghi giới hạn cho đích. Giữ DB nguồn để quay lui.

Đề xuất nhánh local `feat(core-user-migration)`, chia commit theo các bước sau.

| Bước | Công việc | Điều kiện hoàn thành |
|---|---|---|
| M01 · Kiểm kê | So sánh cột, kiểu, ràng buộc, revision, timezone, key và số dòng. Đọc Redis theo SCAN và TTL. Nhận diện DB trùng nhau, đích có dữ liệu, client chưa cấu hình | Báo cáo dry-run chỉ chứa số lượng theo nhóm và mã lỗi. Dừng trước khi ghi nếu sai nguồn, sai khóa hoặc đích không an toàn |
| M02 · Tài khoản | Chuyển users, school_accounts, user_preferences, user_retention và bảng đối chiếu ID trong vùng tạm riêng | Một chat_id hợp lệ có đúng một bộ bốn dòng. Chạy lại và phục hồi sau lỗi giữa batch cho cùng kết quả |
| M03 · Trạng thái | Chuyển mute, spam, phiên Portal hợp lệ, phân loại deadline đã hoàn thành và lịch sử xóa | Đối soát TTL, nguồn, chủ sở hữu và yêu cầu retention tồn đọng |
| M04 · Calendar | Chuyển subscription, event, alias, duplicate, coverage, job scan, cleanup và sequence | Giữ UID, version và opt-in. Không gửi lại sự kiện đã published |
| M05 · Diễn tập | Chạy trên PostgreSQL và Redis tạm với fixture, sau đó bản sao có kiểm soát. Đo thời gian import, verify, khôi phục | Có biên bản đối soát, thời gian dừng dự kiến và một lần quay lui thành công |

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
| completed_tasks | Ghép chat_id với user_id. task_id thành external_id khi xác minh được chủ và nguồn. Giữ completed_at. Không có FK từ bảng cũ tới users nên phải kiểm tra orphan |
| user_deletion_logs | Giữ reason và deleted_at. Dùng subject_ref dạng mã thay thế riêng cho lịch sử cũ, tránh ghi chat_id thô hoặc gán cho tài khoản mới cùng chat. Không tạo lại user đã xóa |

### Redis và phiên

Chụp giá trị và PTTL kèm thời gian Redis khi đọc. Chuyển sang hạn tuyệt đối, loại trạng thái đã hết hạn khi áp dụng. Phân biệt khóa đã mất và khóa không có TTL. Nếu thiếu bản chụp Redis, báo rõ phần trạng thái mất trước khi chuyển thật.

- `portal:mute:{chat_id}:{date}` còn hạn trong ngày Việt Nam → schedule_muted_date.
- `spam:ban:{chat_id}` → banned_until. `spam:vios:{chat_id}` → spam_violations. Giữ ban còn hiệu lực kể cả người chưa liên kết, chỉ tạo dòng users cho trường hợp đó. Bỏ trống mốc và lý do không có bằng chứng.
- `spam:cnt_min`, `spam:cnt_hour`, `spam:cnt_day` theo chat_id → spam_windows với khóa minute, hour, day, giá trị [số lượt, hạn Unix microsecond] theo SpamState.
- `auth:portal-mobile:{chat_id}` chứa JSON có encrypted_token. Chỉ nhập token khớp chủ và hợp lệ vào school_sessions với provider portal. Lấy hạn sớm hơn giữa TTL Redis và token_expiry. Khi thiếu bằng chứng, bỏ phiên và đăng nhập theo nhu cầu. Course và THNN tạo phiên mới khi cần. Không chuyển cookie, draft, login-status hoặc khóa tạm.

### Retention và deadline

- Hệ cũ không lưu bằng chứng giao trong retention_requested_at. Không dùng trường này làm delivered_at. Đề xuất đưa các yêu cầu cũ vào danh sách cấp lại riêng, tạo UUID mới bằng luồng C12 cho đúng nhóm, tránh request-all ảnh hưởng người khác. Đảm bảo không trùng đợt maintenance đầu tiên. Chỉ bắt đầu 48 giờ sau ACK thành công. Không suy diễn số lần bị block. Chưa bật cleanup khi chưa đối chiếu xong và frontend chưa hỗ trợ nút mới.
- completed_tasks thiếu source. Chỉ nhập khi có bằng chứng cho đúng một nguồn course hoặc thnn và đúng tài khoản. Chưa xác định thì giữ trong vùng legacy giới hạn quyền, thống kê tách biệt. Không tự gán cả hai nguồn. Theo C07, khi biết hạn bài dùng mốc muộn hơn giữa due_at và completed_at cộng 168 giờ, khi thiếu hạn dùng completed_at cộng 2160 giờ. Đếm riêng dòng hết hạn.
- Code cũ cập nhật thông tin đăng nhập ngay trên chat_id. Nếu từng đổi MSSV, không thể suy ra quyền sở hữu lịch và deadline chỉ từ chat_id. Cách ly trường hợp nghi ngờ, đặc biệt khi có dấu hiệu đổi chủ liên kết. Không tự động gắn lại dữ liệu cũ.

### Calendar và tác vụ ngoài

1. Đổi ics_subscriptions.chat_id thành calendar_subscriptions.user_id qua mapping. Giữ nguyên external_id UUID Caldera, các cờ nguồn, mốc opt-in, trạng thái xóa, retry và lỗi. Đối chiếu đúng dịch vụ Caldera trước khi cho phép ghi.
2. Chuyển ics_events, ics_portal_aliases, ics_portal_duplicates, ics_scan_coverage và ics_scan_jobs sang các bảng calendar_ tương ứng. Giữ mode, source, uid, component, published, version, coverage và mốc scan. Đợi worker cũ dừng hẳn trước khi thu hồi lease hết hạn.
3. Lưu last_value và is_called của caldera_event_version. Đặt sequence đích sao cho lần cấp tiếp theo vừa không lùi so với nguồn vừa tạo version theo công thức 2 × nextval + 1 lớn hơn mọi version đã chuyển. Kiểm tra riêng trường hợp bảng rỗng. Đối soát sequence sau lần chạy lỗi vì thay đổi sequence không tự rollback.
4. Đối soát batch ngoài đang chạy trước khi đặt pending_batch trống. caldera_cleanups cũ dành cho DELETE, giữ requested, retry_at và attempts sau khi xác minh đúng ý định xóa. Không suy ra lệnh xóa từ thay đổi tài khoản. Tạm giữ trường hợp chưa rõ.
5. Drain hoặc đối soát Celery, giao dịch payOS và thông báo chưa gửi theo từng mã tác vụ. Không sao chép nguyên hàng đợi hoặc phát lại POST tạo giao dịch. Không dựng lịch sử ACK giả.

## Kiểm thử và chuyển hệ thống

- Fixture bắt buộc gồm chat_id có số 0 đầu, hai user cùng MSSV, khóa Fernet sai, cờ false và NULL, timezone khác nhau, TTL hết giữa lần chạy, ban chưa đăng ký, retention thiếu ACK, deadline trùng ID giữa hai nguồn, đổi tài khoản và Calendar đã published. Mô phỏng mất kết nối giữa batch và chạy lại hai lần.
- Đối soát theo từng nhóm bằng số lượng và kiểm tra hai chiều theo khóa. Tổng nguồn phải bằng đã nhập cộng loại trừ có lý do và chờ xử lý, không đếm trùng. Yêu cầu không thiếu user hợp lệ, không trùng định danh, không lỗi giải mã, không sai cờ, không FK mồ côi, không đổi UID hay version. Chặn chuyển thật nếu còn lỗi tài khoản, quyền sở hữu hoặc nguy cơ xóa nhầm.
- Diễn tập trên bản sao đã thử restore. Đặt JOBS_ENABLED=false, tắt frontend và cô lập kết nối ra ngoài. Kiểm tra bằng fixture và nhà cung cấp giả. Cờ worker riêng lẻ không ngăn request tương tác gọi dịch vụ thật.
- Khi chuyển thật, dừng nhận lệnh và tạo job cũ, drain worker, ngừng ghi, chụp PostgreSQL và Redis lần cuối. Chạy M01–M04 rồi verify. Chỉ mở traffic sau khi kiểm tra mẫu tài khoản được phép, quyền admin, lịch ngày, deadline và trạng thái Calendar. Chỉ một poller, một scheduler và một bên gửi tại mỗi thời điểm. Bật worker sau khi xử lý các điều kiện retention, scan và cleanup.
- Khi sai lệch, dừng hệ mới và giữ bản chụp đích. Trước khi có ghi mới, có thể chuyển lại DB và ứng dụng cũ. Sau khi có ghi mới, đối soát thay đổi tài khoản, xóa user, ACK, Caldera và payOS trước khi quay lui. Không phục hồi mù bản cũ, tránh hồi sinh tài khoản đã xóa hoặc gửi trùng. Giữ bản sao và mapping có thời hạn, hủy an toàn sau nghiệm thu.
