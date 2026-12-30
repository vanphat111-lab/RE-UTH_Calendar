# Đóng góp cho UTH Calendar

Bạn có thể sửa Core, cải thiện Telegram hoặc phát triển client riêng. Nếu đề xuất thay đổi API, hãy mô tả tình huống sử dụng và ví dụ dữ liệu đã ẩn danh để các client khác đánh giá ảnh hưởng.

## Gửi pull request

1. Fork repo và tạo nhánh từ `dev` mới nhất. Ví dụ sau dùng `upstream` cho repo gốc, `origin` cho fork.
2. Viết test cho thay đổi và cập nhật tài liệu, ví dụ cùng schema nếu hợp đồng API thay đổi.
3. Chạy kiểm tra trong môi trường riêng theo [quy chuẩn phát triển](docs/development.md). Dùng Python 3.13, uv, Make và PostgreSQL cho test DB.
4. Push nhánh lên fork và mở PR vào **dev**. Mô tả vấn đề, cách thử, ảnh hưởng tới dữ liệu và cách quay lui nếu có migration. Bản phát hành đi qua PR từ `dev` vào `main`.

```bash
git fetch upstream dev
git switch -c 'feat(calendar-view)' upstream/dev
make setup
make check
make test-db
```

## Gửi ứng dụng độc lập

Gửi link repository kèm tên tác giả, phiên bản hoặc commit muốn review, hướng dẫn chạy và thông tin sau.

- Client phục vụ ai, xác thực người dùng thế nào, cần API và sự kiện nào.
- Các biến cấu hình trong `.env.example`, cổng, volume, dịch vụ ngoài, dữ liệu lưu và cách xóa.
- Dockerfile, lockfile, hướng dẫn build và test bằng dữ liệu giả. Nếu gửi kèm image, ghi rõ registry, digest `sha256`, commit nguồn và workflow build.
- Tình huống lỗi đã thử, đặc biệt khi mất kết nối, nhận lại cùng thông báo hoặc đổi tài khoản.

Người duyệt đối chiếu source, dependency và workflow, ưu tiên tự build từ commit đã review. Với image có sẵn, kiểm tra provenance và digest trước khi chạy thử cách ly. Chỉ riêng địa chỉ GHCR không chứng minh image an toàn. Không cấp file `.env` của hệ thống chính cho client mới. Mỗi backend đã duyệt dùng token riêng và chỉ nhận dữ liệu trong phạm vi client của mình.

## Ghi nhận tác giả

Giữ thông tin tác giả trong commit và PR. Với ứng dụng độc lập, cung cấp tên hoặc username muốn hiển thị và liên kết repo để ghi credit khi tích hợp. Không đưa thông tin tài khoản, log có secret, dump hoặc dữ liệu thật của sinh viên vào PR.
