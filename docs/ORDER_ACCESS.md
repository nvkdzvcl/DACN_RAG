# Quyền tra cứu từng đơn trong widget

Ngày 21/09/2026. Khách widget có thể nhận quyền xem trạng thái và mã vận đơn của một đơn cụ thể bằng mã truy cập do admin cấp. Đây là cấp quyền sau xác minh thủ công qua kênh tin cậy, chưa phải đăng nhập khách hoặc OTP email/SMS tự động.

## Cách dùng

1. Admin xác minh người nhận qua kênh liên hệ tin cậy đã có của chủ đơn. Không dùng tên, email do người đang chat tự khai hoặc việc biết mã đơn làm bằng chứng.
2. Trong **Đơn hàng**, mở đơn, đánh dấu đã xác minh và chọn **Cấp mã mới**. Mã mới thu hồi mọi mã và quyền widget cũ của chính đơn đó. Mã chỉ được trả về lúc cấp, không có API đọc lại.
3. Giao mã qua kênh tin cậy đã xác minh. Không gửi mã vào chính hội thoại chưa xác minh. Ứng dụng không tự gửi email, SMS hoặc tin nhắn ngoài hệ thống.
4. Khách nhập mã đơn và mã truy cập ở mục **Tra đơn** trên `/chat` hoặc **Quyền tra cứu đơn** trong widget nhúng. Sau khi được cấp quyền, trang `/chat` xem được trạng thái và mã vận đơn; widget nhúng có thể gửi câu hỏi chứa mã đơn. Mã truy cập nhập ở biểu mẫu riêng không được thêm vào Message hay gửi tới model.
5. Admin chọn **Thu hồi quyền** để chặn các lần tra tiếp theo. Thu hồi không xóa câu trả lời đã được phép xem trước đó.

## Đơn của chính khách (18/11/2026)

Tài khoản khách giữ một Customer cố định qua mọi cuộc trò chuyện. Khi tạo đơn, nhân viên chọn đúng Customer đó; việc chọn này là bước xác minh chủ đơn. Vì vậy đơn có `customer_id` trùng với khách của hội thoại xem được mà không cần mã:

- `GET /api/v1/widget/orders` trả tối đa 20 đơn của khách (order_id, status, tracking_code), no-store; trang **Tra đơn** hiện mục **Đơn của bạn**.
- `GET /api/v1/widget/orders/{order_id}` chấp nhận đơn của khách hoặc đơn đã cấp quyền bằng mã; đơn của người khác vẫn trả 404.
- Cùng quy tắc với công cụ tra đơn trong chat (`lookup_order` đã cho phép đơn của khách hội thoại từ trước).
- Tài khoản chưa xác minh email bị chặn như mọi API chat (403). Khách vãng lai có Customer riêng cho từng phiên nên thường không có đơn; hội thoại đã đóng không trả đơn.
- Mã truy cập vẫn dùng cho đơn chưa gắn vào tài khoản: khách vãng lai, Telegram, hoặc khi nhân viên chưa xác định được tài khoản.

Test: `python -m unittest app.tests.test_customer_auth -k own_orders` và `-k cannot_list_orders`.

Telegram dùng cùng quy tắc sau khi khách kết nối tài khoản web (xem [TELEGRAM.md](TELEGRAM.md)): `/orders` liệt kê đơn của tài khoản; chat chưa kết nối không thấy đơn của tài khoản.

## Mua trên web (28/11/2026)

Trang **Sản phẩm** của khách có nút **Mua ngay** cho sản phẩm còn hàng và có giá. Chỉ tài khoản đã xác minh email mới đặt được (khách vãng lai thấy "Đăng nhập để mua"), để đơn vẫn xem được sau khi phiên chat kết thúc. Hộp thoại nhập số lượng 1 đến số tồn, hiện thành tiền rồi gọi `POST /api/v1/widget/products/{id}/buy`.

Backend dùng chung `shop.create_order` với Telegram: trừ tồn kho bằng một UPDATE có điều kiện `stock >= số lượng`, tạo đơn `processing` gắn khách của tài khoản, số tiền chuyển = thành tiền ÷ hệ số demo trong Cài đặt. Kết quả hiện mã VietQR (qr.sepay.vn), ngân hàng, số tài khoản, số tiền và nội dung là mã đơn; nếu chưa cấu hình tài khoản nhận tiền thì đơn vẫn được tạo và báo nhân viên sẽ liên hệ.

Trang **Tra đơn** liệt kê sản phẩm × số lượng và trạng thái "Chờ thanh toán"; nút **Thanh toán bằng VietQR** lấy lại mã qua `GET /api/v1/widget/orders/{id}/payment`, chỉ cho đơn của chính khách còn chờ thanh toán. Nhân viên xác nhận đã nhận tiền bằng cách đổi trạng thái đơn sang Đã thanh toán; hủy đơn trả lại tồn kho.

Từ 29/11/2026 hộp thoại có thêm phần **Giao hàng** (họ tên người nhận, số điện thoại, địa chỉ, ghi chú) và **Thanh toán**: *Chuyển khoản (VietQR)* hoặc *Thanh toán khi nhận hàng*. Thông tin giao hàng được điền sẵn từ đơn gần nhất của tài khoản; chuyển khoản bị tắt nếu cửa hàng chưa bật tài khoản nhận tiền. Đơn thanh toán khi nhận hàng không có QR, không ở trạng thái "Chờ thanh toán"; nhân viên giao rồi đổi sang Đã giao. Thông tin giao hàng chỉ hiện cho chủ đơn và nhân viên, không hiện với người xem đơn bằng mã truy cập. Trang Đơn hàng của nhân viên hiện người nhận, số điện thoại (bấm để gọi), địa chỉ, ghi chú, phương thức thanh toán và kênh đặt (website/Telegram). Schema v15 thêm các cột này; đơn cửa hàng trước v15 được gán chuyển khoản và kênh theo khách (chat Telegram hay web).

## Phạm vi và thời hạn

- Mã có 256 bit ngẫu nhiên, dạng URL-safe dài 43 ký tự; DB chỉ lưu SHA-256. Không đặt mã trong URL, localStorage hay log ứng dụng.
- Mỗi đơn giữ tối đa một mã/quyền hiện tại, hết hạn sau 15 phút tính từ lúc cấp, không gia hạn lúc nhập. Phiên widget hết hạn hoặc kết thúc thì quyền cũng không dùng được.
- Lần nhập thành công ràng buộc mã vào một hội thoại có phiên widget còn hiệu lực. Gửi lại cùng mã từ cùng phiên được chấp nhận để phục hồi khi mất phản hồi; phiên khác bị từ chối.
- Mã chỉ cho xem đúng đơn được cấp quyền. Không đổi Customer của hội thoại, không mở các đơn khác cùng chủ, không gộp hồ sơ, không cấp quyền sửa/hủy đơn. (Đơn đã gắn với chính khách của hội thoại được xem không cần mã, xem mục trên.)
- Kiểm tra chủ đơn tại lúc cấp, nhập mã và tra cứu. Thay chủ đơn làm quyền cũ không còn hợp lệ.
- Không đổi trạng thái handoff khi nhập mã: AI vẫn dừng nếu đã chuyển nhân viên. Hội thoại đóng không nhận mã.
- Quyền được kiểm tra lại sau khi model chọn tool. Thu hồi, hết hạn hoặc kết thúc phiên trong lúc model chạy chặn phản hồi tra đơn mới.

## API và dữ liệu

| Method và path | Quyền | Kết quả |
|---|---|---|
| POST /api/v1/workspace/orders/{order_id}/access-code | Admin + CSRF | 201: order_id, code, expires_at; Cache-Control: no-store; đơn không tồn tại 404 |
| DELETE /api/v1/workspace/orders/{order_id}/access-code | Admin + CSRF | Thu hồi mã/quyền hiện tại; gọi lại vẫn thành công |
| POST /api/v1/widget/order-access | Phiên widget + CSRF | Payload order_id và code, cấm trường thừa; trả snapshot của chính phiên |
| GET /api/v1/widget/orders/{order_id} | Phiên widget đã cấp quyền đúng đơn | Chỉ trả order_id, status, tracking_code; không có quyền, hết hạn, đổi chủ hoặc thu hồi trả 404; no-store |

Nhập sai, hết hạn, sai chủ hoặc mã đã được dùng ở phiên khác cùng trả 400 với thông báo chung; thiếu/hết phiên trả 401, hội thoại đóng trả 409, sai định dạng trả 422. Giới hạn nhập mã 6 lần/phút/IP, vượt trả 429. GET /api/v1/widget/session bổ sung order_access gồm mã đơn và thời điểm hết quyền, không trả mã truy cập hoặc hash.

Migration v6 thêm bảng OrderAccess: order_id duy nhất, customer_id lúc cấp, token_hash, issued_by_id, expires_at và conversation_id sau khi sử dụng. Migration cộng thêm, giữ dữ liệu cũ, chạy lại không xóa quyền đã cấp. Việc cấp lại/thu hồi thay quyền hiện tại; chưa có lịch sử audit đầy đủ.

## Kiểm chứng và giới hạn

Chạy `python -m unittest app.tests.test_order_access -v`: bảy test bao phủ quyền admin/CSRF, validation/rate limit, phạm vi một đơn, cách ly phiên, retry, rotation, hết hạn, đổi chủ, kết thúc phiên, handoff, hai phiên tranh chấp, thu hồi khi model đang chờ và migration lặp lại. Bộ đầy đủ có 73 unittest đạt; frontend build đạt.

Khóa ghi và giới hạn bộ nhớ được kiểm chứng trên SQLite một API worker. Cần thiết kế lại giới hạn phân tán và kiểm chứng transaction trên PostgreSQL trước chạy nhiều worker. Việc giao mã phụ thuộc quy trình xác minh ngoài hệ thống; checkbox chỉ là nhắc admin, không phải bằng chứng kỹ thuật xác minh danh tính. M3 vẫn chờ người chấm, kênh thứ hai và cloud vẫn chưa hoàn tất.

QA trình duyệt trên DB riêng: admin cấp mã, widget nhập mã, câu hỏi có mã đơn gọi qwen3:4b thật và nhận đúng trạng thái/vận đơn. Sau thu hồi, lượt hỏi tiếp chuyển nhân viên, không tạo câu trả lời tra đơn mới; lịch sử trả lời hợp lệ trước đó vẫn giữ. Kiểm tra trực quan desktop và khung iframe 390 pixel cho admin/widget; không chạy lại benchmark RAG.
