# SubStudio (v1.2.0)

Ứng dụng Desktop Windows tạo phụ đề AI **Hán–Pinyin–Việt** kết hợp **Chrome Extension luyện nghe & Shadowing (Manifest V3)** — chạy cục bộ, **0 đồng phí server**, tối ưu riêng cho người Việt học tiếng Trung.

## Điểm mới ở v1.2.0 (Tối ưu cạnh tranh)
- **Phụ đề 3 dòng chuẩn Hán – Pinyin – Việt**: Extension tự nhận diện dòng Pinyin (xanh nhạt), chữ Hán (trắng), tiếng Việt (vàng), cho phép chuyển nhanh 4 chế độ (`Hán–Pinyin–Việt` / `Song ngữ` / `Chỉ bản dịch` / `Chỉ chữ gốc`).
- **Bộ phím tắt Shadowing**: `A` (câu trước), `S` (lặp câu hiện tại), `D` (câu sau), `P` (bật/tắt Pinyin), `H` (ẩn/hiện phụ đề) kèm chế độ **Auto-Pause** tự dừng cuối mỗi câu.
- **Sổ tay từ vựng & Xuất Anki (CSV)**: rê chuột lên phụ đề để bấm **★ Lưu / Copy / ↺ Lặp**, lưu cục bộ trong tab **Từ vựng** và xuất file **CSV (UTF-8 BOM)** nhập thẳng vào Anki hoặc Excel.
- **Giao diện đồng bộ Dark-Gold** giữa Desktop App (`CustomTkinter`) và Chrome Extension (`v1.2`).
- **Sửa lỗi YouTube HTTP 403 & ONNX VAD**: tự động xoay vòng 5 chế độ `player_client` của `yt-dlp`, hỗ trợ `cookies.txt` tùy chọn trong `%LOCALAPPDATA%\SubStudio\`, và fallback `vad_filter=False` nếu thiếu file VAD.

## So sánh nhanh với các công cụ phổ biến
- **So với Language Reactor / Trancy**: AI tạo phụ đề video không có CC **miễn phí không giới hạn** (chạy bằng GPU/CPU máy người dùng), không khóa tính năng lưu từ/câu, tối ưu sẵn 3 dòng Hán–Pinyin–Việt.
- **So với pyVideoTrans**: gọn nhẹ, không rối thông số, phụ đề tự đè trực tiếp lên trình phát YouTube thay vì phải render xuất file video mới.

## Cách tải & cài đặt (cho người dùng)
1. Vào mục **Releases** ở bên phải trang GitHub này.
2. Tải **`SubStudio-Setup-1.2.0.exe`** và cài đặt như phần mềm Windows thông thường.
3. Cài **`SubStudio-Extension-CWS.zip`** (giải nén → *Load unpacked* trong `chrome://extensions`, hoặc cài từ Chrome Web Store khi đã xuất bản).

## Phát hành bản mới (cho nhà phát triển)
```cmd
git add .
git commit -m "Release SubStudio v1.2.0"
git push origin main
git tag v1.2.0
git push origin v1.2.0
```
