# Kịch bản bảo vệ trực tiếp: Đề tài 07 (Agentic RAG Helpdesk)

Lời thoại từng phần (ai nói gì, lúc nào): [LOI_THOAI_BAO_VE.md](LOI_THOAI_BAO_VE.md).

Thầy chấm khoảng 21 nhóm trong 4 giờ 30 phút, mỗi nhóm khoảng 10–15 phút. Buổi chấm không dùng PowerPoint: mở sẵn tab trình duyệt theo vai trò và màn hình CSDL/Log trước khi lên. Nhóm chỉ trình diễn đúng 3 bước của đề. Kịch bản này dựa trên bản kiểm chứng ngày 29/11/2026 trong [KICH_BAN_DEMO.md](KICH_BAN_DEMO.md).

## Chạy ở đâu

Chạy **máy local có GPU**. Mỗi câu trả lời mất 2–12 giây. Trên Railway (CPU), mỗi câu mất 1–2 phút; 4 câu hỏi sẽ tốn 4–8 phút chờ, quá nửa thời gian của nhóm. Link Railway `https://dacn-rag.vercel.app` chỉ để dự phòng khi máy demo hỏng; khi dùng thì báo trước "bản trực tuyến chạy CPU nên chậm".

## Chuẩn bị (tối hôm trước)

1. **Xóa file thử BT20 khỏi Kho tri thức.** File `chinh-sach-binh-giu-nhiet-BT20.pdf` đã được nạp khi kiểm chứng ngày 29/11. Hệ thống chặn file trùng nội dung, nên nếu không xóa thì lúc lên bục bấm tải sẽ báo "Nội dung tài liệu đã tồn tại". Đăng nhập `admin` → **Kho tri thức** → xóa đúng file đó. Không xóa 12 tài liệu FPT Shop. Nếu dự phòng bằng Railway, kiểm tra Kho tri thức trên đó cũng theo cách này.
2. **Giữ model trong bộ nhớ.** Mặc định Ollama gỡ model sau 5 phút không dùng, nên lúc chờ đến lượt model sẽ bị gỡ và câu đầu tiên chậm. Thêm dòng `LLM_KEEP_ALIVE=3h` vào `.env`, rồi khởi động lại backend.
3. **Chọn sẵn mã đơn.** Đăng nhập tài khoản khách demo, vào **Đơn hàng của tôi**, ghi lại một mã đơn (ví dụ dạng `DH261129…`). Chọn thêm một mã đơn **của khách khác** để demo phần không lộ thông tin, nếu còn thời gian.
4. **Chạy thử trọn kịch bản một lần.** Đo thời gian. Sau đó xóa lại file BT20 như bước 1.

## Chuẩn bị (15 phút trước lượt)

Mở các cửa sổ sau và xếp sẵn để chuyển nhanh (Alt+Tab):

| Cửa sổ | Nội dung | Ghi chú |
|---|---|---|
| Chrome, cửa sổ thường, tab 1 | **Admin**: `/` → Kho tri thức | Đăng nhập `admin` |
| Chrome, cửa sổ thường, tab 2 | **Khách**: `/chat` | Đăng nhập khách demo. Cookie khách khác cookie nhân viên nên dùng chung cửa sổ được |
| Chrome ẩn danh (hoặc profile khác) | **Nhân viên**: `/` → Hội thoại | Đăng nhập tài khoản nhân viên. Phải là cửa sổ riêng vì admin và nhân viên dùng chung cookie phiên |
| Terminal 1 | **Log backend**: cửa sổ đang chạy `uvicorn` | Thấy các request `POST …/documents`, `POST …/widget/messages` hiện ra khi thao tác |
| Terminal 2 | **Log Ollama**: cửa sổ `scripts/start-ollama.ps1` | Thấy request `/api/embed`, `/api/chat`, chứng minh model chạy tại chỗ |
| Terminal 3 | **CSDL**: `python scripts/demo_watch.py` | Chỉ đọc, tự cập nhật 3 giây/lần: tài liệu + đoạn, trích dẫn + `tool_trace`, ticket + tóm tắt |

Tài khoản và mật khẩu demo: xem README (không ghi vào tài liệu này).

Ngay trước khi lên, gửi một câu hỏi bất kỳ ở tab Khách để nạp model vào GPU (khởi động nguội mất khoảng 10–20 giây). Sau đó bấm **Chat mới** ở đầu khung chat để có hội thoại trống.

**Bắt buộc bấm Chat mới.** Hội thoại hiện tại của khách phải ở trạng thái mở. Nếu hội thoại đang chờ nhân viên, đã được tiếp nhận hoặc đã được giải quyết (ví dụ còn lại từ lần chạy thử), tin nhắn mới sẽ chuyển thẳng cho nhân viên và AI không trả lời ở bước 2.

## Trình diễn (mục tiêu 10 phút, chừa thời gian hỏi đáp)

| Thời gian | Bước | Thao tác | Nói / chỉ ra |
|---|---|---|---|
| 0:00–0:30 | Mở đầu | Đứng ở tab Admin | "Hệ thống hỗ trợ khách hàng đa kênh (Website, Telegram) dùng RAG chạy tại chỗ: Qdrant embedded, Ollama qwen3:4b. Nhóm em trình diễn 3 bước của đề." |
| 0:30–3:00 | **1. Nạp tài liệu** | Tab Admin → **Tải tài liệu** → chọn `docs/demo/chinh-sach-binh-giu-nhiet-BT20.pdf` | Trạng thái chuyển "Đã lập chỉ mục", hiện số đoạn (11 đoạn với PDF). Bấm **Xem nội dung** để thấy các đoạn đã chia. Chuyển sang **CSDL**: dòng mới trong `knowledge_documents`, trạng thái `indexed`, số đoạn, `index_version`, 3 đoạn đầu kèm số trang. Nói: "File này là chính sách giả định, không có trong 12 tài liệu FPT Shop, nên trả lời đúng là nhờ file vừa nạp." |
| 3:00–5:30 | **2a. Hỏi trong tài liệu** | Tab Khách: "Phí giao hàng của bình giữ nhiệt BT20 là bao nhiêu?" | Câu trả lời: 30.000 đồng cho đơn dưới 500.000 đồng, mục nguồn ghi `chinh-sach-binh-giu-nhiet-BT20.pdf`. Mở nguồn để thấy câu gốc. **CSDL**: `trích dẫn: …BT20.pdf (Trang 2), score …, chunk …` |
| | **2b. Ngoài phạm vi** | "Thủ đô của nước Pháp là gì?" | "Tôi chưa tìm thấy đủ thông tin trong tài liệu…", không có nguồn, không bịa |
| 5:30–7:30 | **3a. Tool Calling tra đơn** | "Kiểm tra đơn hàng #<mã đơn đã chọn>" | Trả về trạng thái, sản phẩm, thanh toán. Tab **Nhân viên** → mở hội thoại → **Nhật ký công cụ** dưới tin khách: `lookup_order`, "Tìm thấy đơn trong phạm vi được phép". **CSDL**: `tool_trace: {"tool": "lookup_order", "status": "executed", "outcome": "found"}`. Nói: "Giá và trạng thái đọc từ CSDL, model không tự sinh." |
| 7:30–10:00 | **3b. Khách bức xúc → nhân viên** | "Shop làm ăn kiểu gì vậy, giao hàng trễ cả tuần, bực mình quá!" | Tab Khách: "Đang chờ nhân viên", có hạn phản hồi, AI dừng trả lời. Tab Nhân viên: hội thoại ưu tiên **Cao**, ticket có **tóm tắt** các tin gần nhất. Bấm **Tiếp nhận**, gõ trả lời; tin hiện ngay ở tab Khách. **CSDL**: ticket `ưu tiên high`, hội thoại `handoff_requested` rồi `assigned`, kèm tóm tắt |

Nếu còn thời gian (chỉ khi thầy hỏi): hỏi mã đơn của khách khác → hệ thống không trả thông tin và chuyển nhân viên; mở Telegram gõ `/start` để chứng minh kênh thứ hai dùng chung backend.

## Câu hỏi có thể gặp

- **Chunking thế nào?** PDF giữ số trang, DOCX giữ đoạn và bảng; mỗi đoạn có `chunk_index`, trang và vị trí, xem được trong Kho tri thức và bảng `document_chunks`. Vector lưu trong Qdrant embedded kèm `index_version`; khi xóa hoặc lập chỉ mục lại, phiên bản cũ bị loại khỏi truy xuất.
- **Làm sao biết AI không bịa?** Câu trả lời chỉ được sinh khi có đoạn truy xuất đạt ngưỡng điểm (`RAG_MIN_SCORE`, mặc định 0,35); không có đoạn nào đạt thì từ chối. Mỗi câu trả lời lưu trích dẫn (file, trang, điểm, câu gốc). Đánh giá 72 ca do nhóm duyệt tay: dev 24/24, test 47/48 quyết định đúng (chương 6 báo cáo).
- **Tool Calling khác gì tra cứu thường?** Model chọn công cụ (`lookup_order`, `handoff`, `rag`) theo JSON Schema. Backend kiểm tra quyền: chỉ đơn của chính khách. Kết quả ghi vào `messages.tool_trace` để nhân viên kiểm tra.
- **Phát hiện bức xúc thế nào?** Bộ phân loại theo luật (cụm từ như "bực mình", "thất vọng", "tức giận"; câu hỏi chính sách về đổi trả hay khiếu nại vẫn đi RAG) chạy trước khi gọi model, nên chuyển ngay, không phụ thuộc model. Model cũng có thể chọn công cụ `handoff` khi khách cần người thật. Khi chuyển, hệ thống tạo ticket ưu tiên cao và tính SLA.
- **Tóm tắt lấy từ đâu?** Tóm tắt trích nguyên văn các tin gần nhất của khách và AI (`refresh_handoff_summary`), không dùng LLM viết lại, nên không thêm chi tiết sai. Nhân viên đọc tóm tắt là nắm được ngữ cảnh mà không cần cuộn lại lịch sử.
- **Vì sao số tiền chuyển khoản là 8.990₫ trong khi giá 8.990.000₫?** Bản demo chia số tiền chuyển khoản cho 1000 (`pay_amount`) để thử VietQR thật với số tiền nhỏ.

## Sự cố và cách xử lý

| Sự cố | Xử lý |
|---|---|
| Tải file báo "Nội dung tài liệu đã tồn tại" | Quên bước xóa BT20. Tải bản `chinh-sach-binh-giu-nhiet-BT20.docx` (cùng nội dung, khác hash, 30 đoạn) |
| Câu trả lời chậm hơn 30 giây | Model bị gỡ khỏi GPU. Vừa chờ vừa giải thích luồng trên màn hình CSDL/Log; lần sau đặt `LLM_KEEP_ALIVE` |
| AI không trả lời, tin nhắn chuyển thẳng cho nhân viên | Hội thoại cũ chưa mở. Bấm **Chat mới** ở tab Khách rồi hỏi lại |
| Máy local hỏng | Chuyển sang `https://dacn-rag.vercel.app`, báo trước mỗi câu mất 1–2 phút |
