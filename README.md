# SubStudio (Desktop v1.4.6 · Extension v1.4.3)

Công cụ mã nguồn mở miễn phí hỗ trợ **người Việt học tiếng Trung qua video**, gồm ứng dụng Desktop Windows tạo phụ đề AI **Hán – Pinyin – Việt** và **Chrome Extension luyện nghe & Shadowing (Manifest V3)**.

## Tính năng chính

### Ứng dụng Desktop Windows (`app/` — v1.4.6)
- **Giao diện Dark-Gold hiện đại (CustomTkinter)**: nền tối `#0f1117`, điểm nhấn vàng `#facc15`, 3 mục rõ ràng (**Tạo phụ đề**, **Lịch sử & Cache**, **Cài đặt**).
- **Gemini AI Auto (BYOK)**:
  - Nhập API Key miễn phí từ [Google AI Studio](https://aistudio.google.com/apikey) trong **Cài đặt** để gửi thẳng link YouTube công khai sang Gemini tạo `.srt` nhanh mà **không cần `yt-dlp`**.
  - Mặc định **`gemini-3.5-flash-lite`**, tự chuyển dự phòng qua các model khác (`gemini-3.1-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`) khi gặp lỗi `404`, `429`, `500`, `503` hoặc timeout (giới hạn chờ 420 giây).
  - **Tự thêm Pinyin cục bộ bằng `pypinyin`** để giảm ~35% token đầu ra và tăng tốc xử lý.
  - **Khóa chặt tiếng Việt**: sử dụng `systemInstruction` kèm cơ chế tự kiểm tra và **tự dịch lại từ dòng tiếng Trung sang tiếng Việt** nếu Gemini trả nhầm tiếng Anh (hay gặp trên video có sẵn CC tiếng Anh).
  - **Bóc tách SRT linh hoạt**: tự xử lý code fence markdown, chuẩn hóa timestamp (`MM:SS`, `HH:MM:SS`, `->`/`-` → `HH:MM:SS,mmm --> HH:MM:SS,mmm`), tự đánh lại số thứ tự `1..N`, cảnh báo nếu video dài bị lặp/nhảy lùi mốc thời gian và in preview phản hồi gốc nếu lỗi định dạng.
- **Faster-Whisper Offline + Tự động CUDA/CPU**:
  - Hỗ trợ model `tiny / base / small / medium`.
  - Tự kiểm tra `cublas64_12.dll` trên Windows để chọn GPU NVIDIA (`float16`) hoặc CPU (`int8`), tự fallback về CPU nếu CUDA lỗi, tự giải phóng RAM sau 10 phút không dùng.
  - Xoay vòng 5 chế độ `player_client` của `yt-dlp` và hỗ trợ `cookies.txt` tùy chọn trong `%LOCALAPPDATA%\SubStudio\`.
- **Chuẩn phần mềm Windows**: thu gọn xuống System Tray, khóa đơn tiến trình (cổng `http://127.0.0.1:8765`), bộ cài Inno Setup **`SubStudio-Setup-1.4.6.exe`** với icon chuẩn cho Desktop, Start Menu, Taskbar và Installed Apps.

### Chrome Extension (`extension/` — Manifest V3 · v1.4.3)
- **Phụ đề 3 dòng chuẩn Hán – Pinyin – Việt**: tự tách màu **chữ Hán (trắng)**, **Pinyin (xanh nhạt)**, **tiếng Việt (vàng)**; hỗ trợ 4 chế độ hiển thị (`Hán–Pinyin–Việt` / `Song ngữ` / `Chỉ bản dịch` / `Chỉ chữ gốc`).
- **Universal
