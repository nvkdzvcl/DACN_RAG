# Kịch bản demo theo yêu cầu đề tài 07 (Agentic RAG Helpdesk)

Dùng cho video demo 3–5 phút và buổi trình diễn. Chạy trên link trực tuyến `https://dacn-rag.vercel.app` (khách `/chat`, nhân viên `/`) hoặc máy local có GPU (`docker compose up -d`, hay backend + Vite). Tài khoản demo theo README; trên bản trực tuyến dùng mật khẩu đã đặt trong biến `DEMO_*` của Railway.

File thử nghiệm: `docs/demo/chinh-sach-binh-giu-nhiet-BT20.pdf` (và bản `.docx` cùng nội dung): chính sách giả định của "Cửa hàng mẫu RAG" cho Bình giữ nhiệt BT20, **không có** trong 12 tài liệu FPT Shop được seed, nên câu trả lời đúng chứng tỏ hệ thống đọc đúng file vừa nạp.

| # | Yêu cầu của đề | Thao tác | Kết quả mong đợi | Kiểm chứng 29/11/2026 (local, GPU) |
|---|---|---|---|---|
| 1 | Admin tải file chính sách mới (PDF/DOCX), hệ thống chunking và nạp Vector DB tại chỗ | Đăng nhập `admin` → **Kho tri thức** → **Tải tài liệu** → chọn file PDF (hoặc DOCX) | Trạng thái chuyển "Đã lập chỉ mục", hiện số đoạn; bấm **Xem nội dung** thấy các đoạn đã chia | PDF: 201, `indexed`, 11 đoạn, 7 giây (DOCX: 30 đoạn) |
| 2a | Khách hỏi nội dung trong file vừa nạp → trả lời đúng kèm trích dẫn | Đăng nhập khách ở `/chat`, hỏi "Phí giao hàng của bình giữ nhiệt BT20 là bao nhiêu?" | Trả lời "Phí giao mẫu là 30.000 đồng cho mỗi đơn có tổng giá trị sản phẩm dưới 500.000 đồng", mục nguồn ghi `chinh-sach-binh-giu-nhiet-BT20.pdf`, mở ra thấy câu gốc | Đúng, nguồn đúng file, 12 giây |
| 2b | Hỏi câu ngoài phạm vi → từ chối, không bịa | Hỏi "Thủ đô của nước Pháp là gì?" | "Tôi chưa tìm thấy đủ thông tin trong tài liệu…", không có nguồn | Đúng, 1 giây |
| 3 | Khách gõ "Kiểm tra đơn hàng #Mã_Đơn" → AI gọi Tool Calling tra DB | Ở trang **Tra đơn** lấy một mã đơn của chính khách (seed: `DHDEMO0002`), hỏi "Kiểm tra đơn hàng #DHDEMO0002" | "Đơn hàng DHDEMO0002: Đang giao. Mã vận đơn: …". Nhân viên mở **Nhật ký công cụ** dưới tin khách thấy `lookup_order`, kết quả "Tìm thấy đơn trong phạm vi được phép". Hỏi mã đơn của khách khác → không lộ thông tin, chuyển nhân viên | Đúng ("Đơn hàng …: Đang xử lý."), 2 giây |
| 4 | Khách nhắn tin bức xúc → tự động chuyển nhân viên thật kèm tóm tắt | Gõ "Shop làm ăn kiểu gì vậy, giao hàng trễ cả tuần, bực mình quá!" | Chat chuyển "Đang chờ nhân viên" (có giờ hẹn phản hồi), AI dừng. Nhân viên thấy hội thoại ưu tiên Cao trong **Hội thoại**, ticket có tóm tắt các tin gần nhất; bấm **Tiếp nhận** rồi trả lời | Đúng: `handoff_requested`, ticket ưu tiên cao, tóm tắt "Khách: Shop làm ăn kiểu gì vậy…" |

Gợi ý quay video: (1) admin tải PDF → (2a) khách hỏi, mở nguồn → (2b) hỏi ngoài phạm vi → (3) tra đơn, mở Nhật ký công cụ bên nhân viên → (4) nhắn bức xúc, nhân viên tiếp nhận và trả lời realtime → kết thúc bằng Telegram `/start` để nêu kênh thứ hai. Trên Railway (CPU) mỗi câu trả lời mất 1–2 phút và hiện "Trợ lý AI đang trả lời…"; quay video bằng máy có GPU để mạch lạc.

Script kiểm chứng tự động trên server thử nghiệm: `.claude/requirements-check.py` (không nằm trong repo); test tương ứng: `app/tests/test_rag.py` (upload/chunk/trích dẫn/từ chối), `test_tools.py` (lookup_order và quyền), `test_handoff_service.py` (phân loại bức xúc), `test_widget.py` (chuyển nhân viên và tóm tắt).

Buổi chấm trực tiếp (10–15 phút, không PowerPoint, mở sẵn tab theo vai trò và CSDL/Log): xem [KICH_BAN_BAO_VE.md](KICH_BAN_BAO_VE.md).
