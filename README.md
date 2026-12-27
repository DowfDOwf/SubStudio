# SubStudio (v1.1.0)

Ứng dụng Desktop Windows tạo phụ đề AI song ngữ & **Hán–Pinyin–Việt** kết hợp **Chrome Extension (Manifest V3)** — chạy cục bộ, bảo mật, tối ưu cho người học tiếng Trung.

## Điểm mới ở v1.1.0
- **Giao diện hiện đại (CustomTkinter)**: nền tối `#0f1117`, điểm nhấn vàng `#facc15`, thanh menu trái chia 3 mục rõ ràng (**Tạo phụ đề**, **Lịch sử & Cache**, **Cài đặt**).
- **Hỗ trợ phụ đề 3 dòng Hán–Pinyin–Việt**: tùy chọn thêm Pinyin tự động bằng `pypinyin`.
- **Sửa lỗi thiếu `silero_vad_v6.onnx`**: bổ sung `--collect-data faster_whisper --collect-data ctranslate2 --collect-all customtkinter` khi đóng gói và cơ chế tự fallback (`vad_filter=False`) khi chạy.
- **Tự khởi động cùng Windows**: mặc định bật tùy chọn chạy ngầm `--minimized` trong bộ cài `SubStudio-Setup-1.1.0.exe`.

## Tính năng chính
- **`app/` — Ứng dụng Desktop Windows (`SubStudio.exe`)**:
  - Tự động tải audio bằng `yt-dlp` và nhận diện giọng nói bằng `faster-whisper` (tự phát hiện GPU CUDA / CPU).
  - Lưu cache, cấu hình và log an toàn tại **`%LOCALAPPDATA%\SubStudio\`** (`srt_cache`, `tmp_audio`, `logs/substudio.log`, `config.json`).
  - **System Tray**: bấm `X` thu nhỏ xuống khay hệ thống Windows (mở lại, giải phóng RAM, dọn cache, thoát hẳn).
  - **Single-Instance Lock**: tránh mở trùng cửa sổ gây xung đột cổng `127.0.0.1:8765`.
  - **Auto-Unload RAM**: tự động giải phóng model Whisper khỏi bộ nhớ sau 10 phút không dùng.
  - **`installer.iss`**: Script Inno Setup đóng gói thành **`SubStudio-Setup-1.1.0.exe`** (Start Menu, Desktop shortcut, tự khởi động cùng Windows, Uninstall chuẩn).
- **`extension/` — Chrome Extension (Manifest V3)**:
  - Kết nối tự động với app cục bộ tại `http://127.0.0.1:8765` (tương thích mọi ID từ Chrome Web Store).
  - Đầy đủ icon `16/32/48/128px`, sẵn sàng tải lên Chrome Web Store.
- **`.github/workflows/release.yml` — Build & Release tự động**:
  - Tự động đóng gói **`SubStudio-Setup-1.1.0.exe`** và **`SubStudio-Extension-CWS.zip`** và đăng lên **GitHub Releases** mỗi khi đẩy tag `v*`.
- **`PRIVACY.md` & `CHROME_WEB_STORE.md`**: tài liệu chính sách quyền riêng tư và hướng dẫn xuất bản Chrome Web Store.

## Cách tải & cài đặt (cho người dùng)
1. Vào mục **Releases** ở bên phải trang GitHub này.
2. Tải **`SubStudio-Setup-1.1.0.exe`** và cài đặt như phần mềm Windows thông thường.
3. Cài đặt **Chrome Extension** (`SubStudio-Extension-CWS.zip` hoặc từ Chrome Web Store) để hiển thị phụ đề trực tiếp trên trình duyệt.

## Cách build & phát hành bản mới (cho nhà phát triển)
1. Commit và đẩy code lên nhánh `main`.
2. Tạo tag phiên bản mới và đẩy lên GitHub để kích hoạt build tự động:
   ```cmd
   git tag v1.1.0
   git push origin v1.1.0
   ```
3. Sau khi workflow hoàn tất, GitHub sẽ tự xuất bản 2 file trong mục **Releases**:
   - **`SubStudio-Setup-1.1.0.exe`** → chia sẻ cho người dùng Windows.
   - **`SubStudio-Extension-CWS.zip`** → upload lên Chrome Web Store Developer Dashboard.
