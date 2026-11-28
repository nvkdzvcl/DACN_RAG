# Cập nhật thời gian thực (SSE)

Ngày triển khai: 28/11/2026.

## Cách hoạt động

- Mỗi khi một phiên SQLAlchemy commit thay đổi hội thoại, tin nhắn, ticket, ghi chú, diễn biến hoặc trạng thái gửi Telegram, backend ghi lại mã các hội thoại bị ảnh hưởng (`app/core/events.py`). Rollback không phát gì.
- Trình duyệt mở một kết nối Server-Sent Events:
  - Nhân viên: `GET /api/v1/events/inbox` (cần phiên nhân viên), nhận mọi hội thoại.
  - Khách: `GET /api/v1/widget/events` (cần phiên chat/tài khoản), chỉ nhận hội thoại của chính mình.
- Sự kiện chỉ có dạng `{"conversations": ["<id>"]}`, không chứa nội dung tin hay dữ liệu khách. Trình duyệt tải lại qua API thường nên mọi kiểm tra quyền giữ nguyên.
- Xác thực dùng một phiên DB ngắn rồi đóng trước khi stream; kết nối đang mở không giữ connection trong pool. Trước mỗi thông báo cho khách, backend kiểm tra lại phiên (ngoài event loop); kết thúc chat hoặc đăng xuất thì ngừng gửi.
- Mỗi stream tự đóng sau 50 giây (dưới giới hạn 120 giây của proxy Vercel) và gửi dòng ping mỗi 15 giây; EventSource tự kết nối lại sau 3 giây và trang tải lại một lần để bù thay đổi có thể bị lỡ.

## Dự phòng

`frontend/src/live.js` dùng chung một EventSource cho mỗi URL. Khi stream đang sống, Inbox (danh sách, chi tiết) và chat khách chỉ poll 30 giây/lần; khi stream lỗi hoặc bị chặn, quay về poll 3 giây như trước. Một lượt tải không chạy chồng lượt khác; thay đổi đến giữa lượt tải sẽ kích hoạt thêm đúng một lượt.

## Giới hạn

Bus sự kiện nằm trong bộ nhớ của một process API: phù hợp một replica (Railway một volume, một replica). Chạy nhiều replica cần bus chung (Redis pub/sub, PostgreSQL LISTEN/NOTIFY). Thay đổi do script ngoài process (ví dụ `python -m app.import_products`) không phát sự kiện; trang nhận được ở lượt poll kế tiếp. Các trang quản trị khác (Tổng quan, Đơn hàng, Sản phẩm) vẫn tải khi mở trang/đổi bộ lọc/nhấn Làm mới.

## Kiểm chứng

- `app/tests/test_realtime.py`: commit phát mã hội thoại, rollback không phát, đánh thức từ thread khác, khách chỉ nghe hội thoại mình, nhân viên cần phiên, ngừng sau khi kết thúc chat.
- Kiểm tra trình duyệt 28/11/2026 trên server UI test: tin nhân viên hiện ở chat khách sau 255 ms, tin khách hiện ở Inbox đang mở sau 354 ms (trước đây đến 3 giây).
