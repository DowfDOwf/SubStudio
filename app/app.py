import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
import base64
import difflib
import gc
import io
import hashlib
import http.client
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
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import filedialog, messagebox

import customtkinter as ctk

try:
    import pystray
    from PIL import Image
    HAS_TRAY = True
except Exception:
    HAS_TRAY = False

try:
    from pypinyin import Style, pinyin as get_pinyin
    HAS_PINYIN = True
except Exception:
    HAS_PINYIN = False

try:
    import numpy as np
    from PIL import Image
    from rapidocr_onnxruntime import RapidOCR
    HAS_OCR = True
except Exception:
    HAS_OCR = False

HAS_WINOCR = False
WINOCR_ZH_LANG = ""
try:
    if sys.platform == "win32":
        import winocr as _winocr
        HAS_WINOCR = True
except Exception:
    HAS_WINOCR = False


def _detect_winocr_zh_lang():
    global WINOCR_ZH_LANG
    if not HAS_WINOCR:
        return ""
    if WINOCR_ZH_LANG:
        return WINOCR_ZH_LANG
    try:
        from winrt.windows.media.ocr import OcrEngine
        langs = [l.language_tag for l in OcrEngine.available_recognizer_languages]
        for pref in ("zh-Hans-CN", "zh-Hans", "zh-CN", "zh-Hant-TW", "zh-Hant", "zh-TW"):
            for tag in langs:
                if tag.lower() == pref.lower():
                    WINOCR_ZH_LANG = tag
                    return tag
        for tag in langs:
            if tag.lower().startswith("zh"):
                WINOCR_ZH_LANG = tag
                return tag
    except Exception:
        pass
    return ""


WINOCR_ZH_READY = bool(_detect_winocr_zh_lang())

APP_NAME = "SubStudio"
APP_VERSION = "1.6.4"
HOST = "127.0.0.1"
PORT = 8765

# Theme palette
BG_MAIN = "#0f1117"
BG_SIDEBAR = "#13161f"
BG_CARD = "#191d28"
BORDER = "#262b38"
TEXT_PRIMARY = "#f8fafc"
TEXT_MUTED = "#94a3b8"
ACCENT = "#facc15"
ACCENT_HOVER = "#eab308"
SUCCESS = "#22c55e"
DANGER = "#ef4444"
DANGER_BG = "#3b151a"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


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
    "engine": "auto",  # auto | gemini | whisper
    "gemini_api_key": "",
    "gemini_model": "gemini-3.5-flash-lite",
    "model": "small",
    "source_lang": "auto",
    "target_lang": "vi",
    "bilingual": True,
    "add_pinyin": True,
    "auto_unload_minutes": 10,
    "minimize_to_tray": True,
}


def load_config():
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                return {**DEFAULT_CONFIG, **json.load(f)}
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
OCR_ENGINE = None
OCR_LOCK = threading.Lock()
TR_CACHE_PATH = os.path.join(DATA_DIR, "tr_cache.json")
TR_CACHE_MAX = 15000
TR_CACHE_LOCK = threading.Lock()
_TR_CACHE_DIRTY = 0
_TR_CACHE_LAST_SAVE = 0.0
OCR_TR_CACHE = {}


def _load_tr_cache():
    if os.path.isfile(TR_CACHE_PATH):
        try:
            with open(TR_CACHE_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                with TR_CACHE_LOCK:
                    for k, v in data.items():
                        if isinstance(v, list) and len(v) == 2:
                            OCR_TR_CACHE[str(k)] = (str(v[0]), str(v[1]))
        except Exception as exc:
            logging.warning("Failed to load tr_cache: %s", exc)


def _save_tr_cache_if_needed(force=False):
    global _TR_CACHE_DIRTY, _TR_CACHE_LAST_SAVE
    now = time.time()
    if not force and (_TR_CACHE_DIRTY == 0 or (_TR_CACHE_DIRTY < 8 and now - _TR_CACHE_LAST_SAVE < 8.0)):
        return
    with TR_CACHE_LOCK:
        snap = dict(OCR_TR_CACHE)
        _TR_CACHE_DIRTY = 0
        _TR_CACHE_LAST_SAVE = now
    def _writer():
        try:
            tmp_p = TR_CACHE_PATH + ".tmp"
            with open(tmp_p, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False)
            os.replace(tmp_p, TR_CACHE_PATH)
        except Exception as exc:
            logging.warning("Failed to save tr_cache: %s", exc)
    threading.Thread(target=_writer, daemon=True, name="substudio_cache_save").start()


def _put_tr_cache(key, py, tr):
    global _TR_CACHE_DIRTY
    if not tr:
        return
    with TR_CACHE_LOCK:
        if key in OCR_TR_CACHE:
            OCR_TR_CACHE.pop(key, None)
        elif len(OCR_TR_CACHE) >= TR_CACHE_MAX:
            OCR_TR_CACHE.pop(next(iter(OCR_TR_CACHE)))
        OCR_TR_CACHE[key] = (py, tr)
        _TR_CACHE_DIRTY += 1
    _save_tr_cache_if_needed(force=False)


_load_tr_cache()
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
            if sys.platform == "win32":
                import ctypes
                try:
                    ctypes.WinDLL("cublas64_12.dll")
                except OSError:
                    logging.warning("CUDA GPU detected but cublas64_12.dll missing -> falling back to CPU (int8)")
                    return "cpu", "int8"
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
            log_ui(f"[AI] Model '{model_name}' đã sẵn sàng.")
        return MODEL_CACHE[model_name]


def get_ocr_engine():
    global OCR_ENGINE
    if not HAS_OCR:
        raise RuntimeError("Chưa cài đặt rapidocr-onnxruntime trong bản build này.")
    with OCR_LOCK:
        if OCR_ENGINE is None:
            log_ui("[OCR] Đang nạp RapidOCR chế độ nhẹ CPU (2 luồng, bỏ xoay góc)...")
            try:
                # Cap ONNX Runtime threads so Chrome & video playback stay smooth
                half_cores = max(2, min(4, (os.cpu_count() or 4) // 2))
                OCR_ENGINE = RapidOCR(
                    det_use_cls=False,
                    intra_op_num_threads=half_cores,
                    inter_op_num_threads=1,
                    det_limit_side_len=480,
                )
            except TypeError:
                try:
                    OCR_ENGINE = RapidOCR(
                        intra_op_num_threads=2,
                        inter_op_num_threads=1,
                    )
                except TypeError:
                    OCR_ENGINE = RapidOCR()
            log_ui("[OCR] RapidOCR (nhẹ CPU) đã sẵn sàng.")
        return OCR_ENGINE


def _run_ocr_gemini(raw_b64, target_lang="vi", add_pinyin=True):
    api_key = (CONFIG.get("gemini_api_key") or "").strip()
    if not api_key:
        raise RuntimeError("Chưa nhập Gemini API Key trong Cài đặt của app SubStudio.")
    lang_label = "tiếng Việt tự nhiên" if target_lang == "vi" else ("English" if target_lang == "en" else target_lang)
    prompt = (
        "Đọc chính xác dòng phụ đề chữ Hán (hoặc ngôn ngữ gốc) trong ảnh và dịch sang "
        f"{lang_label}. Trả về ĐÚNG 2 dòng:\n"
        "Dòng 1: câu gốc trong ảnh\n"
        f"Dòng 2: bản dịch {lang_label} (tuyệt đối không giải thích thêm).\n"
        "Nếu ảnh không có phụ đề, trả về: EMPTY"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"inline_data": {"mime_type": "image/jpeg", "data": raw_b64}},
                    {"text": prompt},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 120},
    }
    body = json.dumps(payload).encode("utf-8")
    selected = (CONFIG.get("gemini_model") or "gemini-3.5-flash-lite").strip()
    candidates = []
    for m in [selected, "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]:
        if m and m not in candidates:
            candidates.append(m)

    last_err = None
    data = None
    for model_id in candidates:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
        req = urllib.request.Request(endpoint, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as he:
            last_err = RuntimeError(f"Gemini Vision HTTP {he.code}")
            if he.code not in (404, 429, 500, 503):
                raise last_err from he
        except Exception as net_err:
            last_err = RuntimeError(f"Gemini Vision lỗi: {net_err}")
            continue

    if data is None:
        raise last_err or RuntimeError("Không gọi được Gemini Vision API.")

    cands = data.get("candidates") or []
    parts = (cands[0].get("content", {}).get("parts") or []) if cands else []
    raw_txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not raw_txt or raw_txt.upper() == "EMPTY":
        return "", "", ""
    lines = [l.strip() for l in raw_txt.splitlines() if l.strip()]
    src_line = lines[0] if lines else ""
    tr_line = lines[1] if len(lines) >= 2 else ""
    py = to_pinyin_line(src_line) if (add_pinyin and HAS_PINYIN and re.search(r"[\u4e00-\u9fff]", src_line)) else ""
    return src_line, py, tr_line



_TR_LOCAL = threading.local()
_TR_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="substudio_tr")
_WINOCR_WORKER_LOCK = threading.Lock()
_WINOCR_LOOP = None
_WINOCR_THREAD = None
_WINOCR_ENGINE_CACHE = {}


def _get_host_conn(host, attr_name):
    conn = getattr(_TR_LOCAL, attr_name, None)
    if conn is None:
        conn = http.client.HTTPSConnection(host, timeout=1.4)
        setattr(_TR_LOCAL, attr_name, conn)
    return conn


def _reset_host_conn(attr_name):
    conn = getattr(_TR_LOCAL, attr_name, None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        setattr(_TR_LOCAL, attr_name, None)


def _translate_google_client(text, target_lang="vi", source_lang="auto", client="gtx"):
    params = urllib.parse.urlencode({
        "client": client,
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": text,
    })
    path = f"/translate_a/single?{params}"
    headers = {"User-Agent": "Mozilla/5.0", "Connection": "keep-alive"}
    attr = f"gconn_{client}"
    for attempt in range(2):
        try:
            conn = _get_host_conn("translate.googleapis.com", attr)
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status != 200:
                _reset_host_conn(attr)
                continue
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, list) and data and isinstance(data[0], list):
                return "".join(item[0] for item in data[0] if item and item[0]).strip()
            return ""
        except Exception:
            _reset_host_conn(attr)
            if attempt == 1:
                raise
    return ""


def _translate_clients5(text, target_lang="vi", source_lang="auto"):
    params = urllib.parse.urlencode({
        "client": "dict-chrome-ex",
        "sl": source_lang,
        "tl": target_lang,
        "q": text,
    })
    path = f"/translate_a/t?{params}"
    headers = {"User-Agent": "Mozilla/5.0", "Connection": "keep-alive"}
    attr = "c5conn"
    for attempt in range(2):
        try:
            conn = _get_host_conn("clients5.google.com", attr)
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status != 200:
                _reset_host_conn(attr)
                continue
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, list) and data:
                first = data[0]
                if isinstance(first, str):
                    return first.strip()
                if isinstance(first, list) and first and isinstance(first[0], str):
                    return first[0].strip()
            return ""
        except Exception:
            _reset_host_conn(attr)
            if attempt == 1:
                raise
    return ""


def _extract_clean_ocr_zh(text, source_lang="auto"):
    """For bilingual hardcoded subs (English + Chinese), strip broken English OCR noise
    so Google Translate gets clean Chinese (faster, accurate, fewer flickering re-translates)."""
    raw = (text or "").strip()
    if not raw:
        return ""
    sl = (source_lang or "auto").lower()
    if sl not in ("auto", "zh", "zh-cn", "zh-tw", "zh-hans", "zh-hant"):
        return raw
    cjk_chars = re.findall(r"[一-鿿]", raw)
    if len(cjk_chars) < 2:
        return raw
    # Keep CJK characters + Chinese/basic sentence punctuation + digits between CJK
    cleaned = re.sub(r"[A-Za-z]+(?:'[A-Za-z]+)?", " ", raw)
    cleaned = re.sub(r"[^0-9一-鿿，。！？；：、“”‘’（）《》·…—,.!?;:\-\s]", "", cleaned)
    cleaned = re.sub(r"\s+", "", cleaned)
    # Trim leading stray punctuation or single OCR artifact digits at edges
    cleaned = re.sub(r"^[,.;:!?、，。；：！？\-]+", "", cleaned).strip()
    # If stripped too aggressively, keep original
    if len(re.findall(r"[一-鿿]", cleaned)) < 2:
        return raw
    return cleaned


def _is_similar_ocr(a, b):
    a = (a or "").strip()
    b = (b or "").strip()
    if not a or not b:
        return False
    if a == b:
        return True
    if abs(len(a) - len(b)) <= 1 and min(len(a), len(b)) >= 4:
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.88
    return False


def translate_fast(text, target_lang="vi", source_lang="auto"):
    clean = (text or "").strip()
    if not clean:
        return ""
    # Explicit sl=zh-CN skips Google's auto-detection step (~30-80ms faster)
    sl = source_lang or "auto"
    if sl == "auto" and re.search(r"[一-鿿]", clean):
        sl = "zh-CN"

    futs = [
        _TR_POOL.submit(_translate_clients5, clean, target_lang, sl),
        _TR_POOL.submit(_translate_google_client, clean, target_lang, sl, "gtx"),
        _TR_POOL.submit(_translate_google_client, clean, target_lang, sl, "dict-chrome-ex"),
    ]
    try:
        for fut in as_completed(futs, timeout=1.35):
            try:
                res = fut.result()
                if res:
                    return res
            except Exception:
                continue
    except Exception:
        pass
    # v1.6.4: No sequential retry to prevent ~3s stalls on fast dialogue
    return ""

def _ensure_winocr_loop():
    global _WINOCR_LOOP, _WINOCR_THREAD
    with _WINOCR_WORKER_LOCK:
        if _WINOCR_LOOP is not None and _WINOCR_THREAD is not None and _WINOCR_THREAD.is_alive():
            return _WINOCR_LOOP
        ready = threading.Event()
        def _runner():
            global _WINOCR_LOOP
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            _WINOCR_LOOP = loop
            ready.set()
            loop.run_forever()
        _WINOCR_THREAD = threading.Thread(target=_runner, daemon=True, name="substudio_winocr")
        _WINOCR_THREAD.start()
        ready.wait(timeout=3.0)
        return _WINOCR_LOOP


def _winocr_recognize_fast(img_rgba, lang_tag):
    """Run WinRT OcrEngine inside a persistent loop with cached engine instance."""
    async def _coro():
        # Try cached native OcrEngine + direct SoftwareBitmap first (lowest overhead)
        engine = _WINOCR_ENGINE_CACHE.get(lang_tag)
        try:
            from winrt.windows.media.ocr import OcrEngine
            from winrt.windows.globalization import Language
            from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
            from winrt.windows.security.cryptography import CryptographicBuffer
            if engine is None:
                engine = OcrEngine.try_create_from_language(Language(lang_tag))
                if engine is not None:
                    _WINOCR_ENGINE_CACHE[lang_tag] = engine
            if engine is not None:
                # Convert RGBA -> BGRA bytes for Windows SoftwareBitmap
                w, h = img_rgba.size
                raw_bytes = img_rgba.tobytes("raw", "BGRA")
                buf = CryptographicBuffer.create_from_byte_array(raw_bytes)
                sb = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, w, h)
                return await engine.recognize_async(sb)
        except Exception:
            pass
        # Fallback: winocr helper still inside the persistent loop (avoids asyncio.run overhead)
        return await _winocr.recognize_pil(img_rgba, lang=lang_tag)
    return _coro()


def _run_ocr_winocr(pil_img):
    lang_tag = _detect_winocr_zh_lang()
    if not HAS_WINOCR or not lang_tag:
        return None
    try:
        # Cap width for faster bitmap copy while keeping crisp CJK glyphs
        if pil_img.width > 640:
            new_h = max(24, int(pil_img.height * (640 / pil_img.width)))
            pil_img = pil_img.resize((640, new_h), Image.BILINEAR)
        img_rgba = pil_img if pil_img.mode == "RGBA" else pil_img.convert("RGBA")
        loop = _ensure_winocr_loop()
        if loop is None:
            return None
        fut = asyncio.run_coroutine_threadsafe(_winocr_recognize_fast(img_rgba, lang_tag), loop)
        res = fut.result(timeout=2.5)
        if not res:
            return ""
        if isinstance(res, dict):
            raw = (res.get("text") or "").strip()
        else:
            raw = (getattr(res, "text", "") or "").strip()
            if not raw and getattr(res, "lines", None):
                raw = " ".join((getattr(l, "text", "") or "").strip() for l in res.lines).strip()
        raw = re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])", "", raw)
        return raw.strip()
    except Exception as exc:
        log_ui(f"[OCR:winocr] Lỗi ({exc}) -> chuyển RapidOCR dự phòng")
        return None


def _run_ocr_frame(image_b64, target_lang="vi", source_lang="auto", add_pinyin=True, ocr_mode="winocr", prev_text="", ocr_only=False):
    global LAST_AI_USED
    t0 = time.time()
    raw_b64 = (image_b64 or "").strip()
    if "," in raw_b64 and raw_b64.startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    if not raw_b64:
        return {"ok": True, "text": "", "pinyin": "", "translation": "", "ms": 0}

    mode = (ocr_mode or "winocr").strip().lower()
    if mode == "gemini":
        text, py, tr = _run_ocr_gemini(raw_b64, target_lang=target_lang or "vi", add_pinyin=add_pinyin)
        return {"ok": True, "text": text, "pinyin": py, "translation": tr, "mode": "gemini", "ms": int((time.time() - t0) * 1000)}

    img_bytes = base64.b64decode(raw_b64)
    pil_img = Image.open(io.BytesIO(img_bytes))
    if mode != "winocr":
        pil_img = pil_img.convert("RGB")

    text = ""
    used_mode = mode
    t_ocr_start = time.time()

    # Primary ultra-fast path: persistent Windows.Media.Ocr worker
    if mode == "winocr":
        win_txt = _run_ocr_winocr(pil_img)
        if win_txt is not None:
            text = win_txt
            used_mode = "winocr"
        elif HAS_OCR:
            mode = "lite"
            used_mode = "lite-fallback"
            pil_img = pil_img.convert("RGB")
        else:
            raise RuntimeError("Máy chưa cài gói ngôn ngữ tiếng Trung (zh-Hans) cho Windows OCR.")

    # Secondary path: Single-pass balanced RapidOCR (NO double-pass!)
    if mode in ("lite", "full"):
        if not HAS_OCR:
            raise RuntimeError("Bản build này chưa có RapidOCR offline (hãy dùng Windows OCR hoặc Gemini Vision).")
        max_w = 512 if mode == "lite" else 640
        if pil_img.width > max_w:
            new_h = max(24, int(pil_img.height * (max_w / pil_img.width)))
            pil_img = pil_img.resize((max_w, new_h), Image.BILINEAR)
        arr = np.array(pil_img)

        engine = get_ocr_engine()
        LAST_AI_USED = time.time()
        lines = []
        if mode == "lite" and pil_img.height <= 90:
            try:
                res_rec, _ = engine(arr, use_det=False, use_cls=False, use_rec=True)
                if res_rec:
                    for item in res_rec:
                        if isinstance(item, (list, tuple)) and len(item) >= 2:
                            t = str(item[0] or "").strip()
                            if t and float(item[1] or 0) >= 0.50:
                                lines.append(t)
            except Exception:
                pass
        else:
            try:
                result, _ = engine(arr, use_det=True, use_cls=False, use_rec=True)
            except TypeError:
                result, _ = engine(arr)
            if result:
                ordered = sorted(result, key=lambda item: (item[0][0][1] // 12, item[0][0][0]))
                for item in ordered:
                    t = (item[1] or "").strip()
                    if t and float(item[2] or 0) >= 0.55:
                        lines.append(t)
        text = " ".join(lines).strip()

    ocr_ms = int((time.time() - t_ocr_start) * 1000)

    text = _extract_clean_ocr_zh(text, source_lang=source_lang)
    # v1.6.4: Strict junk filter — drop fragments like "19 』" unless >=2 CJK chars or a real >=3-letter word
    cjk_n = len(re.findall(r"[一-鿿]", text))
    sl_l = (source_lang or "auto").lower()
    if cjk_n < 2:
        if sl_l in ("zh", "zh-cn", "zh-tw", "zh-hans", "zh-hant") or not re.search(r"[A-Za-z]{3,}", text):
            text = ""
    if not text:
        return {"ok": True, "text": "", "pinyin": "", "translation": "", "mode": used_mode, "ms": int((time.time() - t0) * 1000), "ocr_ms": ocr_ms}

    # Fast short-circuit if subtitle hasn't meaningfully changed on screen
    if prev_text and _is_similar_ocr(text, prev_text):
        return {"ok": True, "text": text, "same": True, "mode": used_mode, "ms": int((time.time() - t0) * 1000), "ocr_ms": ocr_ms}

    cache_key = f"{source_lang}->{target_lang}|{int(bool(add_pinyin))}|{text}"
    with TR_CACHE_LOCK:
        hit = OCR_TR_CACHE.get(cache_key)
    if hit:
        py, tr = hit
        ms_val = int((time.time() - t0) * 1000)
        log_ui(f"[OCR:{used_mode}] {ms_val}ms (ocr:{ocr_ms}ms cache) | {text[:40]}")
        return {"ok": True, "text": text, "pinyin": py, "translation": tr, "mode": used_mode, "ms": ms_val, "ocr_ms": ocr_ms, "tr_ms": 0, "cached": True}

    py = to_pinyin_line(text) if (add_pinyin and HAS_PINYIN and cjk_n > 0) else ""
    if ocr_only:
        ms_val = int((time.time() - t0) * 1000)
        return {"ok": True, "text": text, "pinyin": py, "translation": "", "pending_tr": True, "mode": used_mode, "ms": ms_val, "ocr_ms": ocr_ms}

    t_tr_start = time.time()
    try:
        tr = translate_fast(text, target_lang=target_lang or "vi", source_lang=source_lang or "auto")
    except Exception:
        tr = ""
    tr_ms = int((time.time() - t_tr_start) * 1000)

    if tr:
        _put_tr_cache(cache_key, py, tr)
    ms_val = int((time.time() - t0) * 1000)
    log_ui(f"[OCR:{used_mode}] {ms_val}ms (ocr:{ocr_ms}ms tr:{tr_ms}ms) | {text[:40]}")
    return {"ok": True, "text": text, "pinyin": py, "translation": tr, "mode": used_mode, "ms": ms_val, "ocr_ms": ocr_ms, "tr_ms": tr_ms}


def unload_models():
    global OCR_ENGINE
    with MODEL_LOCK:
        count = len(MODEL_CACHE)
        MODEL_CACHE.clear()
    with OCR_LOCK:
        if OCR_ENGINE is not None:
            OCR_ENGINE = None
            count += 1
    gc.collect()
    if count > 0:
        log_ui(f"[RAM] Đã giải phóng {count} model Whisper khỏi bộ nhớ.")
    UI_QUEUE.put(("refresh_ram", None))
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
    UI_QUEUE.put(("refresh_history", None))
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


def to_pinyin_line(text):
    if not HAS_PINYIN or not re.search(r"[\u4e00-\u9fff]", text):
        return ""
    try:
        syllables = get_pinyin(text, style=Style.TONE, heteronym=False)
        return " ".join(s[0] for s in syllables if s and s[0]).strip()
    except Exception:
        return ""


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
    out, cursor = [], start
    for idx, p in enumerate(parts):
        nxt = end if idx == len(parts) - 1 else cursor + dur * (len(p) / total_len)
        out.append((cursor, nxt, p))
        cursor = nxt
    return out


def download_audio(url, job_id):
    import yt_dlp
    out_tmpl = os.path.join(TMP_DIR, f"{job_id}.%(ext)s")
    cookies_path = os.path.join(DATA_DIR, "cookies.txt")
    has_cookies = os.path.isfile(cookies_path)

    strategies = [
        ("mặc định", None, False),
        ("android", ["android"], False),
        ("ios", ["ios"], True),
        ("default (bỏ sdkless)", ["default", "-android_sdkless", "-web_embedded"], True),
        ("tv + mweb", ["tv", "mweb", "web_safari"], False),
    ]

    last_err = None
    for idx, (label, clients, force_ipv4) in enumerate(strategies):
        # Xóa file tạm dở dang của lần thử trước
        for old_f in os.listdir(TMP_DIR):
            if old_f.startswith(job_id):
                try:
                    os.remove(os.path.join(TMP_DIR, old_f))
                except OSError:
                    pass

        ydl_opts = {
            "noplaylist": True,
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": out_tmpl,
            "quiet": True,
            "no_warnings": True,
            "cachedir": False,
            "retries": 5,
            "fragment_retries": 5,
            "socket_timeout": 30,
            "geo_bypass": True,
        }
        if has_cookies:
            ydl_opts["cookiefile"] = cookies_path
        if force_ipv4:
            ydl_opts["source_address"] = "0.0.0.0"
        if clients:
            ydl_opts["extractor_args"] = {"youtube": {"player_client": clients}}

        try:
            if idx > 0:
                log_ui(f"[Tải] Thử lại chế độ '{label}'...")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = sanitize_filename(info.get("title") or "video")
                filepath = ydl.prepare_filename(info)
            if not os.path.isfile(filepath):
                for f in os.listdir(TMP_DIR):
                    if f.startswith(job_id):
                        filepath = os.path.join(TMP_DIR, f)
                        break
            if os.path.isfile(filepath) and os.path.getsize(filepath) > 0:
                return filepath, title
            last_err = RuntimeError("Không tìm thấy file audio sau khi tải.")
        except Exception as exc:
            last_err = exc
            err_str = str(exc)
            logging.warning("yt-dlp strategy '%s' failed: %s", label, err_str)
            # Chỉ tiếp tục thử client khác nếu là lỗi 403 / format / SABR
            if not any(k in err_str.lower() for k in ("403", "forbidden", "format", "sabr", "sign in", "bot", "drm")):
                break

    if last_err and "403" in str(last_err):
        raise RuntimeError(
            f"{last_err} | Gợi ý: YouTube đang chặn tải trực tiếp video này. "
            f"Bạn có thể đặt file cookies.txt vào {DATA_DIR} hoặc dùng chức năng chọn file video/audio từ máy."
        )
    raise last_err or RuntimeError("Không thể tải audio từ YouTube.")


def transcribe_with_vad_fallback(model, audio_path, lang_arg):
    try:
        return model.transcribe(
            audio_path,
            language=lang_arg,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            beam_size=5,
        )
    except Exception as exc:
        err = str(exc)
        if "onnx" in err.lower() or "vad" in err.lower() or "NO_SUCHFILE" in err:
            log_ui("[Cảnh báo] Thiếu file silero_vad_v6.onnx, tự chuyển sang chế độ không VAD...")
            return model.transcribe(audio_path, language=lang_arg, vad_filter=False, beam_size=5)
        raise


def _is_youtube_url(url):
    return bool(re.search(r"(youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)", url or "", re.I))


def _strip_code_fences(text):
    text = (text or "").strip()
    m = re.search(r"```(?:srt|txt)?\s*\n([\s\S]*?)\n```", text, re.I)
    return m.group(1).strip() if m else text


def _normalize_srt_timestamp(ts):
    ts = ts.strip().replace(".", ",")
    if re.match(r"^\d{1,2}:\d{2}:\d{2},\d{1,3}$", ts):
        h, m, rest = ts.split(":")
        s, ms = rest.split(",")
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{ms.ljust(3, '0')[:3]}"
    if re.match(r"^\d{1,2}:\d{2}:\d{2}$", ts):
        h, m, s = ts.split(":")
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},000"
    if re.match(r"^\d{1,2}:\d{2},\d{1,3}$", ts):
        m, rest = ts.split(":")
        s, ms = rest.split(",")
        return f"00:{int(m):02d}:{int(s):02d},{ms.ljust(3, '0')[:3]}"
    if re.match(r"^\d{1,2}:\d{2}$", ts):
        m, s = ts.split(":")
        return f"00:{int(m):02d}:{int(s):02d},000"
    return None


def _normalize_gemini_srt(text):
    def repl(m):
        a = _normalize_srt_timestamp(m.group(1))
        b = _normalize_srt_timestamp(m.group(2))
        if a and b:
            return f"{a} --> {b}"
        return m.group(0)
    return re.sub(
        r"(\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)\s*(?:-->|–>|->|-)\s*(\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)",
        repl,
        text,
    )


def _fetch_youtube_title_oembed(url):
    try:
        oembed = f"https://www.youtube.com/oembed?url={urllib.parse.quote(url, safe='')}&format=json"
        req = urllib.request.Request(oembed, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return sanitize_filename(data.get("title") or "youtube_video")
    except Exception:
        m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{6,15})", url or "")
        return sanitize_filename(m.group(1) if m else "youtube_video")



_VI_DIACRITIC_RE = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE)


def _is_mostly_non_vietnamese(lines):
    sample = [l.strip() for l in lines if l and re.search(r"[A-Za-z]", l)][:40]
    if len(sample) < 3:
        return False
    without_vi = sum(1 for l in sample if not _VI_DIACRITIC_RE.search(l))
    return (without_vi / len(sample)) >= 0.6


def _ts_to_ms(ts):
    m = re.match(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$", (ts or "").strip())
    if not m:
        return None
    h, mi, s, ms = map(int, m.groups())
    return ((h * 3600) + (mi * 60) + s) * 1000 + ms


def _fetch_youtube_duration_sec(url):
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        m = re.search(r'"approxDurationMs":"(\d+)"', html)
        if m:
            return int(m.group(1)) // 1000
        m2 = re.search(r'"lengthSeconds":"(\d+)"', html)
        if m2:
            return int(m2.group(1))
    except Exception:
        pass
    return 0


def _ms_to_ts(ms):
    ms = max(0, int(round(ms)))
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def _fmt_mmss(sec):
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _call_gemini_srt_chunk(clean_url, api_key, candidates, sys_text, prompt, start_sec=None, end_sec=None):
    file_part = {"fileData": {"fileUri": clean_url, "mimeType": "video/*"}}
    if start_sec is not None and end_sec is not None:
        file_part["videoMetadata"] = {
            "startOffset": f"{int(start_sec)}s",
            "endOffset": f"{int(end_sec)}s",
        }
    payload = {
        "systemInstruction": {"parts": [{"text": sys_text}]},
        "contents": [
            {
                "parts": [
                    file_part,
                    {"text": prompt},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2},
    }
    body = json.dumps(payload).encode("utf-8")

    data = None
    last_err = None
    model_used = candidates[0]
    for idx, model_id in enumerate(candidates):
        model_used = model_id
        if idx > 0:
            log_ui(f"[Gemini AI] Model trước không khả dụng, tự thử '{model_id}'...")
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as he:
            detail = ""
            try:
                detail = he.read().decode("utf-8")[:300]
            except Exception:
                pass
            last_err = RuntimeError(f"Gemini API lỗi HTTP {he.code}: {detail}")
            if he.code not in (404, 429, 500, 503):
                raise last_err from he
        except (TimeoutError, socket.timeout, urllib.error.URLError) as net_err:
            last_err = RuntimeError(f"Gemini ({model_id}) timeout/mạng: {net_err}")
            continue

    if data is None:
        raise last_err or RuntimeError("Không gọi được Gemini API.")

    cands = data.get("candidates") or []
    parts = (cands[0].get("content", {}).get("parts") or []) if cands else []
    raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    srt_text = _normalize_gemini_srt(_strip_code_fences(raw_text))

    cues = []
    for block in re.split(r"\r?\n\r?\n", srt_text.strip()):
        lines = [l.rstrip() for l in block.splitlines() if l.strip()]
        ts_idx = next((i for i, l in enumerate(lines) if "-->" in l), -1)
        if ts_idx == -1 or ts_idx + 1 >= len(lines):
            continue
        m_ts = re.match(
            r"^(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})",
            lines[ts_idx].strip(),
        )
        if not m_ts:
            continue
        st_ms = _ts_to_ms(m_ts.group(1))
        ed_ms = _ts_to_ms(m_ts.group(2))
        txt_lines = [l.strip() for l in lines[ts_idx + 1:] if l.strip()]
        if st_ms is None or ed_ms is None or not txt_lines:
            continue
        if ed_ms <= st_ms:
            ed_ms = st_ms + 1500
        cues.append((st_ms, ed_ms, txt_lines))

    if not cues:
        preview = (raw_text or "").replace("\n", " ")[:220]
        logging.warning("Gemini non-SRT reply (%s): %s", model_used, preview)
        raise RuntimeError(f"Gemini không trả về định dạng SRT hợp lệ. Phản hồi: {preview or '(trống)'}")

    # Auto-detect chunk-relative timestamps vs absolute timestamps
    if start_sec and start_sec > 0:
        first_ms = cues[0][0]
        shift_ms = int(start_sec * 1000) if first_ms < (start_sec * 500) else 0
        end_limit_ms = int((end_sec + 8) * 1000) if end_sec else None
        fixed = []
        for st_ms, ed_ms, txt_lines in cues:
            ns, ne = st_ms + shift_ms, ed_ms + shift_ms
            if end_limit_ms and ns > end_limit_ms:
                continue
            fixed.append((ns, ne, txt_lines))
        if fixed:
            cues = fixed

    return cues


def gemini_generate_srt_from_youtube(url, api_key, gemini_model, source_lang, target_lang, bilingual, add_pinyin):
    lang_map = {
        "vi": "tiếng Việt tự nhiên",
        "en": "English",
        "zh-CN": "简体中文",
        "zh": "tiếng Trung",
        "ja": "tiếng Nhật",
        "ko": "tiếng Hàn",
        "auto": "ngôn ngữ gốc trong video",
    }
    src_desc = lang_map.get(source_lang, source_lang or "ngôn ngữ gốc")
    dst_desc = lang_map.get(target_lang, target_lang or "tiếng Việt tự nhiên")

    vi_strict = ""
    if target_lang == "vi":
        vi_strict = (
            "\n5. QUAN TRỌNG: Bản dịch BẮT BUỘC phải là tiếng Việt CÓ DẤU. "
            "TUYỆT ĐỐI KHÔNG dịch sang tiếng Anh, KHÔNG chép lại phụ đề tiếng Anh có sẵn trên YouTube.\n"
            "Ví dụ định dạng chuẩn:\n"
            "1\n00:00:01,000 --> 00:00:03,500\n他家小杰和我孩子同岁。\n"
            "Tiểu Kiệt nhà anh ấy bằng tuổi con tôi."
        )
    if bilingual:
        format_rule = (
            "Mỗi block gồm ĐÚNG 2 dòng nội dung:\n"
            f"- Dòng 1: câu gốc ({src_desc}).\n"
            f"- Dòng 2: bản dịch {dst_desc} tự nhiên, giữ nhất quán tên riêng/thuật ngữ."
        )
    else:
        format_rule = f"Mỗi block gồm 1 dòng bản dịch {dst_desc} tự nhiên."

    prompt = (
        "Hãy nghe toàn bộ lời thoại trong đoạn video YouTube này và tạo phụ đề định dạng chuẩn SRT (.srt).\n"
        "Yêu cầu bắt buộc:\n"
        "1. Chia câu ngắn gọn dễ đọc (mỗi câu khoảng 2–4 giây, không dồn câu quá dài).\n"
        "2. Giữ timestamp chính xác định dạng HH:MM:SS,mmm --> HH:MM:SS,mmm và tăng dần liên tục.\n"
        f"3. {format_rule}\n"
        "4. PHẢI tạo phụ đề đầy đủ liên tục từ GIÂY ĐẦU đến GIÂY CUỐI của đoạn video này, TUYỆT ĐỐI KHÔNG dừng sớm giữa chừng.\n"
        "5. CHỈ trả về nội dung file SRT thuần túy, KHÔNG giải thích, KHÔNG bọc trong markdown ```."
        + vi_strict
    )
    sys_text = (
        f"Bạn là chuyên gia làm phụ đề phim. Mọi dòng bản dịch PHẢI viết bằng {dst_desc}. "
        + ("TUYỆT ĐỐI KHÔNG trả về tiếng Anh dù video YouTube có phụ đề hoặc tiêu đề tiếng Anh." if target_lang == "vi" else "")
    ).strip()

    # Strip &t=... timestamp params so Gemini processes full video cleanly
    clean_url = url
    m_yt = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", url or "")
    if m_yt:
        clean_url = f"https://www.youtube.com/watch?v={m_yt.group(1)}"

    candidates = []
    for m in [gemini_model, "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]:
        if m and m not in candidates:
            candidates.append(m)

    # Auto-split long videos (> 12 min) into 10-min chunks so Gemini never truncates or resets timestamps!
    duration_sec = _fetch_youtube_duration_sec(clean_url)
    chunks = []
    if duration_sec > 720:
        chunk_len = 600  # 10 minutes per chunk
        cur = 0
        while cur < duration_sec and len(chunks) < 12:
            nxt = min(duration_sec, cur + chunk_len)
            if duration_sec - nxt < 45:
                nxt = duration_sec
            chunks.append((cur, nxt))
            cur = nxt
        log_ui(f"[Gemini AI] Video dài {_fmt_mmss(duration_sec)} -> tự chia thành {len(chunks)} đoạn (mỗi đoạn ~10 phút) để không mất phụ đề cuối.")
    else:
        chunks.append((None, None))

    parsed_cues = []
    for ci, (st_s, ed_s) in enumerate(chunks, start=1):
        if ci > 1:
            time.sleep(2.5)  # Gentle pacing to reduce Free-Tier 429/503 spikes
        if st_s is not None and ed_s is not None:
            log_ui(f"[Gemini AI] Đang xử lý đoạn {ci}/{len(chunks)} ({_fmt_mmss(st_s)} → {_fmt_mmss(ed_s)})...")
        try:
            cur_st = st_s
            chunk_total = []
            # Automatically fill missing tail if Gemini stops > 90s early inside a chunk!
            for attempt in range(3):
                part_cues = _call_gemini_srt_chunk(clean_url, api_key, candidates, sys_text, prompt, cur_st, ed_s)
                chunk_total.extend(part_cues)
                if cur_st is None or ed_s is None:
                    break
                last_end_s = max(c[1] for c in part_cues) // 1000
                gap_s = ed_s - last_end_s
                if gap_s <= 90 or last_end_s <= cur_st + 20:
                    break
                if attempt < 2:
                    cur_st = last_end_s
                    log_ui(f"[Gemini AI] Đoạn {ci}/{len(chunks)} dừng sớm tại {_fmt_mmss(cur_st)} -> tự bù tiếp ({_fmt_mmss(cur_st)} → {_fmt_mmss(ed_s)})...")
                    time.sleep(2.0)
            log_ui(f"[Gemini AI] Xong đoạn {ci}/{len(chunks)}: {len(chunk_total)} câu.")
            parsed_cues.extend(chunk_total)
        except Exception as exc:
            if len(chunks) == 1:
                raise
            log_ui(f"[Gemini AI] Cảnh báo đoạn {ci}/{len(chunks)} lỗi ({exc}) -> bỏ qua tiếp tục ghép các đoạn còn lại.")

    if not parsed_cues:
        raise RuntimeError("Gemini không tạo được câu phụ đề nào.")

    # Sort chronologically and drop near-duplicates on chunk seams
    parsed_cues.sort(key=lambda c: c[0])
    deduped = []
    for st_ms, ed_ms, txt_lines in parsed_cues:
        if deduped and abs(st_ms - deduped[-1][0]) < 1200 and txt_lines[0] == deduped[-1][2][0]:
            continue
        deduped.append((st_ms, ed_ms, txt_lines))
    parsed_cues = deduped
    cue_count = len(parsed_cues)

    # Guard: if user asked for Vietnamese but Gemini output English (common on YouTube videos with English CC)
    if target_lang == "vi":
        trans_candidates = [
            (tl[1] if (bilingual and len(tl) >= 2) else tl[0])
            for _, _, tl in parsed_cues if tl
        ]
        if _is_mostly_non_vietnamese(trans_candidates):
            log_ui("[Gemini AI] Phát hiện bản dịch lẫn tiếng Anh -> tự dịch lại sang Tiếng Việt...")
            src_for_tr = source_lang if source_lang not in ("auto", "", None) else "auto"
            if bilingual:
                src_lines = [tl[0] for _, _, tl in parsed_cues if tl]
                vi_lines = translate_batch(src_lines, target_lang="vi", source_lang=src_for_tr)
                for idx_c, ((st_ms, ed_ms, tl), vi_txt) in enumerate(zip(parsed_cues, vi_lines)):
                    parsed_cues[idx_c] = (st_ms, ed_ms, [tl[0], vi_txt])
            else:
                raw_lines = [tl[0] for _, _, tl in parsed_cues if tl]
                vi_lines = translate_batch(raw_lines, target_lang="vi", source_lang="auto")
                for idx_c, ((st_ms, ed_ms, _), vi_txt) in enumerate(zip(parsed_cues, vi_lines)):
                    parsed_cues[idx_c] = (st_ms, ed_ms, [vi_txt])

    rebuilt = []
    for num, (st_ms, ed_ms, txt_lines) in enumerate(parsed_cues, start=1):
        ts_line = f"{_ms_to_ts(st_ms)} --> {_ms_to_ts(ed_ms)}"
        if bilingual and add_pinyin and HAS_PINYIN and len(txt_lines) == 2:
            py = to_pinyin_line(txt_lines[0])
            if py:
                rebuilt.append("\n".join([str(num), ts_line, txt_lines[0], py, txt_lines[1]]))
                continue
        rebuilt.append("\n".join([str(num), ts_line] + txt_lines))
    srt_text = "\n\n".join(rebuilt)

    title = _fetch_youtube_title_oembed(url)
    return srt_text.strip() + "\n", title, cue_count


def run_job(job_id, source_input, model_name, source_lang, target_lang, bilingual, add_pinyin=False, is_local_file=False, engine=None):
    global LAST_AI_USED
    job = JOBS[job_id]
    chosen_engine = (engine or CONFIG.get("engine") or "auto").lower()
    api_key = (CONFIG.get("gemini_api_key") or "").strip()
    gemini_model = (CONFIG.get("gemini_model") or "gemini-3.5-flash-lite").strip()
    use_gemini = (not is_local_file) and _is_youtube_url(source_input) and bool(api_key) and chosen_engine in ("auto", "gemini")

    cache_key = hashlib.md5(
        f"{chosen_engine if use_gemini else 'whisper'}|{source_input}|{gemini_model if use_gemini else model_name}|{source_lang}|{target_lang}|{bilingual}|{add_pinyin}".encode("utf-8")
    ).hexdigest()
    cache_path = os.path.join(CACHE_DIR, f"{cache_key}.srt")
    meta_path = os.path.join(CACHE_DIR, f"{cache_key}.json")

    if not is_local_file and os.path.isfile(cache_path) and os.path.isfile(meta_path):
        with open(cache_path, encoding="utf-8") as f:
            srt_text = f.read()
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        msg = f"Nạp nhanh từ cache (0s): {meta.get('file_name', 'subtitle.srt')}"
        log_ui(f"[Cache] {msg}")
        progress_ui(1.0, msg)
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
        if use_gemini:
            msg = f"Đang tạo SRT bằng Gemini AI ({gemini_model})..."
            job.update({"state": "transcribing", "progress": 30, "message": msg})
            progress_ui(0.30, msg)
            log_ui(f"[Gemini AI] Gửi thẳng link YouTube tới {gemini_model} (không cần yt-dlp)...")
            try:
                srt_text, title, cue_count = gemini_generate_srt_from_youtube(
                    source_input, api_key, gemini_model, source_lang, target_lang, bilingual, add_pinyin
                )
                file_name = f"{title}_gemini_{target_lang}.srt"
                with open(cache_path, "w", encoding="utf-8") as f:
                    f.write(srt_text)
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "file_name": file_name,
                        "cue_count": cue_count,
                        "source": source_input,
                        "engine": gemini_model,
                        "created_at": time.strftime("%Y-%m-%d %H:%M"),
                    }, f, ensure_ascii=False)
                done_msg = f"Hoàn tất (Gemini AI)! {file_name} ({cue_count} câu)"
                log_ui(f"[OK] {done_msg}")
                progress_ui(1.0, done_msg)
                UI_QUEUE.put(("refresh_history", None))
                job.update({
                    "state": "done",
                    "progress": 100,
                    "message": done_msg,
                    "srt": srt_text,
                    "file_name": file_name,
                    "cue_count": cue_count,
                })
                return
            except Exception as g_exc:
                log_ui(f"[Gemini AI] Lỗi: {g_exc}")
                if chosen_engine == "gemini":
                    raise
                log_ui("[Auto] Tự động chuyển về Faster-Whisper offline...")

        if is_local_file:
            audio_path = source_input
            title = sanitize_filename(os.path.splitext(os.path.basename(source_input))[0])
            log_ui(f"[File] Đang xử lý: {os.path.basename(source_input)}")
        else:
            msg = "Đang tải luồng âm thanh..."
            job.update({"state": "downloading", "progress": 10, "message": msg})
            progress_ui(0.10, msg)
            log_ui(f"[Tải] {source_input}")
            audio_path, title = download_audio(source_input, job_id)
            cleanup_audio = True

        msg = f"Đang nạp model Whisper '{model_name}'..."
        job.update({"state": "transcribing", "progress": 25, "message": msg})
        progress_ui(0.25, msg)
        model = get_whisper_model(model_name)
        UI_QUEUE.put(("refresh_ram", None))

        global DEVICE, COMPUTE_TYPE
        lang_arg = None if source_lang in ("auto", "", None) else source_lang
        try:
            segments, info = transcribe_with_vad_fallback(model, audio_path, lang_arg)
            segments = list(segments)
        except Exception as tr_exc:
            if DEVICE == "cuda" and any(k in str(tr_exc).lower() for k in ("cublas", "cudnn", "cuda", "dll")):
                log_ui(f"[CUDA] Thiếu thư viện GPU ({tr_exc}) → tự chuyển sang CPU (int8)...")
                DEVICE, COMPUTE_TYPE = "cpu", "int8"
                unload_models()
                model = get_whisper_model(model_name)
                UI_QUEUE.put(("refresh_ram", None))
                segments, info = transcribe_with_vad_fallback(model, audio_path, lang_arg)
                segments = list(segments)
            else:
                raise
        duration = max(1.0, float(info.duration or 1.0))

        raw_cues = []
        for seg in segments:
            LAST_AI_USED = time.time()
            raw_cues.extend(split_long_segment(seg.start, seg.end, seg.text))
            ratio = min(1.0, seg.end / duration)
            pct = 25 + int(ratio * 50)
            msg = f"Đang nhận diện giọng nói... {int(ratio * 100)}% ({len(raw_cues)} câu)"
            job.update({"progress": pct, "message": msg})
            progress_ui(pct / 100.0, msg)

        if not raw_cues:
            raise RuntimeError("Không nhận diện được lời thoại nào trong video.")

        orig_texts = [c[2] for c in raw_cues]
        detected_lang = info.language or source_lang or "auto"

        if target_lang and target_lang != detected_lang:
            msg = f"Đang dịch {len(orig_texts)} câu sang '{target_lang}'..."
            job.update({"state": "translating", "progress": 82, "message": msg})
            progress_ui(0.82, msg)
            log_ui(f"[Dịch] {detected_lang} → {target_lang} ({len(orig_texts)} câu)")
            translated_texts = translate_batch(orig_texts, target_lang=target_lang, source_lang=detected_lang)
        else:
            translated_texts = orig_texts

        srt_blocks = []
        for idx, ((s, e, orig), tr) in enumerate(zip(raw_cues, translated_texts), start=1):
            if e <= s:
                e = s + 0.5
            lines = []
            if bilingual and tr and tr != orig:
                lines.append(orig)
                if add_pinyin:
                    py = to_pinyin_line(orig)
                    if py:
                        lines.append(py)
                lines.append(tr)
            else:
                lines.append(tr)
            srt_blocks.append(f"{idx}\n{fmt_srt_time(s)} --> {fmt_srt_time(e)}\n" + "\n".join(lines))

        srt_text = "\n\n".join(srt_blocks) + "\n"
        file_name = f"{title}_{target_lang}.srt"

        with open(cache_path, "w", encoding="utf-8") as f:
            f.write(srt_text)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump({
                "file_name": file_name,
                "cue_count": len(srt_blocks),
                "source": source_input,
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            }, f, ensure_ascii=False)

        if is_local_file:
            sidecar = os.path.join(os.path.dirname(source_input), file_name)
            with open(sidecar, "w", encoding="utf-8") as f:
                f.write(srt_text)
            log_ui(f"[Lưu] Đã xuất cạnh file gốc: {sidecar}")

        done_msg = f"Hoàn tất! {file_name} ({len(srt_blocks)} câu)"
        log_ui(f"[OK] {done_msg}")
        progress_ui(1.0, done_msg)
        UI_QUEUE.put(("refresh_history", None))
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
        progress_ui(0.0, f"Lỗi: {err}")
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
                "ocr_ready": bool(HAS_OCR or WINOCR_ZH_READY),
                "winocr_ready": WINOCR_ZH_READY,
                "rapidocr_ready": HAS_OCR,
                "gemini_ready": bool((CONFIG.get("gemini_api_key") or "").strip()),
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
            self._send_json(200, {"ok": True, "unloaded": unload_models()})
            return
        if self.path == "/clear-cache":
            self._send_json(200, {"ok": True, "freed_mb": clear_cache_and_tmp()})
            return
        if self.path == "/translate":
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                data = json.loads(raw)
                text = (data.get("text") or "").strip()
                target_lang = data.get("target_lang", CONFIG.get("target_lang", "vi"))
                source_lang = data.get("source_lang", CONFIG.get("source_lang", "auto"))
                add_pinyin = bool(data.get("add_pinyin", True))
                if not text:
                    self._send_json(200, {"ok": True, "text": "", "translation": "", "tr_ms": 0})
                    return
                cache_key = f"{source_lang}->{target_lang}|{int(bool(add_pinyin))}|{text}"
                with TR_CACHE_LOCK:
                    hit = OCR_TR_CACHE.get(cache_key)
                if hit:
                    py, tr = hit
                    self._send_json(200, {"ok": True, "text": text, "pinyin": py, "translation": tr, "tr_ms": 0, "cached": True})
                    return
                t_tr0 = time.time()
                tr = translate_fast(text, target_lang=target_lang or "vi", source_lang=source_lang or "auto")
                tr_ms = int((time.time() - t_tr0) * 1000)
                py = to_pinyin_line(text) if (add_pinyin and HAS_PINYIN and re.search(r"[一-鿿]", text)) else ""
                if tr:
                    _put_tr_cache(cache_key, py, tr)
                log_ui(f"[TR] {tr_ms}ms | {text[:40]}")
                self._send_json(200, {"ok": True, "text": text, "pinyin": py, "translation": tr, "tr_ms": tr_ms})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return
        if self.path == "/ocr":
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                data = json.loads(raw)
                ocr_mode = (data.get("ocr_mode") or "lite").strip().lower()
                if ocr_mode not in ("gemini", "winocr") and not HAS_OCR:
                    self._send_json(503, {"ok": False, "error": "Bản build này chưa có RapidOCR."})
                    return
                if ocr_mode == "winocr" and not WINOCR_ZH_READY and not HAS_OCR:
                    self._send_json(503, {"ok": False, "error": "Bản build này chưa có RapidOCR."})
                    return
                res = _run_ocr_frame(
                    data.get("image", ""),
                    target_lang=data.get("target_lang", CONFIG.get("target_lang", "vi")),
                    source_lang=data.get("source_lang", CONFIG.get("source_lang", "auto")),
                    add_pinyin=bool(data.get("add_pinyin", True)),
                    ocr_mode=ocr_mode,
                    prev_text=str(data.get("prev_text") or ""),
                    ocr_only=bool(data.get("ocr_only", False)),
                )
                self._send_json(200, res)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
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
                    bool(data.get("add_pinyin", CONFIG["add_pinyin"])),
                    False,
                    data.get("engine", CONFIG.get("engine", "auto")),
                ),
                daemon=True,
            ).start()
            self._send_json(200, {"ok": True, "job_id": job_id})
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def log_message(self, format, *args):
        pass


class SubStudioApp(ctk.CTk):
    def __init__(self, start_minimized=False):
        super().__init__()
        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry("820x560")
        self.minsize(740, 500)
        self.configure(fg_color=BG_MAIN)

        self.tray_icon = None
        self._exiting = False
        self.active_page = "home"

        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.Desktop.App")
            except Exception:
                pass

        ico = get_resource_path(os.path.join("assets", "icon.ico"))
        if sys.platform == "win32" and os.path.isfile(ico):
            def _apply_win_icon():
                try:
                    self.iconbitmap(ico)
                    self.wm_iconbitmap(ico)
                except Exception:
                    pass
            _apply_win_icon()
            self.after(200, _apply_win_icon)

        self.server = ThreadingHTTPServer((HOST, PORT), APIHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

        self._build_layout()
        self.show_page("home")
        self._refresh_history()
        self._refresh_ram_label()

        log_ui(f"[Server] {APP_NAME} v{APP_VERSION} đã sẵn sàng tại http://{HOST}:{PORT}")
        log_ui(f"[Thiết bị] {DEVICE.upper()} ({COMPUTE_TYPE}) | Pinyin: {'Bật' if HAS_PINYIN else 'Không có'}")

        self.protocol("WM_DELETE_WINDOW", self.on_window_close)
        self.after(120, self._poll_ui_queue)
        self.after(30000, self._auto_unload_check)

        if HAS_TRAY:
            self._start_tray()
        if start_minimized and HAS_TRAY:
            self.withdraw()

    def _build_layout(self):
        # Sidebar
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0, fg_color=BG_SIDEBAR, border_width=0)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(22, 18))
        ctk.CTkLabel(brand, text="SubStudio", font=ctk.CTkFont(size=22, weight="bold"), text_color=ACCENT).pack(anchor="w")
        ctk.CTkLabel(brand, text=f"AI Subtitle Studio · v{APP_VERSION}", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(anchor="w")

        self.nav_btns = {}
        nav_items = [
            ("home", "✦  Tạo phụ đề"),
            ("history", "◷  Lịch sử & Cache"),
            ("settings", "⚙  Cài đặt"),
        ]
        for key, label in nav_items:
            btn = ctk.CTkButton(
                self.sidebar,
                text=label,
                anchor="w",
                height=40,
                corner_radius=10,
                font=ctk.CTkFont(size=13, weight="bold"),
                fg_color="transparent",
                text_color=TEXT_MUTED,
                hover_color="#1e2330",
                command=lambda k=key: self.show_page(k),
            )
            btn.pack(fill="x", padx=12, pady=4)
            self.nav_btns[key] = btn

        # Bottom status pill in sidebar
        status_card = ctk.CTkFrame(self.sidebar, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        status_card.pack(side="bottom", fill="x", padx=12, pady=16)
        ctk.CTkLabel(status_card, text="● Extension Ready", font=ctk.CTkFont(size=12, weight="bold"), text_color=SUCCESS).pack(anchor="w", padx=12, pady=(10, 2))
        ctk.CTkLabel(status_card, text=f"{HOST}:{PORT} · {DEVICE.upper()}", font=ctk.CTkFont(size=10), text_color=TEXT_MUTED).pack(anchor="w", padx=12)
        self.ram_label = ctk.CTkLabel(status_card, text="RAM AI: Đang nghỉ", font=ctk.CTkFont(size=10), text_color=TEXT_MUTED)
        self.ram_label.pack(anchor="w", padx=12, pady=(2, 10))

        # Main container
        self.main_area = ctk.CTkFrame(self, fg_color=BG_MAIN, corner_radius=0)
        self.main_area.pack(side="right", fill="both", expand=True, padx=20, pady=18)

        self.pages = {
            "home": self._build_home_page(),
            "history": self._build_history_page(),
            "settings": self._build_settings_page(),
        }

    def _build_home_page(self):
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")

        ctk.CTkLabel(page, text="Tạo phụ đề song ngữ AI", font=ctk.CTkFont(size=20, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(page, text="Dán link video, chọn file .mp4 hoặc bấm trực tiếp từ Chrome Extension.", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(anchor="w", pady=(2, 12))

        # Input Card
        card = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        card.pack(fill="x", pady=(0, 12))

        url_row = ctk.CTkFrame(card, fg_color="transparent")
        url_row.pack(fill="x", padx=16, pady=(16, 10))

        self.url_entry = ctk.CTkEntry(
            url_row,
            placeholder_text="https://www.youtube.com/watch?v=...",
            height=40,
            corner_radius=10,
            fg_color="#11141c",
            border_color=BORDER,
            font=ctk.CTkFont(size=13),
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(url_row, text="Dán", width=62, height=40, corner_radius=10, fg_color="#262b38", hover_color="#333a4b", command=self._paste_url).pack(side="left", padx=(0, 8))
        ctk.CTkButton(url_row, text="Chọn .mp4", width=96, height=40, corner_radius=10, fg_color="#262b38", hover_color="#333a4b", command=self.pick_local_file).pack(side="left")

        # Options Row
        opt_row = ctk.CTkFrame(card, fg_color="transparent")
        opt_row.pack(fill="x", padx=16, pady=(0, 10))

        self.model_var = ctk.StringVar(value=CONFIG["model"])
        self.src_var = ctk.StringVar(value=CONFIG["source_lang"])
        self.dst_var = ctk.StringVar(value=CONFIG["target_lang"])

        for label, var, values in [
            ("Model Whisper", self.model_var, ["tiny", "base", "small", "medium"]),
            ("Ngôn ngữ gốc", self.src_var, ["auto", "zh", "en", "ja", "ko"]),
            ("Dịch sang", self.dst_var, ["vi", "en", "zh-CN"]),
        ]:
            col = ctk.CTkFrame(opt_row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, padx=(0, 10))
            ctk.CTkLabel(col, text=label, font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(anchor="w", pady=(0, 3))
            ctk.CTkOptionMenu(
                col,
                variable=var,
                values=values,
                height=34,
                corner_radius=8,
                fg_color="#11141c",
                button_color="#262b38",
                button_hover_color="#333a4b",
                command=lambda _v: self._save_ui_prefs(),
            ).pack(fill="x")

        # Switches Row
        sw_row = ctk.CTkFrame(card, fg_color="transparent")
        sw_row.pack(fill="x", padx=16, pady=(2, 14))
        self.bilingual_var = ctk.BooleanVar(value=CONFIG["bilingual"])
        self.pinyin_var = ctk.BooleanVar(value=CONFIG["add_pinyin"])

        ctk.CTkSwitch(sw_row, text="Song ngữ (gốc + dịch)", variable=self.bilingual_var, progress_color=ACCENT, command=self._save_ui_prefs).pack(side="left", padx=(0, 20))
        py_sw = ctk.CTkSwitch(sw_row, text="Thêm Pinyin (Hán–Pinyin–Việt)", variable=self.pinyin_var, progress_color=ACCENT, command=self._save_ui_prefs)
        py_sw.pack(side="left")
        if not HAS_PINYIN:
            py_sw.configure(state="disabled")

        # Primary CTA
        ctk.CTkButton(
            card,
            text="⚡  Bắt đầu tạo SRT song ngữ",
            height=42,
            corner_radius=10,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#0f1117",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self.start_from_url,
        ).pack(fill="x", padx=16, pady=(0, 16))

        # Progress Card
        p_card = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        p_card.pack(fill="x", pady=(0, 12))
        self.prog_label = ctk.CTkLabel(p_card, text="Đang chờ yêu cầu từ App hoặc Chrome Extension...", font=ctk.CTkFont(size=12), text_color=TEXT_PRIMARY)
        self.prog_label.pack(anchor="w", padx=16, pady=(12, 6))
        self.prog_bar = ctk.CTkProgressBar(p_card, height=10, corner_radius=99, progress_color=ACCENT, fg_color="#262b38")
        self.prog_bar.set(0)
        self.prog_bar.pack(fill="x", padx=16, pady=(0, 14))

        # Activity Log
        l_card = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        l_card.pack(fill="both", expand=True)
        ctk.CTkLabel(l_card, text="Nhật ký hoạt động", font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT_MUTED).pack(anchor="w", padx=14, pady=(10, 4))
        self.log_box = ctk.CTkTextbox(l_card, fg_color="#11141c", text_color="#cbd5e1", font=ctk.CTkFont(family="Consolas", size=11), corner_radius=8)
        self.log_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.log_box.configure(state="disabled")

        return page

    def _build_history_page(self):
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(hdr, text="Lịch sử phụ đề & Cache", font=ctk.CTkFont(size=20, weight="bold"), text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(hdr, text="Dọn sạch Cache", width=130, height=34, corner_radius=8, fg_color=DANGER_BG, hover_color="#5c1f27", text_color="#fecaca", command=self.on_clear_cache).pack(side="right", padx=(8, 0))
        ctk.CTkButton(hdr, text="Mở thư mục", width=110, height=34, corner_radius=8, fg_color="#262b38", hover_color="#333a4b", command=self.open_cache_dir).pack(side="right")

        self.history_list = ctk.CTkScrollableFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        self.history_list.pack(fill="both", expand=True)
        return page

    def _build_settings_page(self):
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        ctk.CTkLabel(page, text="Cài đặt hệ thống", font=ctk.CTkFont(size=20, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w", pady=(0, 12))

        # Gemini AI Card
        ai_card = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        ai_card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(ai_card, text="Gemini AI Auto (Tạo SRT siêu nhanh, không cần yt-dlp)", font=ctk.CTkFont(size=13, weight="bold"), text_color=ACCENT).pack(anchor="w", padx=18, pady=(14, 4))
        ctk.CTkLabel(ai_card, text="Dán API Key miễn phí từ Google AI Studio. Để trống nếu chỉ muốn chạy Whisper offline.", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(anchor="w", padx=18, pady=(0, 10))

        key_row = ctk.CTkFrame(ai_card, fg_color="transparent")
        key_row.pack(fill="x", padx=18, pady=(0, 10))
        self.gemini_key_entry = ctk.CTkEntry(
            key_row,
            placeholder_text="AIzaSy...",
            show="•",
            height=36,
            corner_radius=8,
            fg_color="#11141c",
            border_color=BORDER,
        )
        if CONFIG.get("gemini_api_key"):
            self.gemini_key_entry.insert(0, CONFIG["gemini_api_key"])
        self.gemini_key_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._key_hidden = True
        def _toggle_key():
            self._key_hidden = not self._key_hidden
            self.gemini_key_entry.configure(show="•" if self._key_hidden else "")
            toggle_btn.configure(text="Hiện" if self._key_hidden else "Ẩn")

        toggle_btn = ctk.CTkButton(key_row, text="Hiện", width=62, height=36, corner_radius=8, fg_color="#262b38", hover_color="#333a4b", command=_toggle_key)
        toggle_btn.pack(side="left", padx=(0, 8))
        ctk.CTkButton(key_row, text="Lấy key miễn phí", width=118, height=36, corner_radius=8, fg_color="#262b38", hover_color="#333a4b", command=lambda: webbrowser.open("https://aistudio.google.com/apikey")).pack(side="left")

        gm_row = ctk.CTkFrame(ai_card, fg_color="transparent")
        gm_row.pack(fill="x", padx=18, pady=(0, 14))
        self.engine_var = ctk.StringVar(value=CONFIG.get("engine", "auto"))
        self.gemini_model_var = ctk.StringVar(value=CONFIG.get("gemini_model", "gemini-3.5-flash-lite"))
        ctk.CTkLabel(gm_row, text="Engine:", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(side="left", padx=(0, 6))
        ctk.CTkOptionMenu(gm_row, variable=self.engine_var, values=["auto", "gemini", "whisper"], width=110, height=32, fg_color="#11141c", button_color="#262b38", command=lambda _v: self._save_ui_prefs()).pack(side="left", padx=(0, 14))
        ctk.CTkLabel(gm_row, text="Model:", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(side="left", padx=(0, 6))
        ctk.CTkOptionMenu(gm_row, variable=self.gemini_model_var, values=["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite"], width=170, height=32, fg_color="#11141c", button_color="#262b38", command=lambda _v: self._save_ui_prefs()).pack(side="left", padx=(0, 14))
        ctk.CTkButton(gm_row, text="Lưu API Key", width=110, height=32, corner_radius=8, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#0f1117", font=ctk.CTkFont(weight="bold"), command=self._save_gemini_key).pack(side="right")

        card = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        card.pack(fill="x", pady=(0, 12))

        self.tray_var = ctk.BooleanVar(value=CONFIG["minimize_to_tray"])
        ctk.CTkSwitch(
            card,
            text="Thu xuống khay hệ thống khi bấm nút X (giữ server chạy ngầm cùng Chrome)",
            variable=self.tray_var,
            progress_color=ACCENT,
            command=self._save_ui_prefs,
        ).pack(anchor="w", padx=18, pady=(18, 12))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 18))
        ctk.CTkButton(row, text="Giải phóng RAM (Unload Whisper)", height=38, corner_radius=10, fg_color="#262b38", hover_color="#333a4b", command=self.on_unload).pack(side="left", padx=(0, 10))
        ctk.CTkButton(row, text="Mở file Log", height=38, corner_radius=10, fg_color="#262b38", hover_color="#333a4b", command=self.open_log_dir).pack(side="left", padx=(0, 10))
        ctk.CTkButton(row, text="Thoát hẳn ứng dụng", height=38, corner_radius=10, fg_color=DANGER_BG, hover_color="#5c1f27", text_color="#fecaca", command=self.quit_app).pack(side="right")

        info = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        info.pack(fill="x")
        ctk.CTkLabel(info, text=f"Thư mục dữ liệu: {DATA_DIR}", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(anchor="w", padx=18, pady=(14, 4))
        ctk.CTkLabel(info, text=f"Cổng liên kết Extension: http://{HOST}:{PORT}", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(anchor="w", padx=18, pady=(0, 14))
        return page

    def show_page(self, key):
        self.active_page = key
        for k, page in self.pages.items():
            if k == key:
                page.pack(fill="both", expand=True)
                self.nav_btns[k].configure(fg_color="#232836", text_color=ACCENT)
            else:
                page.pack_forget()
                self.nav_btns[k].configure(fg_color="transparent", text_color=TEXT_MUTED)
        if key == "history":
            self._refresh_history()

    def _paste_url(self):
        try:
            text = self.clipboard_get().strip()
            if text:
                self.url_entry.delete(0, "end")
                self.url_entry.insert(0, text)
        except Exception:
            pass

    def _refresh_ram_label(self):
        if MODEL_CACHE:
            self.ram_label.configure(text=f"RAM AI: {', '.join(MODEL_CACHE.keys())}", text_color=ACCENT)
        else:
            self.ram_label.configure(text="RAM AI: Đang nghỉ", text_color=TEXT_MUTED)

    def _refresh_history(self):
        for w in self.history_list.winfo_children():
            w.destroy()
        metas = [f for f in os.listdir(CACHE_DIR) if f.endswith(".json")]
        if not metas:
            ctk.CTkLabel(self.history_list, text="Chưa có phụ đề nào trong cache.", text_color=TEXT_MUTED, font=ctk.CTkFont(size=12)).pack(pady=30)
            return
        items = []
        for fn in metas:
            try:
                p = os.path.join(CACHE_DIR, fn)
                with open(p, encoding="utf-8") as f:
                    data = json.load(f)
                data["_srt"] = p.replace(".json", ".srt")
                data["_mtime"] = os.path.getmtime(p)
                items.append(data)
            except Exception:
                pass
        items.sort(key=lambda x: x.get("_mtime", 0), reverse=True)
        for item in items:
            row = ctk.CTkFrame(self.history_list, fg_color="#11141c", corner_radius=10)
            row.pack(fill="x", padx=8, pady=5)
            txt = ctk.CTkFrame(row, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            ctk.CTkLabel(txt, text=item.get("file_name", "subtitle.srt"), font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_PRIMARY, anchor="w").pack(fill="x")
            ctk.CTkLabel(txt, text=f"{item.get('cue_count', 0)} câu · {item.get('created_at', '')}", font=ctk.CTkFont(size=10), text_color=TEXT_MUTED, anchor="w").pack(fill="x")
            srt_path = item["_srt"]
            ctk.CTkButton(row, text="Mở", width=60, height=30, corner_radius=8, fg_color="#262b38", hover_color="#333a4b", command=lambda p=srt_path: self._open_path(p)).pack(side="right", padx=12)

    def _open_path(self, path):
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showerror("Lỗi", str(exc))

    def _save_gemini_key(self):
        CONFIG["gemini_api_key"] = self.gemini_key_entry.get().strip()
        CONFIG["engine"] = self.engine_var.get()
        CONFIG["gemini_model"] = self.gemini_model_var.get()
        save_config(CONFIG)
        status = "đã lưu API Key" if CONFIG["gemini_api_key"] else "đã xóa API Key (chỉ chạy Whisper)"
        log_ui(f"[Gemini AI] {status} | Engine: {CONFIG['engine']} | Model: {CONFIG['gemini_model']}")
        messagebox.showinfo("Gemini AI", f"Đã lưu cài đặt Gemini AI ({status}).")

    def _save_ui_prefs(self):
        CONFIG.update({
            "engine": self.engine_var.get() if hasattr(self, "engine_var") else CONFIG.get("engine", "auto"),
            "gemini_model": self.gemini_model_var.get() if hasattr(self, "gemini_model_var") else CONFIG.get("gemini_model", "gemini-3.5-flash-lite"),
            "model": self.model_var.get(),
            "source_lang": self.src_var.get(),
            "target_lang": self.dst_var.get(),
            "bilingual": self.bilingual_var.get(),
            "add_pinyin": self.pinyin_var.get(),
            "minimize_to_tray": self.tray_var.get(),
        })
        save_config(CONFIG)

    def _start_tray(self):
        png_path = get_resource_path(os.path.join("assets", "icon.png"))
        img = Image.open(png_path) if os.path.isfile(png_path) else Image.new("RGB", (64, 64), (250, 204, 21))
        menu = pystray.Menu(
            pystray.MenuItem("Mở SubStudio", lambda: self.after(0, self.show_window), default=True),
            pystray.MenuItem("Giải phóng RAM", lambda: self.after(0, unload_models)),
            pystray.MenuItem("Dọn Cache", lambda: self.after(0, clear_cache_and_tmp)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Thoát hoàn toàn", lambda: self.after(0, self.quit_app)),
        )
        self.tray_icon = pystray.Icon(APP_NAME, img, f"{APP_NAME} (Online)", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _poll_ui_queue(self):
        try:
            while True:
                kind, payload = UI_QUEUE.get_nowait()
                if kind == "log":
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", payload + "\n")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
                elif kind == "progress":
                    pct, msg = payload
                    self.prog_bar.set(pct)
                    self.prog_label.configure(text=msg)
                elif kind == "refresh_ram":
                    self._refresh_ram_label()
                elif kind == "refresh_history":
                    if self.active_page == "history":
                        self._refresh_history()
        except queue.Empty:
            pass
        if not self._exiting:
            self.after(120, self._poll_ui_queue)

    def _auto_unload_check(self):
        idle_limit = int(CONFIG.get("auto_unload_minutes", 10)) * 60
        if idle_limit > 0 and MODEL_CACHE and (time.time() - LAST_AI_USED > idle_limit):
            unload_models()
        if not self._exiting:
            self.after(30000, self._auto_unload_check)

    def start_from_url(self):
        url = self.url_entry.get().strip()
        if not url.startswith("http"):
            messagebox.showwarning("Thiếu link", "Vui lòng dán link video hợp lệ (http/https).")
            return
        job_id = uuid.uuid4().hex[:10]
        JOBS[job_id] = {"job_id": job_id, "state": "queued", "progress": 5, "message": "Đang khởi tạo..."}
        threading.Thread(
            target=run_job,
            args=(job_id, url, self.model_var.get(), self.src_var.get(), self.dst_var.get(), self.bilingual_var.get(), self.pinyin_var.get(), False),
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
            args=(job_id, path, self.model_var.get(), self.src_var.get(), self.dst_var.get(), self.bilingual_var.get(), self.pinyin_var.get(), True),
            daemon=True,
        ).start()

    def on_unload(self):
        n = unload_models()
        messagebox.showinfo("Giải phóng RAM", f"Đã gỡ {n} model Whisper khỏi RAM/VRAM.")

    def on_clear_cache(self):
        freed = clear_cache_and_tmp()
        messagebox.showinfo("Dọn cache", f"Đã xóa cache & file tạm (~{freed:.2f} MB).")

    def open_cache_dir(self):
        self._open_path(CACHE_DIR)

    def open_log_dir(self):
        self._open_path(LOG_DIR)

    def on_window_close(self):
        if HAS_TRAY and self.tray_var.get():
            self.withdraw()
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
        self.destroy()


if __name__ == "__main__":
    if is_port_in_use(HOST, PORT):
        try:
            import tkinter as tk
            tmp = tk.Tk()
            tmp.withdraw()
            messagebox.showinfo(APP_NAME, f"{APP_NAME} đang chạy sẵn rồi! Hãy kiểm tra khay hệ thống (góc phải taskbar).")
            tmp.destroy()
        except Exception:
            pass
        sys.exit(0)

    app = SubStudioApp(start_minimized="--minimized" in sys.argv)
    app.mainloop()
