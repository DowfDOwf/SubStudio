# Hướng dẫn đưa Extension lên Chrome Web Store

## 1. File cần upload
- Upload trực tiếp file **`SubStudio-Extension-CWS.zip`** (tạo tự động từ GitHub Actions hoặc nén toàn bộ nội dung bên trong thư mục `extension/`).

## 2. Thông tin niêm yết (copy-paste)
- **Name:** `SubStudio — Bilingual SRT & AI Subtitles`
- **Short description:** `Hiển thị phụ đề song ngữ (Trung–Việt/đa ngôn ngữ) trên YouTube và video HTML5 bằng file .SRT, tự dịch CC hoặc app SubStudio.`
- **Category:** `Productivity` (hoặc `Accessibility`)
- **Language:** `Vietnamese` (có thể thêm bản dịch English sau)
- **Privacy Policy URL:** Dẫn link raw tới file `PRIVACY.md` trên GitHub repo public của bạn.

## 3. Giải thích quyền (Permission Justifications — dùng khi gửi duyệt)
- **`storage`**: Lưu tùy chỉnh hiển thị của người dùng (cỡ chữ, độ mờ nền, vị trí, ngôn ngữ đích) trên thiết bị.
- **`activeTab`**: Đọc URL tab video hiện tại khi người dùng chủ động bấm nút tạo phụ đề.
- **`host_permissions` (`<all_urls>`, `translate.googleapis.com`, `127.0.0.1:8765`)**: Hiển thị lớp phụ đề overlay trên trình phát video HTML5, gọi dịch thuật trực tiếp và kết nối tới ứng dụng desktop SubStudio chạy nội bộ trên máy người dùng.

## 4. Lưu ý chi phí & duyệt
- Phí đăng ký tài khoản **Chrome Web Store Developer**: **\$5 một lần duy nhất**.
- Nên chụp sẵn 2–3 ảnh màn hình `1280x800` minh họa popup và phụ đề song ngữ hiển thị trên video.
