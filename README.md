# OCR Việt

Chuyển **PDF scan / ảnh chụp tài liệu** thành chữ (Markdown hoặc .txt) — tiếng Anh và tiếng Việt.
Chạy **hoàn toàn trên máy**: không gửi file đi đâu, dùng được khi không có Internet.

Mục đích chính: đổi các PDF dạng ảnh (hợp đồng scan, bản ký) sang chữ để AI đọc nhanh và tốn ít token hơn
(ví dụ hợp đồng scan 191 trang: ~105 nghìn token chữ thay vì gửi 191 ảnh trang).

## Cài đặt (Windows)

**Bản không cần cài (máy công ty):** vào [Releases](../../releases/latest), tải **OCR-Viet-win.zip**,
chuột phải → **Extract All**, mở thư mục vừa giải nén, bấm đúp **OCR Viet.exe**. Nên giải nén vào một chỗ cố định
(ví dụ `Documents\OCR Viet`) để lệnh cho Claude luôn trỏ đúng.

**Bản cài đặt (máy cá nhân):**

1. Vào trang [Releases](../../releases/latest), tải file **OCR-Viet-Setup.exe**.
2. Bấm đúp file vừa tải. Nếu Windows hiện "Windows protected your PC", bấm **More info → Run anyway**
   (ứng dụng chưa mua chứng thư ký số nên Windows cảnh báo).
3. Ứng dụng tự cài vào máy (không cần quyền admin) và tạo biểu tượng **OCR Viet** ngoài Desktop.

## Cách dùng

1. Mở **OCR Viet**.
2. Kéo thả file PDF/ảnh vào ô lớn, hoặc bấm **Chọn file…** (chọn được nhiều file).
3. Chờ thanh tiến độ chạy xong. Kết quả được lưu vào thư mục **Downloads** (hoặc cạnh file gốc nếu chọn), tên `ten-file.ocr.md`. Nếu thư mục không cho ghi (ổ mạng chỉ đọc), app tự lưu vào Downloads; bấm **Lưu thành…** để chọn chỗ khác.
4. Bấm **Copy toàn bộ chữ** để dán vào Claude/ChatGPT, hoặc **Mở thư mục chứa file**.

Tuỳ chọn:
- **Ngôn ngữ**: để *Tự nhận biết* (mặc định). Chỉ chọn *Tiếng Việt* nếu tài liệu toàn tiếng Việt.
- **Định dạng**: *Markdown* (khuyên dùng cho AI) hoặc *Văn bản .txt*.
- **OCR lại cả trang đã có chữ**: dùng khi PDF có chữ nhưng copy ra bị lỗi font / sai.

## Dùng bằng dòng lệnh (cho Claude / script)

Sau khi mở ứng dụng lần đầu, có sẵn lệnh `%USERPROFILE%\OCRViet\ocrviet.cmd`:

```bat
%USERPROFILE%\OCRViet\ocrviet.cmd check "D:\Hop dong\scan.pdf"        :: PDF có cần OCR không?
%USERPROFILE%\OCRViet\ocrviet.cmd convert "D:\Hop dong\scan.pdf"      :: tạo scan.ocr.md cạnh file gốc
%USERPROFILE%\OCRViet\ocrviet.cmd convert scan.pdf --pages 1-10 --stdout
%USERPROFILE%\OCRViet\ocrviet.cmd doctor                               :: kiểm tra engine
```

## Cách hoạt động

Mỗi trang:
1. Trang đã có lớp chữ thật → lấy chữ trực tiếp (chính xác 100%, tức thì).
2. Trang dạng ảnh → render 300 DPI rồi OCR:
   - **Tesseract 5 (LSTM, eng+vie)** đọc trước — chính xác nhất trên hợp đồng tiếng Anh.
   - Nếu trang là tiếng Việt → đọc lại bằng **PaddleOCR (PP-OCRv4, phát hiện dòng chữ) + VietOCR (nhận dạng)**,
     cùng kiến trúc với [vietnamese-ocr](https://github.com/bmd1905/vietnamese-ocr) và
     [deepdoc_vietocr](https://github.com/hoaivannguyen/deepdoc_vietocr), chạy bằng ONNX Runtime (không cần PyTorch/GPU).

### Kết quả thử nghiệm (tỉ lệ từ đúng)

| Trang thử | PaddleOCR thuần | PaddleOCR + VietOCR | Tesseract | **OCR Việt (tự chọn)** |
|---|---|---|---|---|
| Hợp đồng tiếng Anh scan thật | 15% | 87% | 97% | **97%** |
| Hợp đồng tiếng Anh (giả lập scan, 3 trang) | 27–43% | 89–92% | 94–96% | **94–96%** |
| Tiếng Việt, scan rõ (2 font) | 6–10% | 99–100% | 98–100% | **99–100%** |
| Tiếng Việt, scan rất xấu ~120 DPI | 2–4% | 83–89% | 80–81% | **83–87%** |

Giới hạn đã biết: trang mục lục có dòng chấm dày và chữ đậm đôi khi đọc sai; số La Mã (ii, iii) có thể bị đọc thành 1, 11;
chữ ký/con dấu bị bỏ qua; bảng biểu được giữ theo dòng chữ, không dựng lại thành bảng.

## Cấu trúc mã nguồn

```
backend/ocrviet/     Python: pipeline OCR, server FastAPI (127.0.0.1), CLI
  tesseract_engine.py   Tesseract + dọn mục lục / chữ ký
  vietocr_engine.py     PaddleOCR det (RapidOCR ONNX) + VietOCR ONNX
  models/               VietOCR vgg_seq2seq xuất sang ONNX (batch động)
frontend/            React + Vite (giao diện)
electron/            Ứng dụng desktop, đóng gói NSIS
.github/workflows/   GitHub Actions build file cài Windows + test thử OCR
```

Chạy thử khi phát triển:
```bash
pip install -e backend && (cd frontend && npm i && npm run build)
ocrviet serve          # mở http://127.0.0.1:8765
```

## Bản quyền

Mã nguồn: Apache-2.0. Thành phần dùng lại: [Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache-2.0),
[PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) PP-OCRv4 qua [RapidOCR](https://github.com/RapidAI/RapidOCR) (Apache-2.0),
[VietOCR](https://github.com/pbcquoc/vietocr) và trọng số `vgg_seq2seq` (Apache-2.0).
