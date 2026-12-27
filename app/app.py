import gc
import hashlib
import json
import logging
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import pystray
    from PIL import Image
    HAS_TRAY = True
except Exception:
    HAS_TRAY = False

APP_NAME = "SubStudio"
APP_VERSION = "1.0.0"
HOST = "127.0.0.1"
PORT = 8765


def get_resource_path(rel_path):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


def get_app_data_dir():
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(root, APP_NAME)
    if sys.platform == "darwin":
        return os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")
    return os.path.expanduser(f"~/.local/share/{APP_NAME}")


DATA_DIR = get_app_data_dir()
CACHE_DIR = os.path.join(DATA_DIR, "srt_cache")
TMP_DIR = os.path.join(DATA_DIR, "tmp_audio")
LOG_DIR = os.path.join(DATA_DIR, "logs")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
for d in (DATA_DIR, CACHE_DIR, TMP_DIR, LOG_DIR):
    os.makedirs(d, exist_ok=True)

logging.basicConfig(
    filename=os.path.join(LOG_DIR, "substudio.log"),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    encoding="utf-8",
)

DEFAULT_CONFIG = {
    "model": "small",
    "source_lang": "auto",
    "target_lang": "vi",
    "bilingual": True,
    "auto_unload_minutes": 10,
    "minimize_to_tray": True,
}


def load_config():
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                data = json.load(f)
                return {**DEFAULT_CONFIG, **data}
        except Exception:
            pass
    return dict(DEFAULT_CONFIG)


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        logging.warning("Failed to save config: %s", exc)


CONFIG = load_config()
JOBS = {}
MODEL_CACHE = {}
MODEL_LOCK = threading.Lock()
LAST_AI_USED = 0.0
UI_QUEUE = queue.Queue()


def is_port_in_use(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def detect_device():
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


DEVICE, COMPUTE_TYPE = detect_device()


def log_ui(text):
    logging.info(text)
    UI_QUEUE.put(("log", text))


def progress_ui(pct, text):
    UI_QUEUE.put(("progress", (pct, text)))


def get_whisper_model(model_name):
    global LAST_AI_USED
    with MODEL_LOCK:
        LAST_AI_USED = time.time()
        if model_name not in MODEL_CACHE:
            from faster_whisper import WhisperModel
            log_ui(f"[AI] Đang nạp model '{model_name}' ({DEVICE}/{COMPUTE_TYPE})...")
            MODEL_CACHE[model_name] = WhisperModel(
                model_name, device=DEVICE, compute_type=COMPUTE_TYPE
            )
            log_ui(f"[AI] Model '{model_name}' sẵn sàng.")
        return MODEL_CACHE[model_name]


def unload_models():
    with MODEL_LOCK:
        count = len(MODEL_CACHE)
        MODEL_CACHE.clear()
    gc.collect()
    if count > 0:
        log_ui(f"[RAM] Đã giải phóng {count} model Whisper khỏi bộ nhớ.")
    return count


def get_dir_size_mb(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total / (1024 * 1024)


def clear_cache_and_tmp():
    freed = get_dir_size_mb(CACHE_DIR) + get_dir_size_mb(TMP_DIR)
    for folder in (CACHE_DIR, TMP_DIR):
        for entry in os.listdir(folder):
            p = os.path.join(folder, entry)
            try:
                if os.path.isfile(p) or os.path.islink(p):
                    os.remove(p)
                elif os.path.isdir(p):
                    shutil.rmtree(p)
            except OSError:
                pass
    log_ui(f"[Cache] Đã dọn sạch cache & file tạm (~{freed:.2f} MB).")
    return round(freed, 2)


def fmt_srt_time(seconds):
    ms = max(0, int(round(seconds * 1000)))
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def sanitize_filename(name):
    name = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return name[:80] if name else "video_subtitle"


def translate_single(text, target_lang="vi", source_lang="auto"):
    clean = (text or "").strip()
    if not clean:
        return ""
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": clean,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list) and data and isinstance(data[0], list):
        return "".join(item[0] for item in data[0] if item and item[0]).strip()
    return clean


def translate_batch(lines, target_lang="vi", source_lang="auto"):
    if not lines:
        return []
    sep = "\n|||SEP|||\n"
    results = []
    for i in range(0, len(lines), 20):
        chunk = lines[i:i + 20]
        try:
            block = translate_single(sep.join(chunk), target_lang, source_lang)
            parts = [p.strip() for p in block.split("|||SEP|||")]
            if len(parts) == len(chunk):
                results.extend(parts)
                continue
        except Exception:
            pass
        for line in chunk:
            try:
                results.append(translate_single(line, target_lang, source_lang))
            except Exception:
                results.append(line)
    return results


def split_long_segment(start, end, text, max_cjk=16, max_latin=48):
    text = text.strip()
    if not text:
        return []
    is_cjk = bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text))
    limit = max_cjk if is_cjk else max_latin
    if len(text) <= limit:
        return [(start, end, text)]
    if is_cjk:
        parts = [p.strip() for p in re.split(r"(?<=[？！。，、；：])", text) if p.strip()]
        if len(parts) == 1:
            n = max(2, round(len(text) / max_cjk))
            step = len(text) / n
            parts = [text[round(i * step):round((i + 1) * step)].strip() for i in range(n)]
    else:
        parts = [p.strip() for p in re.split(r"(?<=[.?!,;:])\s+", text) if p.strip()]
        if len(parts) == 1:
            words = text.split()
            n = max(2, round(len(text) / max_latin))
            size = max(1, round(len(words) / n))
            parts = [" ".join(words[i:i + size]) for i in range(0, len(words), size)]

    parts = [p for p in parts if p]
    total_len = sum(len(p) for p in parts)
    dur = end - start
    out = []
    cursor = start
    for idx, p in enumerate(parts):
        nxt = end if idx == len(parts) - 1 else cursor + dur * (len(p) / total_len)
        out.append((cursor, nxt, p))
        cursor = nxt
    return out


def download_audio(url, job_id):
    import yt_dlp
    out_tmpl = os.path.join(TMP_DIR, f"{job_id}.%(ext)s")
    ydl_opts = {
        "noplaylist": True,
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = sanitize_filename(info.get("title") or "video")
        filepath = ydl.prepare_filename(info)
    if not os.path.isfile(filepath):
        for f in os.listdir(TMP_DIR):
            if f.startswith(job_id):
                filepath = os.path.join(TMP_DIR, f)
                break
    if not os.path.isfile(filepath):
        raise RuntimeError("Không tìm thấy file audio sau khi tải.")
    return filepath, title


def run_job(job_id, source_input, model_name, source_lang, target_lang, bilingual, is_local_file=False):
    global LAST_AI_USED
    job = JOBS[job_id]
    cache_key = hashlib.md5(
        f"{source_input}|{model_name}|{source_lang}|{target_lang}|{bilingual}".encode("utf-8")
    ).hexdigest()
    cache_path = os.path.join(CACHE_DIR, f"{cache_key}.srt")
    meta_path = os.path.join(CACHE_DIR, f"{cache_key}.json")

    if not is_local_file and os.path.isfile(cache_path) and os.path.isfile(meta_path):
        with open(cache_path, encoding="utf-8") as f:
            srt_text = f.read()
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        msg = f"Đã nạp từ cache (0s): {meta.get('file_name', 'subtitle.srt')}"
        log_ui(f"[Cache] {msg}")
        progress_ui(100, msg)
        job.update({
            "state": "done",
            "progress": 100,
            "message": msg,
            "srt": srt_text,
            "file_name": meta.get("file_name", "subtitle.srt"),
            "cue_count": meta.get("cue_count", 0),
        })
        return

    audio_path = None
    cleanup_audio = False
    try:
        if is_local_file:
            audio_path = source_input
            title = sanitize_filename(os.path.splitext(os.path.basename(source_input))[0])
            log_ui(f"[File] Đang xử lý: {os.path.basename(source_input)}")
        else:
            msg = "Đang tải audio từ video..."
            job.update({"state": "downloading", "progress": 10, "message": msg})
            progress_ui(10, msg)
            log_ui(f"[Tải] {source_input}")
            audio_path, title = download_audio(source_input, job_id)
            cleanup_audio = True

        msg = f"Đang nạp model '{model_name}'..."
        job.update({"state": "transcribing", "progress": 25, "message": msg})
        progress_ui(25, msg)
        model = get_whisper_model(model_name)

        lang_arg = None if source_lang in ("auto", "", None) else source_lang
        segments, info = model.transcribe(
            audio_path,
            language=lang_arg,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            beam_size=5,
        )
        duration = max(1.0, float(info.duration or 1.0))

        raw_cues = []
        for seg in segments:
            LAST_AI_USED = time.time()
            raw_cues.extend(split_long_segment(seg.start, seg.end, seg.text))
            pct = 25 + min(50, int((seg.end / duration) * 50))
            msg = f"Đang nhận diện... {int((seg.end / duration) * 100)}% ({len(raw_cues)} câu)"
            job.update({"progress": pct, "message": msg})
            progress_ui(pct, msg)

        if not raw_cues:
            raise RuntimeError("Không nhận diện được lời thoại nào trong video.")

        orig_texts = [c[2] for c in raw_cues]
        detected_lang = info.language or source_lang or "auto"

        if target_lang and target_lang != detected_lang:
            msg = f"Đang dịch {len(orig_texts)} câu sang '{target_lang}'..."
            job.update({"state": "translating", "progress": 80, "message": msg})
            progress_ui(80, msg)
            log_ui(f"[Dịch] {detected_lang} → {target_lang} ({len(orig_texts)} câu)...")
            translated_texts = translate_batch(orig_texts, target_lang=target_lang, source_lang=detected_lang)
        else:
            translated_texts = orig_texts

        srt_blocks = []
        for idx, ((s, e, orig), tr) in enumerate(zip(raw_cues, translated_texts), start=1):
            if e <= s:
                e = s + 0.5
            body = f"{orig}\n{tr}" if (bilingual and tr and tr != orig) else tr
            srt_blocks.append(f"{idx}\n{fmt_srt_time(s)} --> {fmt_srt_time(e)}\n{body}")

        srt_text = "\n\n".join(srt_blocks) + "\n"
        file_name = f"{title}_{target_lang}.srt"

        with open(cache_path, "w", encoding="utf-8") as f:
            f.write(srt_text)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump({"file_name": file_name, "cue_count": len(srt_blocks), "source": source_input}, f, ensure_ascii=False)

        if is_local_file:
            sidecar = os.path.join(os.path.dirname(source_input), file_name)
            with open(sidecar, "w", encoding="utf-8") as f:
                f.write(srt_text)
            log_ui(f"[Lưu] Đã xuất file cạnh video: {sidecar}")

        done_msg = f"Hoàn tất! {file_name} ({len(srt_blocks)} câu)"
        log_ui(f"[OK] {done_msg}")
        progress_ui(100, done_msg)
        job.update({
            "state": "done",
            "progress": 100,
            "message": done_msg,
            "srt": srt_text,
            "file_name": file_name,
            "cue_count": len(srt_blocks),
        })
    except Exception as exc:
        err = str(exc)
        log_ui(f"[Lỗi] {err}")
        progress_ui(0, f"Lỗi: {err}")
        job.update({"state": "error", "progress": 0, "message": err})
    finally:
        if cleanup_audio and audio_path and os.path.isfile(audio_path):
            try:
                os.remove(audio_path)
            except OSError:
                pass


def is_allowed_origin(origin):
    if not origin:
        return True
    return (
        origin.startswith("chrome-extension://")
        or origin.startswith("http://127.0.0.1")
        or origin.startswith("http://localhost")
    )


class APIHandler(BaseHTTPRequestHandler):
    def _send_json(self, code, payload):
        origin = self.headers.get("Origin", "")
        allow_origin = origin if is_allowed_origin(origin) else "null"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", allow_origin or "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send_json(200, {"ok": True})

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {
                "ok": True,
                "app": APP_NAME,
                "version": APP_VERSION,
                "device": DEVICE,
                "compute_type": COMPUTE_TYPE,
                "models_loaded": list(MODEL_CACHE.keys()),
            })
            return
        if self.path.startswith("/status/"):
            job_id = self.path.split("/status/", 1)[1].strip()
            job = JOBS.get(job_id)
            if not job:
                self._send_json(404, {"ok": False, "error": "Không tìm thấy job"})
                return
            self._send_json(200, {"ok": True, **job})
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if origin and not is_allowed_origin(origin):
            self._send_json(403, {"ok": False, "error": "Origin not allowed"})
            return
        if self.path == "/unload":
            n = unload_models()
            self._send_json(200, {"ok": True, "unloaded": n})
            return
        if self.path == "/clear-cache":
            freed = clear_cache_and_tmp()
            self._send_json(200, {"ok": True, "freed_mb": freed})
            return
        if self.path == "/generate":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            data = json.loads(raw)
            url = (data.get("url") or "").strip()
            if not url.startswith("http"):
                self._send_json(400, {"ok": False, "error": "URL video không hợp lệ"})
                return
            job_id = uuid.uuid4().hex[:10]
            JOBS[job_id] = {
                "job_id": job_id,
                "state": "queued",
                "progress": 5,
                "message": "Đã nhận yêu cầu từ Extension...",
            }
            log_ui(f"[Extension] Nhận link: {url}")
            threading.Thread(
                target=run_job,
                args=(
                    job_id,
                    url,
                    data.get("model", CONFIG["model"]),
                    data.get("source_lang", CONFIG["source_lang"]),
                    data.get("target_lang", CONFIG["target_lang"]),
                    bool(data.get("bilingual", CONFIG["bilingual"])),
                    False,
                ),
                daemon=True,
            ).start()
            self._send_json(200, {"ok": True, "job_id": job_id})
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def log_message(self, format, *args):
        pass


class SubStudioApp:
    def __init__(self, root, start_minimized=False):
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("640x520")
        self.root.configure(bg="#18181b")
        self.root.minsize(580, 460)
        self.tray_icon = None
        self._exiting = False

        ico = get_resource_path(os.path.join("assets", "icon.ico"))
        if sys.platform == "win32" and os.path.isfile(ico):
            try:
                self.root.iconbitmap(ico)
            except Exception:
                pass

        self.server = ThreadingHTTPServer((HOST, PORT), APIHandler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

        self._build_ui()
        log_ui(f"[Server] {APP_NAME} v{APP_VERSION} chạy tại http://{HOST}:{PORT}")
        log_ui(f"[Dữ liệu] {DATA_DIR}")
        log_ui(f"[Thiết bị] {DEVICE.upper()} ({COMPUTE_TYPE})")

        self.root.protocol("WM_DELETE_WINDOW", self.on_window_close)
        self.root.after(150, self._poll_ui_queue)
        self.root.after(30000, self._auto_unload_check)

        if HAS_TRAY:
            self._start_tray()
        if start_minimized and HAS_TRAY:
            self.root.withdraw()

    def _build_ui(self):
        bg, card, fg, accent = "#18181b", "#27272a", "#f4f4f5", "#ffe066"

        header = tk.Frame(self.root, bg=bg)
        header.pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(header, text=f"{APP_NAME}  v{APP_VERSION}", font=("Segoe UI", 16, "bold"), bg=bg, fg=accent).pack(side="left")
        tk.Label(
            header,
            text=f"● Online  {HOST}:{PORT}  ({DEVICE.upper()})",
            font=("Segoe UI", 9, "bold"),
            bg=bg,
            fg="#22c55e",
        ).pack(side="right", pady=6)

        inp = tk.Frame(self.root, bg=card, padx=12, pady=12)
        inp.pack(fill="x", padx=16, pady=6)
        tk.Label(inp, text="Dán link video (YouTube / Bilibili / web không DRM):", bg=card, fg=fg, font=("Segoe UI", 9)).pack(anchor="w")

        url_row = tk.Frame(inp, bg=card)
        url_row.pack(fill="x", pady=(4, 8))
        self.url_var = tk.StringVar()
        tk.Entry(url_row, textvariable=self.url_var, bg="#3f3f46", fg=fg, insertbackground=fg, relief="flat", font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 6))
        tk.Button(url_row, text="Chọn file .mp4", bg="#3f3f46", fg=fg, relief="flat", padx=10, pady=4, command=self.pick_local_file).pack(side="right")

        opt_row = tk.Frame(inp, bg=card)
        opt_row.pack(fill="x", pady=(0, 8))
        tk.Label(opt_row, text="Model:", bg=card, fg="#d4d4d8", font=("Segoe UI", 9)).pack(side="left")
        self.model_var = tk.StringVar(value=CONFIG["model"])
        cb_m = ttk.Combobox(opt_row, textvariable=self.model_var, values=["tiny", "base", "small", "medium"], width=8, state="readonly")
        cb_m.pack(side="left", padx=(4, 12))
        cb_m.bind("<<ComboboxSelected>>", lambda _e: self._save_ui_prefs())

        tk.Label(opt_row, text="Gốc:", bg=card, fg="#d4d4d8", font=("Segoe UI", 9)).pack(side="left")
        self.src_lang_var = tk.StringVar(value=CONFIG["source_lang"])
        cb_s = ttk.Combobox(opt_row, textvariable=self.src_lang_var, values=["auto", "zh", "en", "ja", "ko"], width=6, state="readonly")
        cb_s.pack(side="left", padx=(4, 12))
        cb_s.bind("<<ComboboxSelected>>", lambda _e: self._save_ui_prefs())

        tk.Label(opt_row, text="Dịch:", bg=card, fg="#d4d4d8", font=("Segoe UI", 9)).pack(side="left")
        self.dst_lang_var = tk.StringVar(value=CONFIG["target_lang"])
        cb_d = ttk.Combobox(opt_row, textvariable=self.dst_lang_var, values=["vi", "en", "zh-CN"], width=6, state="readonly")
        cb_d.pack(side="left", padx=(4, 12))
        cb_d.bind("<<ComboboxSelected>>", lambda _e: self._save_ui_prefs())

        self.bilingual_var = tk.BooleanVar(value=CONFIG["bilingual"])
        tk.Checkbutton(opt_row, text="Song ngữ", variable=self.bilingual_var, command=self._save_ui_prefs, bg=card, fg=fg, selectcolor="#3f3f46", activebackground=card, activeforeground=fg).pack(side="left")

        tk.Button(inp, text="Bắt đầu tạo SRT song ngữ", bg=accent, fg="#18181b", font=("Segoe UI", 10, "bold"), relief="flat", pady=6, command=self.start_from_url).pack(fill="x")

        # Tray & auto-unload prefs
        pref_row = tk.Frame(self.root, bg=bg)
        pref_row.pack(fill="x", padx=16, pady=(2, 2))
        self.tray_pref_var = tk.BooleanVar(value=CONFIG["minimize_to_tray"])
        tk.Checkbutton(
            pref_row,
            text="Thu xuống khay hệ thống khi bấm X (chạy ngầm cùng Chrome)",
            variable=self.tray_pref_var,
            command=self._save_ui_prefs,
            bg=bg,
            fg="#a1a1aa",
            selectcolor=card,
            activebackground=bg,
            activeforeground=fg,
            font=("Segoe UI", 8),
        ).pack(side="left")

        prog_frame = tk.Frame(self.root, bg=bg)
        prog_frame.pack(fill="x", padx=16, pady=(6, 4))
        self.prog_label = tk.Label(prog_frame, text="Sẵn sàng nhận yêu cầu từ App hoặc Extension.", bg=bg, fg="#e4e4e7", font=("Segoe UI", 9))
        self.prog_label.pack(anchor="w")
        self.prog_bar = ttk.Progressbar(prog_frame, mode="determinate", maximum=100)
        self.prog_bar.pack(fill="x", pady=(4, 2))

        log_frame = tk.Frame(self.root, bg=card, padx=8, pady=8)
        log_frame.pack(fill="both", expand=True, padx=16, pady=6)
        self.log_text = tk.Text(log_frame, bg=card, fg="#d4d4d8", font=("Consolas", 9), relief="flat", wrap="word", state="disabled")
        self.log_text.pack(fill="both", expand=True)

        btn_bar = tk.Frame(self.root, bg=bg)
        btn_bar.pack(fill="x", padx=16, pady=(4, 14))
        tk.Button(btn_bar, text="Giải phóng RAM", bg="#3f3f46", fg=fg, relief="flat", padx=10, pady=6, command=self.on_unload).pack(side="left", padx=(0, 6))
        tk.Button(btn_bar, text="Dọn Cache", bg="#7f1d1d", fg="#fecaca", relief="flat", padx=10, pady=6, command=self.on_clear_cache).pack(side="left", padx=(0, 6))
        tk.Button(btn_bar, text="Mở thư mục SRT", bg="#3f3f46", fg=fg, relief="flat", padx=10, pady=6, command=self.open_cache_dir).pack(side="left", padx=(0, 6))
        tk.Button(btn_bar, text="Thoát hẳn", bg="#27272a", fg="#a1a1aa", relief="flat", padx=10, pady=6, command=self.quit_app).pack(side="right")

    def _save_ui_prefs(self):
        CONFIG.update({
            "model": self.model_var.get(),
            "source_lang": self.src_lang_var.get(),
            "target_lang": self.dst_lang_var.get(),
            "bilingual": self.bilingual_var.get(),
            "minimize_to_tray": self.tray_pref_var.get(),
        })
        save_config(CONFIG)

    def _start_tray(self):
        png_path = get_resource_path(os.path.join("assets", "icon.png"))
        img = Image.open(png_path) if os.path.isfile(png_path) else Image.new("RGB", (64, 64), (255, 224, 102))
        menu = pystray.Menu(
            pystray.MenuItem("Mở SubStudio", lambda: self.root.after(0, self.show_window), default=True),
            pystray.MenuItem("Giải phóng RAM", lambda: self.root.after(0, unload_models)),
            pystray.MenuItem("Dọn Cache", lambda: self.root.after(0, clear_cache_and_tmp)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Thoát hoàn toàn", lambda: self.root.after(0, self.quit_app)),
        )
        self.tray_icon = pystray.Icon(APP_NAME, img, f"{APP_NAME} (Online)", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _poll_ui_queue(self):
        try:
            while True:
                kind, payload = UI_QUEUE.get_nowait()
                if kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", payload + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "progress":
                    pct, msg = payload
                    self.prog_bar["value"] = pct
                    self.prog_label.configure(text=msg)
        except queue.Empty:
            pass
        if not self._exiting:
            self.root.after(150, self._poll_ui_queue)

    def _auto_unload_check(self):
        idle_limit = int(CONFIG.get("auto_unload_minutes", 10)) * 60
        if idle_limit > 0 and MODEL_CACHE and (time.time() - LAST_AI_USED > idle_limit):
            unload_models()
        if not self._exiting:
            self.root.after(30000, self._auto_unload_check)

    def start_from_url(self):
        url = self.url_var.get().strip()
        if not url.startswith("http"):
            messagebox.showwarning("Thiếu link", "Vui lòng dán link video hợp lệ (http/https).")
            return
        job_id = uuid.uuid4().hex[:10]
        JOBS[job_id] = {"job_id": job_id, "state": "queued", "progress": 5, "message": "Đang khởi tạo..."}
        threading.Thread(
            target=run_job,
            args=(job_id, url, self.model_var.get(), self.src_lang_var.get(), self.dst_lang_var.get(), self.bilingual_var.get(), False),
            daemon=True,
        ).start()

    def pick_local_file(self):
        path = filedialog.askopenfilename(
            title="Chọn file video/audio",
            filetypes=[("Media files", "*.mp4 *.mkv *.webm *.avi *.mov *.m4a *.mp3"), ("All files", "*.*")],
        )
        if not path:
            return
        job_id = uuid.uuid4().hex[:10]
        JOBS[job_id] = {"job_id": job_id, "state": "queued", "progress": 5, "message": "Đang khởi tạo..."}
        threading.Thread(
            target=run_job,
            args=(job_id, path, self.model_var.get(), self.src_lang_var.get(), self.dst_lang_var.get(), self.bilingual_var.get(), True),
            daemon=True,
        ).start()

    def on_unload(self):
        n = unload_models()
        messagebox.showinfo("Giải phóng RAM", f"Đã gỡ {n} model Whisper khỏi RAM/VRAM.")

    def on_clear_cache(self):
        freed = clear_cache_and_tmp()
        messagebox.showinfo("Dọn cache", f"Đã xóa cache & file tạm (~{freed:.2f} MB).")

    def open_cache_dir(self):
        try:
            if sys.platform == "win32":
                os.startfile(CACHE_DIR)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", CACHE_DIR])
            else:
                subprocess.Popen(["xdg-open", CACHE_DIR])
        except Exception as exc:
            messagebox.showerror("Lỗi", str(exc))

    def on_window_close(self):
        if HAS_TRAY and self.tray_pref_var.get():
            self.root.withdraw()
            log_ui("[Tray] Đã thu nhỏ xuống khay hệ thống (server vẫn chạy).")
        else:
            self.quit_app()

    def quit_app(self):
        self._exiting = True
        unload_models()
        try:
            if self.tray_icon:
                self.tray_icon.stop()
        except Exception:
            pass
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    if is_port_in_use(HOST, PORT):
        # Single-instance guard: avoid colliding with already-running SubStudio
        try:
            tmp_root = tk.Tk()
            tmp_root.withdraw()
            messagebox.showinfo(APP_NAME, f"{APP_NAME} đang chạy sẵn rồi! Hãy kiểm tra khay hệ thống (góc phải taskbar).")
            tmp_root.destroy()
        except Exception:
            pass
        sys.exit(0)

    start_min = "--minimized" in sys.argv
    root = tk.Tk()
    app = SubStudioApp(root, start_minimized=start_min)
    root.mainloop()
