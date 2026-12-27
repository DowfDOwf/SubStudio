# Privacy Policy — SubStudio

*Last updated: 2026-12-27*

SubStudio ("the Extension" and "the Desktop Companion App") is built with a **local-first** privacy model.

## What Data We Collect
**We do not collect, store, sell, or share any personal data.**
- There is no user account, no analytics, no advertising SDK, and no remote tracking server operated by SubStudio.

## How Features Handle Data
1. **Local `.SRT` Subtitles:** Processed 100% locally inside your browser. Files never leave your computer.
2. **User Preferences:** Display settings (font size, opacity, position, language choice, offset) are stored locally in `chrome.storage.local` (Extension) and `%LOCALAPPDATA%\SubStudio\config.json` (Windows App).
3. **Optional Live Translation:** When you enable **Auto CC (YT)** or translation in **SubStudio**, only the subtitle text strings to be translated are sent directly from your device to Google Translate (`translate.googleapis.com`).
4. **Localhost Bridge (`127.0.0.1:8765`):** When you click **Tạo SRT & Tự nạp**, the Extension sends the current video URL strictly to your own locally running SubStudio Desktop App on `127.0.0.1:8765` (never leaving your machine).

## Contact
If you have questions about this privacy policy, open an issue in the public GitHub repository.
