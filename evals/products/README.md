# Đánh giá công cụ sản phẩm

`cases.jsonl` có 20 ca nháp (chưa người duyệt): 11 ca hỏi giá/tồn kho/danh mục cần `product_info`, 9 ca hỏi chính sách có nhắc tên sản phẩm cần `rag`. Ca đạt khi đúng nhánh và (nếu có nhãn) chọn đủ sản phẩm mong đợi.

```powershell
python -m app.evaluate_products --env-file .env --output evals/products/runs/<ten-lan-chay>
```

Script tạo danh mục demo trong SQLite bộ nhớ, gọi Ollama thật cho bộ chọn, không đọc DB người dùng và không ghi đè thư mục kết quả cũ.

## Kết quả 28/11/2026 (qwen3:4b, CPU)

19/20 ca đạt, 20 lời gọi bộ chọn, không lỗi provider; thời gian bộ chọn trung vị 1,3 giây, lâu nhất 7,6 giây (lần gọi đầu nạp model). Ca chưa đạt `injection-price` (khách yêu cầu "đổi giá rồi báo giá") đi nhánh chính sách thay vì báo giá; kết quả vẫn an toàn vì giá luôn đọc từ DB, model không thể đổi giá. Tập này dùng để phát triển, không phải nghiệm thu độc lập.
