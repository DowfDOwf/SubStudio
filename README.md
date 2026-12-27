# SubStudio — Public Release Kit (v1.0.0)

Trọn bộ phát hành public gồm **bộ cài đặt Windows chuyên nghiệp (`SubStudio-Setup.exe`)** và **Chrome Extension chuẩn Chrome Web Store**.

## Cấu trúc dự án
- `app/` — Ứng dụng Desktop chạy như app Windows bình thường:
  - Icon riêng (`assets/icon.ico`, `assets/icon.png`).
  - Lưu cache/config/log an toàn trong **`%LOCALAPPDATA%\SubStudio\`** (không lỗi quyền ghi khi cài vào `Program Files`).
  - **System Tray**: bấm `X` tự thu nhỏ xuống khay hệ thống góc phải Windows, chuột phải có menu *Mở / Giải phóng RAM / Dọn Cache / Thoát hẳn*.
  - **Single-Instance Lock**: tránh mở trùng 2 cửa sổ gây xung đột cổng `8765`.
  - **Auto-Unload RAM**: tự động giải phóng model Whisper sau 10 phút không dùng.
  - **`installer.iss`**: Script **Inno Setup** đóng gói thành **`SubStudio-Setup-1.0.0.exe`** (có Start Menu, Desktop shortcut, tùy chọn tự chạy cùng Windows và Uninstall chuẩn).
- `extension/` — Tiện ích Chrome Manifest V3 có đầy đủ icon `16/32/48/128px`, tương thích Chrome Web Store.
- `.github/workflows/release.yml` — Tự động build cả **`SubStudio-Setup-1.0.0.exe`** và **`SubStudio-Extension-CWS.zip`** rồi phát hành lên **GitHub Releases** mỗi khi bạn đẩy tag `v*` (ví dụ `git tag v1.0.0 && git push --tags`).
- `PRIVACY.md` & `CHROME_WEB_STORE.md` — Tài liệu bắt buộc và hướng dẫn duyệt nhanh trên Chrome Web Store.

## Cách phát hành public (không cần cài Python trên máy)
1. Tạo repository public trên GitHub và đẩy toàn bộ thư mục này lên (giữ nguyên thư mục `.github/`).
2. Chạy lệnh tạo tag (hoặc bấm **Run workflow** trong tab Actions):
   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```
3. GitHub tự build và xuất 2 file trong mục **Releases**:
   - **`SubStudio-Setup-1.0.0.exe`** → chia sẻ cho người dùng tải về cài như app Windows bình thường.
   - **`SubStudio-Extension-CWS.zip`** → upload lên Chrome Web Store Developer Dashboard.
