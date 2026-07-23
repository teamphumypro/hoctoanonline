# Học Toán Online – Editor AST

Dự án mới lấy **Document Editor** làm trung tâm.

## Kiến trúc

Word / PDF / Ảnh / Scan / Copy-Paste  
→ Document Mode  
→ Parser tạo AST  
→ Question Mode  
→ Exam Engine  
→ Student Editor  
→ Auto Grading / AI Grading Adapter

## Chức năng chính

### Giáo viên

- Dán nguyên đề từ Word vào trình soạn thảo.
- Giữ định dạng cơ bản: đậm, nghiêng, danh sách, bảng, ảnh.
- Chèn công thức trực quan bằng MathLive.
- Upload DOCX, PDF, ảnh hoặc scan để đưa nội dung vào Document Mode.
- Bấm **Tách câu hỏi** để tạo cây đề theo Phần và Câu.
- Chỉnh loại từng câu:
  - Trắc nghiệm
  - Đúng/Sai
  - Điền từ
  - Tự luận
- Chỉnh nội dung, phương án, đáp án, điểm và hướng dẫn giải.
- Xuất bản đề.

### Học sinh

- Làm bài trực tiếp trên web.
- Nhập công thức bằng MathLive.
- Gõ lời giải tự luận.
- Vẽ tay hoặc viết tay trên canvas.
- Nộp bài và nhận điểm phần khách quan.

## Chạy local

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Mở:

```text
http://127.0.0.1:8000
```

## Deploy Render

Đẩy toàn bộ nội dung thư mục này lên **thư mục gốc** repository GitHub.

Sau đó trên Render:

```text
New → Blueprint → chọn repository → Deploy
```

Render sẽ đọc `render.yaml`, dùng Docker và không chạy `npm install`.

## Giới hạn bản V1

- Parser là parser quy tắc chạy cục bộ, chưa dùng AI.
- Công thức MathLive tải từ CDN.
- Word Equation/MathType không phải lúc nào cũng được clipboard chuyển hoàn hảo; editor vẫn giữ ảnh hoặc HTML mà Word cung cấp.
- AI grading adapter đang tắt mặc định.

## Word/MathType trong V1.2

- Khi dán từ Word, trình duyệt sẽ tải các blob hình thật trong clipboard lên `/api/media` và thay URL tạm bằng URL máy chủ.
- Nếu Word chỉ gửi URL cục bộ `file:///...`, hệ thống hiển thị cảnh báo rõ ràng thay vì biểu tượng ảnh hỏng.
- Khi chọn file DOCX gốc, backend dùng LibreOffice xuất HTML và sao chép ảnh/MathType preview vào thư mục uploads, giúp giữ hiển thị tốt hơn nhiều so với `python-docx` thuần văn bản.
- MathType dạng OLE được giữ dưới dạng ảnh hiển thị; muốn chuyển thành công thức có thể sửa trực quan bằng MathLive sau khi tách câu.
