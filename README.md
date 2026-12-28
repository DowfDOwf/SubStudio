# SubStudio (v1.3.1)

Ứng dụng Desktop Windows tạo phụ đề AI **Hán–Pinyin–Việt** kết hợp **Chrome Extension luyện nghe & Shadowing (Manifest V3)** — chạy cục bộ hoặc qua **Gemini AI Auto**, tối ưu riêng cho người Việt học tiếng Trung.

## Tổng hợp toàn bộ tính năng (v1.3.1)

### Ứng dụng Desktop Windows (`app/`)
- **Giao diện hiện đại (CustomTkinter)**: nền tối `#0f1117`, điểm nhấn vàng `#facc15`, 3 mục rõ ràng (**Tạo phụ đề**, **Lịch sử & Cache**, **Cài đặt**).
- **Gemini AI Auto (BYOK)**: dán API Key miễn phí từ Google AI Studio trong *Cài đặt* → gửi thẳng link YouTube sang Gemini để tạo `.srt` nhanh, **không cần `yt-dlp`**; tự dự phòng về **Faster-Whisper offline** khi không có key hoặc gặp lỗi.
- **Faster-Whisper Offline + CUDA/CPU tự động**: hỗ trợ `tiny / base / small / medium`, tự phát hiện GPU NVIDIA (`float16`) hoặc CPU (`int8`), tự giải phóng RAM sau 10 phút nghỉ.
- **Vá lỗi ổn định**:
  - Khắc phục lỗi thiếu `silero_vad_v6.onnx` (`--collect-data faster_whisper --collect-data ctranslate2 --collect-all customtkinter` + fallback `vad_filter=False`).
  - Xoay vòng 5 chế độ `player_client` của `yt-dlp` (`mặc định` → `android` → `ios` → `default` → `tv + mweb`) kèm hỗ trợ `cookies.txt` tùy chọn trong `%LOCALAPPDATA%\SubStudio\`.
- **Chuẩn app Windows**: System Tray (`X` thu xuống khay hệ thống), Single-Instance Lock cổng `127.0.0.1:8765`, bộ cài Inno Setup **`SubStudio-Setup-1.3.1.exe`**.

### Chrome Extension (`extension/` — Manifest V3)
- **Phụ đề 3 dòng chuẩn Hán – Pinyin – Việt**: tự phân tách màu **chữ Hán (trắng)**, **Pinyin (xanh nhạt)**, **tiếng Việt (vàng)**; chuyển nhanh 4 chế độ (`Hán–Pinyin–Việt` / `Song ngữ` / `Chỉ bản dịch` / `Chỉ chữ gốc`).
- **Auto CC tốc độ cao**: đua song song 2 endpoint Google (`gtx` + `dict-chrome-ex`, timeout 2 giây, dự phòng `MyMemory`), debounce `25ms`, chuẩn hóa cache cục bộ và **cố định dòng dịch màu vàng đúng cỡ chữ** (không còn nhận nhầm tiếng Việt thành Pinyin).
- **Phím tắt Shadowing & Auto-Pause**: `A` (câu trước), `S` (lặp câu hiện tại), `D` (câu sau), `P` (bật/tắt Pinyin), `H` (ẩn/hiện phụ đề) + tự dừng cuối mỗi câu.
- **Sổ tay Từ vựng & Xuất CSV (Anki)**: rê chuột lên phụ đề để bấm **↺ Lặp / Copy / ★ Lưu**, lưu cục bộ trong tab **Từ vựng** và xuất **CSV (UTF-8 BOM)**.
- **Đồng bộ giao diện Dark-Gold** với app Desktop.

## Cách tải & cài đặt (cho người dùng)
1. Vào mục **Releases** bên phải trang GitHub này.
2. Tải **`SubStudio-Setup-1.3.1.exe`** và cài như phần mềm Windows bình thường.
3. Tải **`SubStudio-Extension-CWS.zip`**, giải nén rồi nạp *Load unpacked* trong `chrome://extensions` (hoặc cài từ Chrome Web Store khi đã xuất bản).

## Phát hành bản mới (cho nhà phát triển)
```powershell
git add .
git commit -m "Release SubStudio v1.3.1 (All-in-One)"
git push origin main
git tag v1.3.1
git push origin v1.3.1
```

## Lưu ý bản quyền & đóng góp
SubStudio là công cụ mã nguồn mở miễn phí phục vụ học tập; người dùng tự chịu trách nhiệm với nội dung/link video mình xử lý.
