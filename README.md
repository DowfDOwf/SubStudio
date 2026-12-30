# SubStudio (v1.6.4)

Ứng dụng Desktop Windows tạo phụ đề AI **Hán–Pinyin–Việt** kết hợp **Chrome Extension luyện nghe, Shadowing & Hardsub OCR (Manifest V3)** — chạy cục bộ hoặc qua **Gemini AI Auto**, tối ưu riêng cho người Việt học tiếng Trung.

## Tính năng nổi bật (v1.6.4)

### Ứng dụng Desktop Windows (`app/`)
- **Giao diện Dark-Gold hiện đại (CustomTkinter)**: nền tối `#0f1117`, điểm nhấn vàng `#facc15`, 3 mục rõ ràng (**Tạo phụ đề**, **Lịch sử & Cache**, **Cài đặt**), hỗ trợ System Tray & icon Desktop/Taskbar chuẩn (PyInstaller 6+).
- **Gemini AI Auto (BYOK)**: dán API Key miễn phí từ Google AI Studio trong *Cài đặt* → gửi thẳng link YouTube sang Gemini để tạo `.srt`, **không cần `yt-dlp`**:
  - **Tự động chia đoạn 10 phút (`videoMetadata`)** cho video dài > 12 phút kèm khử trùng mối nối và đánh số lại `1..N`.
  - **Tự động bù đoạn thiếu (gap-fill retry)** tối đa 2 lần nếu Gemini dừng sớm > 90 giây trước mốc cuối mỗi đoạn (v1.6.1).
  - **Ép xuất tiếng Việt chuẩn** (`systemInstruction` + tự kiểm tra và dịch lại nếu model trả tiếng Anh).
  - Tự chuyển model dự phòng (`gemini-3.5-flash-lite` → `3.1-flash-lite` → `3.6-flash` → `3.8-flash`) khi gặp lỗi quá tải.
- **Faster-Whisper Offline + CUDA/CPU tự động**: hỗ trợ `tiny / base / small / medium`, tự phát hiện GPU NVIDIA (`float16`) hoặc CPU (`int8`), tự giải phóng RAM sau 10 phút nghỉ.
- **Hardsub OCR siêu tốc & nhẹ máy (v1.5.5 → v1.6.4)**:
  - **Windows OCR (`winocr`) mặc định**: chạy **offline 100%** trên gói ngôn ngữ Windows (`~15–38ms`, CPU thấp) qua luồng `asyncio` thường trực và cache `OcrEngine`.
  - **Dự phòng thông minh**: tự lùi về **RapidOCR** (chế độ nhẹ CPU 1 lượt) hoặc dùng **Gemini Vision** (`~0%` CPU).
  - **Hiển thị 2 pha (`POST /ocr` + `POST /translate`)**: trả chữ Hán + Pinyin ngay lập tức, sau đó điền bản dịch tiếng Việt ngầm mà không chặn luồng quét.
  - **Tối ưu tốc độ dịch online**: đua song song 3 endpoint qua 2 host độc lập (`clients5.google.com` + `translate.googleapis.com` `gtx`/`dict-chrome-ex`), ép `sl=zh-CN`, HTTP Keep-Alive, **bỏ retry tuần tự gây spike `3s`**.
  - **Lọc sạch nhiễu phụ đề song ngữ & rác ngắn**: tự tách bỏ tiếng Anh gãy khi có chữ Hán và loại bỏ mảnh rác `< 2` chữ Hán (kiểu `19 』`).
  - **Cache dịch bền vững ra ổ cứng (`%LOCALAPPDATA%\SubStudio\tr_cache.json`)**: lưu tối đa **15.000 câu**, mở lại app hoặc tua lại cảnh cũ trả nghĩa trong `< 2ms`.
- **Chuẩn app Windows**: Single-Instance Lock cổng `127.0.0.1:8765`, bộ cài Inno Setup **`SubStudio-Setup-1.6.4.exe`**, fallback `yt-dlp` 5 chế độ `player_client` khi cần tải audio.

### Chrome Extension (`extension/` — Manifest V3)
- **Phụ đề 3 dòng chuẩn Hán – Pinyin – Việt**: phân màu rõ ràng **chữ Hán (trắng)**, **Pinyin (xanh nhạt)**, **tiếng Việt (vàng)**; đổi nhanh chế độ hiển thị.
- **1-Click Hardsub OCR cho video có phụ đề cứng**:
  - **Cắt trực tiếp từ thẻ `<video>` (~1ms)** bằng một canvas dùng lại duy nhất (tự lùi về `captureVisibleTab` nếu web chặn CORS).
  - **Adaptive polling `100ms / 200ms`**: quét `100ms` khi chữ đang đổi, tự giãn `200ms` khi khung hình đứng yên > 1 giây để nhẹ CPU nền.
  - **Kéo/chỉnh khung quét theo từng trang web**, lưu tự động.
  - **Chế độ theo yêu cầu (`Chỉ dịch khi bấm Q`)**: ~0% CPU nền, chỉ đọc & dịch câu hiện tại khi nhấn **`Q`**.
- **Auto CC đa nền tảng**: tự nhận diện phụ đề mềm, dịch nhanh song song & ẩn CC gốc của YouTube để tránh đè chữ.
- **Phím tắt Shadowing & Auto-Pause**: `A` (câu trước), `S` (lặp câu), `D` (câu sau), `P` (bật/tắt Pinyin), `H` (ẩn/hiện phụ đề), `Q` (dịch nhanh OCR 1 câu).
- **Sổ tay Từ vựng & Xuất CSV (Anki)**: rê chuột lên phụ đề để **↺ Lặp / Copy / ★ Lưu** và xuất file **CSV (UTF-8 BOM)**.

## Local Bridge API (`http://127.0.0.1:8765`)
| Endpoint | Mô tả |
| --- | --- |
| `GET /health` | Trạng thái app, phiên bản, `winocr_ready`, `rapidocr_ready`, `gemini_ready` |
| `POST /ocr` | Đọc OCR khung hình (hỗ trợ `ocr_only: true` cho hiển thị 2 pha) |
| `POST /translate` | Dịch nhanh câu đã OCR + lưu cache bền vững |
| `POST /generate` | Tạo phụ đề `.srt` từ link video (Gemini AI Auto / Whisper) |
| `GET /status/<job_id>` | Theo dõi tiến độ tác vụ tạo phụ đề |
| `POST /unload` | Giải phóng model khỏi RAM/VRAM |
| `POST /clear-cache` | Dọn cache `.srt` & file âm thanh tạm |

## Cách tải & cài đặt (cho người dùng)
1. Vào mục **Releases** bên phải trang GitHub này.
2. Tải **`SubStudio-Setup-1.6.4.exe`** và cài như phần mềm Windows bình thường *(nếu đang chạy bản cũ, thoát hẳn ở khay hệ thống trước khi cài đè)*.
3. Tải **`SubStudio-Extension-CWS.zip`**, giải nén rồi vào `chrome://extensions` → bật **Developer mode** → **Load unpacked** → chọn đúng **thư mục con `extension`** (chứa `manifest.json`).
4. *(Tùy chọn cho Windows OCR tốc độ cao)*: Windows 10 (1809+) / 11 → *Settings → Time & language → Language & region* → cài **`Chinese (Simplified, China)`** kèm tùy chọn **Optical character recognition**.

## Phát hành bản mới (cho nhà phát triển)
```powershell
git pull --rebase origin main
git add .
git commit -m "v1.6.4: 2-phase instant OCR+Pinyin display, drop 3s retry, strict junk filter, disk cache, adaptive polling, updated README"
git push origin main
git tag v1.6.4
git push origin v1.6.4
```

## Lưu ý bản quyền & đóng góp
SubStudio là công cụ mã nguồn mở miễn phí phục vụ học tập; người dùng tự chịu trách nhiệm với nội dung/link video và API key cá nhân mình sử dụng.
