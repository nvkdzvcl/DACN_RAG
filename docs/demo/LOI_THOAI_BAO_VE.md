# Lời thoại bảo vệ 10–15 phút: Đề tài 07 (Agentic RAG Helpdesk)

Đi kèm [KICH_BAN_BAO_VE.md](KICH_BAN_BAO_VE.md) (chuẩn bị máy, mở cửa sổ, xử lý sự cố). Tài liệu này ghi **ai nói gì, lúc nào**. Mục tiêu nói xong trong khoảng 11 phút, chừa 3–4 phút cho thầy hỏi. Lời thoại để đọc cho quen, lúc trình bày nói theo ý, không đọc thuộc.

## Phân vai

Phân theo bảng phân công trong báo cáo. Nhóm tự đổi nếu muốn.

| Người | Vai lúc demo | Phần nói |
|---|---|---|
| **Vinh** | Dẫn dắt | Mở đầu, kết luận |
| **Khanh** | Giải thích kỹ thuật RAG | Kiến trúc, bước 1, bước 2 |
| **Vũ** | **Lái máy** suốt buổi: thao tác Admin, Khách, Nhân viên | Nói phần giao diện Inbox ở bước 3b |
| **Huy** | Chỉ màn hình CSDL/Log | Bước 3a (Tool Calling), đọc số liệu ở phần kết |

Quy ước: **[THAO TÁC]** là việc Vũ làm trên máy. **[CSDL]** là lúc Huy chỉ vào cửa sổ `demo_watch.py`.

## Dòng thời gian

| Mốc | Phần | Người nói |
|---|---|---|
| 0:00–1:00 | Mở đầu | Vinh |
| 1:00–2:00 | Kiến trúc | Khanh |
| 2:00–4:30 | Bước 1: nạp tài liệu | Khanh |
| 4:30–7:00 | Bước 2: hỏi có nguồn, hỏi ngoài phạm vi | Khanh |
| 7:00–8:45 | Bước 3a: tra đơn bằng Tool Calling | Huy |
| 8:45–10:30 | Bước 3b: khách bức xúc, chuyển nhân viên | Vũ |
| 10:30–11:30 | Kết quả và hạn chế | Huy, Vinh |

---

## 0:00–1:00 · Mở đầu (Vinh)

> "Chúng em là nhóm 2B, đề tài 07: Trợ lý AI hỗ trợ khách hàng đa kênh theo hướng Agentic RAG.
>
> Bài toán là: nhân viên chăm sóc khách hàng phải trả lời đi trả lời lại cùng các câu về chính sách, tra đơn thủ công, và khách bức xúc thì dễ bị bỏ sót. Hệ thống của nhóm cho AI trả lời câu hỏi chính sách **kèm nguồn**, **từ chối** khi tài liệu không có, **tra đơn** qua công cụ có kiểm tra quyền, và **chuyển sang nhân viên thật** khi khách bức xúc.
>
> Khách dùng được qua Website và Telegram, nhân viên làm việc trên một Inbox chung. Hôm nay nhóm em trình diễn đúng 3 bước của đề trên máy chạy local."

## 1:00–2:00 · Kiến trúc (Khanh)

[THAO TÁC] Để màn hình ở tab Admin. Khanh chỉ lần lượt các cửa sổ terminal.

> "Hệ thống gồm giao diện React cho khách và nhân viên, API viết bằng FastAPI. Dữ liệu nghiệp vụ lưu trong SQLite, vector lưu trong Qdrant chạy nhúng. Mô hình ngôn ngữ qwen3:4b và mô hình embedding embeddinggemma chạy **tại chỗ** bằng Ollama, không gửi dữ liệu khách ra dịch vụ bên ngoài.
>
> Cửa sổ này là log backend, cửa sổ này là log Ollama, còn cửa sổ này là CSDL. Mỗi bước tí nữa thầy sẽ thấy dữ liệu được ghi vào đây."

## 2:00–4:30 · Bước 1: Admin nạp tài liệu mới (Khanh)

[THAO TÁC] Tab Admin → **Kho tri thức** → **Tải tài liệu** → chọn `chinh-sach-binh-giu-nhiet-BT20.pdf`.

> "Đây là một file chính sách giả định cho sản phẩm bình giữ nhiệt BT20. Nội dung này **không có** trong 12 tài liệu FPT Shop đã nạp sẵn. Vì vậy nếu lát nữa AI trả lời đúng, đó là nhờ file vừa tải lên."

[THAO TÁC] Chờ trạng thái chuyển **Đã lập chỉ mục** (khoảng 7 giây), bấm **Xem nội dung**.

> "Khi tải lên, hệ thống đọc chữ từ PDF, giữ số trang, rồi chia thành các đoạn khoảng 180 từ, gối nhau 30 từ để câu không bị cắt mất ngữ cảnh. Mỗi đoạn được embedding thành vector và lưu vào Qdrant. File này ra 11 đoạn."

[CSDL] Huy chỉ mục **1) KHO TRI THỨC**.

> "Trong CSDL có một dòng mới ở bảng `knowledge_documents`, trạng thái `indexed`, 11 đoạn, kèm mã phiên bản chỉ mục. Ba dòng bên dưới là các đoạn đầu kèm số trang, nằm trong bảng `document_chunks`."

## 4:30–7:00 · Bước 2: Khách hỏi (Khanh)

[THAO TÁC] Chuyển sang tab Khách. Gõ: **"Phí giao hàng của bình giữ nhiệt BT20 là bao nhiêu?"**

Trong lúc chờ AI trả lời, Khanh nói:

> "Câu hỏi cũng được biến thành vector. Qdrant tìm các đoạn gần nghĩa nhất bằng độ tương đồng cosine. Chỉ những đoạn đạt ngưỡng 0,35 mới được dùng.
>
> Điểm quan trọng là AI **không viết tự do**. Mô hình chỉ được **chọn câu** từ các đoạn tìm được, câu trả lời ghép từ nguyên văn câu trong tài liệu, sau đó qua thêm một lượt kiểm duyệt. Trước khi lưu, hệ thống kiểm tra lại tài liệu nguồn vẫn còn hiệu lực."

[THAO TÁC] Câu trả lời hiện ra: *30.000 đồng cho đơn dưới 500.000 đồng*. Bấm mở **nguồn**.

> "AI trả lời đúng và ghi nguồn là file BT20, trang 2. Bấm vào nguồn thấy đúng câu gốc."

[CSDL] Huy chỉ mục **2)**, dòng `trích dẫn: …BT20.pdf (Trang 2), score 0.69`.

> "Trích dẫn được lưu cùng tin nhắn: tên file, trang, mã đoạn, và điểm tương đồng 0,69, cao hơn ngưỡng."

[THAO TÁC] Gõ: **"Thủ đô của nước Pháp là gì?"**

> "Câu này nằm ngoài phạm vi. Hệ thống có hai lớp chặn: đoạn tìm được phải đạt ngưỡng, và phải có câu trong tài liệu trả lời được câu hỏi. Ở đây không qua được nên hệ thống **từ chối**, không có nguồn, không bịa. Model không được dùng kiến thức chung để trả lời thay tài liệu."

## 7:00–8:45 · Bước 3a: Tra đơn bằng Tool Calling (Huy)

[THAO TÁC] Tab Khách, gõ: **"Kiểm tra đơn hàng #<MÃ ĐƠN>"** (mã đã chọn trước).

> "Ở đây AI không đọc tài liệu mà gọi công cụ. Mô hình chỉ được chọn một trong ba công cụ cố định: `lookup_order`, `handoff` hoặc `rag`, theo một cấu trúc JSON giới hạn sẵn.
>
> Việc tra dữ liệu do **backend** làm. Backend kiểm tra đơn này có đúng là của khách đang chat không rồi mới trả kết quả. Trạng thái, sản phẩm và số tiền đọc thẳng từ CSDL, mô hình không tự sinh ra được."

[CSDL] Chỉ dòng `tool_trace: {"tool": "lookup_order", "status": "executed", "outcome": "found"}`.

> "Mỗi lần gọi công cụ đều được ghi lại trong cột `tool_trace` của bảng `messages`. Nhân viên cũng xem được trong mục Nhật ký công cụ."

Nếu còn thời gian: [THAO TÁC] gõ mã đơn của khách khác.

> "Với đơn không phải của mình, hệ thống không trả thông tin nào mà chuyển sang nhân viên."

## 8:45–10:30 · Bước 3b: Khách bức xúc, chuyển nhân viên (Vũ)

[THAO TÁC] Tab Khách, gõ: **"Shop làm ăn kiểu gì vậy, giao hàng trễ cả tuần, bực mình quá!"**

> "Tin nhắn này có dấu hiệu bức xúc. Hệ thống nhận ra bằng bộ luật cụm từ, chạy **trước** khi gọi mô hình, nên chuyển ngay, không phụ thuộc AI. Khung chat của khách chuyển sang 'Đang chờ nhân viên', có hạn phản hồi, và AI ngừng trả lời."

[THAO TÁC] Chuyển sang cửa sổ ẩn danh, tab **Nhân viên → Hội thoại**.

> "Bên nhân viên, hội thoại hiện ở đầu danh sách với mức ưu tiên **Cao**. Ticket có sẵn bản tóm tắt: các tin gần nhất của khách và AI, trích nguyên văn, nên nhân viên nắm được bối cảnh mà không cần đọc lại từ đầu."

[THAO TÁC] Bấm **Tiếp nhận**, gõ trả lời, chuyển về tab Khách để thấy tin hiện ngay.

> "Nhân viên tiếp nhận và trả lời, khách nhận được ngay. Từ lúc này AI không chen vào. Nếu AI đang sinh dở một câu trả lời thì câu đó bị bỏ, không gửi cho khách."

[CSDL] Huy chỉ mục **3)**: ticket `ưu tiên high`, hội thoại `assigned`, kèm tóm tắt.

## 10:30–11:30 · Kết quả và hạn chế (Huy, rồi Vinh)

**Huy:**
> "Về kết quả đo, chi tiết ở Chương 6:
> - Bộ đánh giá RAG 72 câu, được nhóm duyệt nhãn từng câu. Hệ thống trả lời đúng và đủ nguồn 46/46 câu, từ chối đúng 25/26 lần. Recall@5 đạt 100%.
> - Các API không gọi mô hình có độ trễ p95 dưới 0,25 giây, so với mục tiêu 1 giây.
> - Có hơn 300 test tự động cho backend, chạy trên CI."

**Vinh:**
> "Nhóm em cũng xin nêu thẳng các hạn chế:
> - Nhãn đánh giá do chính nhóm duyệt, chưa có người duyệt độc lập.
> - Bản triển khai trực tuyến chạy CPU nên mỗi câu trả lời mất 1–2 phút, trong khi máy có GPU chỉ mất 10–20 giây.
> - SQLite chỉ có một worker. Hướng phát triển là chuyển sang PostgreSQL và tăng số worker.
>
> Phần trình bày của nhóm em đến đây là hết, mời thầy đặt câu hỏi."

---

## Bản rút gọn 7 phút (khi thầy yêu cầu nhanh)

Bỏ phần kiến trúc, bỏ thao tác **Xem nội dung**, bỏ phần thử mã đơn của khách khác. Mỗi bước chỉ nói 1–2 câu chính:
- **Bước 1:** "File chia thành 11 đoạn, đã lưu vào Qdrant, đây là dòng trong CSDL."
- **Bước 2:** "Có nguồn trang 2, điểm 0,69. Câu ngoài phạm vi không đạt ngưỡng nên bị từ chối."
- **Bước 3a:** "Mô hình chỉ chọn công cụ, backend kiểm tra quyền, đây là `tool_trace`."
- **Bước 3b:** "Bộ luật phát hiện bức xúc, ticket ưu tiên cao kèm tóm tắt, nhân viên tiếp nhận."

## Thầy hỏi: trả lời nhanh

| Câu hỏi | Trả lời 1–2 câu | Ai trả lời |
|---|---|---|
| Nếu xóa hoặc lập chỉ mục lại tài liệu trong lúc AI đang trả lời thì sao? | Mỗi đoạn mang `index_version`. Trước khi lưu câu trả lời, backend kiểm tra lại tài liệu còn `indexed` và cùng phiên bản (`sources_current`). Nếu không còn thì bỏ câu trả lời và từ chối. | Khanh |
| Sao không để model tự tra DB? | Model chỉ chọn tên công cụ. Backend tự kiểm tra đơn thuộc khách đang chat, nên có lừa model cũng không xem được đơn người khác. | Huy |
| Cosine là gì, ngưỡng 0,35 ở đâu ra? | Cosine đo góc giữa vector câu hỏi và vector đoạn, càng gần 1 càng cùng nghĩa. Trên tập dev nhóm thử 0,25, 0,35, 0,45 và 0,55: mức 0,35 giữ nguồn đúng cho 15/15 câu có đáp án, còn 0,45 bắt đầu làm mất câu. Ngưỡng giữ cố định khi chạy tập test (`docs/RAG_EVALUATION.md`). | Khanh |
| Chunk thế nào? | Khoảng 180 từ mỗi đoạn, gối nhau 30 từ. PDF giữ số trang, DOCX giữ đoạn và bảng. | Khanh |
| p50, p95 là gì? | Mức thời gian mà 50% (hoặc 95%) số yêu cầu nhanh hơn. p95 cho biết những lần chậm, nên nhóm dùng p95 làm tiêu chí. | Huy |
| RPO, RTO? | RPO là lượng dữ liệu tối đa có thể mất, phụ thuộc chu kỳ sao lưu 24 giờ. RTO là thời gian để hệ thống chạy lại. Đã có công cụ sao lưu và khôi phục kèm kiểm tra hash; mốc 60 phút chưa được đo bằng một lần diễn tập chính thức. | Huy |
| Vì sao chạy model local? | Dữ liệu khách không rời máy chủ và không tốn phí API. Đổi lại cần GPU để đủ nhanh. | Vinh |
| Phát hiện bức xúc có dùng AI không? | Không. Đó là bộ luật cụm từ, chạy trước khi gọi model; model chỉ chọn `handoff` khi khách đòi gặp người thật. | Vũ |
| Tóm tắt cho nhân viên có dùng AI không? | Không. Tóm tắt trích nguyên văn các tin gần nhất, nên không thêm chi tiết sai. | Vũ |
| Ca sai duy nhất là gì? | test-026: tài liệu có câu trả lời (chỉ nhận thứ Hai đến thứ Bảy) nhưng hệ thống từ chối. Đây là lỗi an toàn, tức từ chối nhầm chứ không bịa. | Khanh |
