(() => {
  if (window.__SUBSTUDIO_OVERLAY_V12__) return;
  window.__SUBSTUDIO_OVERLAY_V12__ = true;

  const OVERLAY_ID = "substudio-overlay-container";
  const HIDE_STYLE_ID = "substudio-hide-yt-cc-style";
  const TOAST_ID = "substudio-toast";
  const STYLE_ID = "substudio-overlay-styles";

  let cues = [];
  let rawSrtContent = "";
  let lastCueIdx = -1;
  let pausedCueIdx = -1;
  let toastTimer = null;

  let state = {
    mode: "srt",
    ocrEngine: "winocr",
    ocrOnDemand: false,            // "ai" | "auto" | "srt"
    enabled: true,
    hideNativeCC: true,
    displayMode: "all",     // "all" | "bilingual" | "vi_only" | "zh_only"
    autoPause: false,
    shortcutsEnabled: true,
    targetLang: "vi",
    offsetSec: 0,
    fontSize: 22,
    bgOpacity: 0.78,
    bottomPct: 12,
    fileName: "",
  };

  let lastRenderKey = "";
  let rafId = null;

  let captionObserver = null;
  let lastLiveRaw = "";
  let liveTranslated = "";
  let ocrLines = [];
  let ocrTimer = null;
  let ocrBusy = false;
  let ocrEditorEl = null;
  let ocrPrevLuma = null;
  let ocrRegion = { x: 0.12, y: 0.76, w: 0.76, h: 0.20 }; // Default centered subtitle zone
  const OCR_REGION_KEY = "substudioOcrRegions";
  let liveDebounceTimer = null;
  let pendingReqId = 0;

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
      #${OVERLAY_ID} .ss-box {
        display: inline-block;
        position: relative;
        padding: 6px 15px;
        border-radius: 8px;
        pointer-events: auto;
        cursor: default;
        transition: background 0.15s ease;
        border: 1px solid transparent;
      }
      #${OVERLAY_ID} .ss-box:hover {
        border-color: rgba(250, 204, 21, 0.35);
      }
      #${OVERLAY_ID} .ss-actions {
        position: absolute;
        top: -28px;
        right: 0;
        display: flex;
        gap: 4px;
        opacity: 0;
        pointer-events: none;
        transition: opacity 0.15s ease;
        background: rgba(15, 17, 23, 0.92);
        padding: 3px 6px;
        border-radius: 6px;
        border: 1px solid rgba(250, 204, 21, 0.35);
      }
      #${OVERLAY_ID} .ss-box:hover .ss-actions {
        opacity: 1;
        pointer-events: auto;
      }
      #${OVERLAY_ID} .ss-act-btn {
        background: transparent;
        color: #f8fafc;
        border: none;
        font-size: 11px;
        font-weight: 600;
        cursor: pointer;
        padding: 2px 6px;
        border-radius: 4px;
        white-space: nowrap;
        font-family: "Segoe UI", Arial, sans-serif;
      }
      #${OVERLAY_ID} .ss-act-btn:hover {
        background: rgba(250, 204, 21, 0.2);
        color: #facc15;
      }
      #${TOAST_ID} {
        position: absolute;
        top: 16px;
        left: 50%;
        transform: translateX(-50%);
        background: rgba(15, 17, 23, 0.92);
        color: #facc15;
        border: 1px solid rgba(250, 204, 21, 0.45);
        padding: 6px 14px;
        border-radius: 99px;
        font-size: 13px;
        font-weight: 600;
        font-family: "Segoe UI", Arial, sans-serif;
        z-index: 2147483647;
        pointer-events: none;
        opacity: 0;
        transition: opacity 0.18s ease;
      }
      #${TOAST_ID}.show {
        opacity: 1;
      }
    `;
    (document.head || document.documentElement).appendChild(style);
  }

  function showToast(msg) {
    const video = getActiveVideo();
    const mount = getMountContainer(video);
    if (!mount) return;
    let t = document.getElementById(TOAST_ID);
    if (!t) {
      t = document.createElement("div");
      t.id = TOAST_ID;
    }
    if (t.parentElement !== mount) mount.appendChild(t);
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 1300);
  }

  function parseTime(ts) {
    const m = ts.trim().match(/^(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})$/);
    if (!m) return 0;
    return (
      parseInt(m[1], 10) * 3600 +
      parseInt(m[2], 10) * 60 +
      parseInt(m[3], 10) +
      parseInt(m[4].padEnd(3, "0"), 10) / 1000
    );
  }

  function parseSRT(content) {
    const clean = content.replace(/^\uFEFF/, "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const blocks = clean.trim().split(/\n{2,}/);
    const parsed = [];
    for (const block of blocks) {
      const lines = block.split("\n").map((l) => l.trimEnd());
      if (lines.length < 2) continue;
      const timeLineIdx = /^\d+$/.test(lines[0].trim()) ? 1 : 0;
      const match = (lines[timeLineIdx] || "").match(
        /(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})/
      );
      if (!match) continue;
      const textLines = lines
        .slice(timeLineIdx + 1)
        .map((l) => l.replace(/<[^>]+>/g, "").trim())
        .filter(Boolean);
      if (textLines.length === 0) continue;
      parsed.push({ start: parseTime(match[1]), end: parseTime(match[2]), lines: textLines });
    }
    return parsed.sort((a, b) => a.start - b.start);
  }

  function isPinyinLine(line) {
    if (!line) return false;
    if (/[\u4e00-\u9fff]/.test(line)) return false;
    // Any Vietnamese-specific letter/tone immediately disqualifies Pinyin
    if (/[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]/i.test(line)) return false;
    // Strong Pinyin-only tone marks (macron/caron/umlaut)
    if (/[āǎēěīǐōǒūǔǖǘǚǜ]/.test(line)) return true;
    // Weak tone marks only count if line is short and has no punctuation typical of sentences
    return /[áàéèíìóòúù]/.test(line) && !/[,;!?"]/.test(line) && line.split(/\s+/).length <= 12;
  }

  function classifyCueLines(lines) {
    if (!lines || lines.length === 0) return [];
    // Auto CC mode ALWAYS outputs [source_text, translated_text] — never Pinyin
    if (state.mode === "auto") {
      if (lines.length >= 2) {
        return [
          { role: "zh", text: lines[0] },
          { role: "vi", text: lines.slice(1).join(" ") },
        ];
      }
      return [{ role: "zh", text: lines[0] }];
    }
    if (lines.length >= 3) {
      return [
        { role: "zh", text: lines[0] },
        { role: isPinyinLine(lines[1]) ? "py" : "zh", text: lines[1] },
        { role: "vi", text: lines.slice(2).join(" ") },
      ];
    }
    if (lines.length === 2) {
      if (isPinyinLine(lines[1])) {
        return [
          { role: "zh", text: lines[0] },
          { role: "py", text: lines[1] },
        ];
      }
      return [
        { role: "zh", text: lines[0] },
        { role: "vi", text: lines[1] },
      ];
    }
    return [{ role: state.displayMode === "vi_only" ? "vi" : "zh", text: lines[0] }];
  }

  function filterClassified(classified) {
    const mode = state.displayMode;
    if (mode === "all") return classified;
    if (mode === "bilingual") {
      const noPy = classified.filter((item) => item.role !== "py");
      return noPy.length ? noPy : classified;
    }
    if (mode === "vi_only") {
      const vi = classified.filter((item) => item.role === "vi");
      return vi.length ? vi : [classified[classified.length - 1]];
    }
    if (mode === "zh_only") {
      const zh = classified.filter((item) => item.role === "zh");
      return zh.length ? zh : [classified[0]];
    }
    return classified;
  }

  function getActiveVideo() {
    const videos = Array.from(document.querySelectorAll("video"));
    if (videos.length === 0) return null;
    videos.sort((a, b) => {
      const rA = a.getBoundingClientRect();
      const rB = b.getBoundingClientRect();
      return rB.width * rB.height - rA.width * rA.height;
    });
    return videos[0];
  }

  function getSiteKey() {
    const h = window.location.hostname.toLowerCase();
    if (h.includes("youtube.com") || h.includes("youtu.be")) return "youtube";
    if (h.includes("bilibili.com") || h.includes("bilibili.tv")) return "bilibili";
    if (h.includes("iqiyi.com") || h.includes("iq.com")) return "iqiyi";
    if (h.includes("v.qq.com") || h.includes("wetv.vip") || h.includes("wetv.tv")) return "tencent";
    if (h.includes("youku.com") || h.includes("youku.tv")) return "youku";
    if (h.includes("mgtv.com")) return "mgtv";
    if (h.includes("viki.com")) return "viki";
    if (h.includes("netflix.com")) return "netflix";
    return "generic";
  }

  function getMountContainer(video) {
    const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
    if (fsEl) {
      // Never append inside a raw <video> tag (browsers ignore children inside <video>)
      if (fsEl.tagName && fsEl.tagName.toLowerCase() === "video") {
        return fsEl.parentElement || document.body;
      }
      return fsEl;
    }
    const site = getSiteKey();
    const playerSelectors = {
      youtube: "#movie_player",
      bilibili: ".bpx-player-video-area, .bilibili-player-video-wrap",
      iqiyi: ".iqp-player, #flashbox",
      tencent: ".txp_player_video_wrap, #tenvideo_player, .container_inner",
      youku: ".youku-film-player, #ykPlayer, #player, .yk-player, [class*='player-container'], [class*='youku-player']",
      mgtv: ".mgtv-video-player, #mgtv-player-wrap",
      viki: ".vjs-viki-container, .video-js, #viki-player",
      netflix: ".watch-video--player-view, .VideoContainer",
    };
    if (playerSelectors[site]) {
      const match = document.querySelector(playerSelectors[site]);
      if (match) return match;
    }
    return video?.parentElement || document.body;
  }

  function ensureOverlay(video) {
    injectStyles();
    let el = document.getElementById(OVERLAY_ID);
    const mount = getMountContainer(video);
    if (!el) {
      el = document.createElement("div");
      el.id = OVERLAY_ID;
      el.style.cssText = [
        "position: absolute",
        "left: 50%",
        "transform: translateX(-50%)",
        "max-width: 88%",
        "text-align: center",
        "z-index: 2147483647",
        "pointer-events: none",
        "line-height: 1.38",
        "font-family: 'Microsoft YaHei', 'Noto Sans CJK SC', 'PingFang SC', 'Segoe UI', Arial, sans-serif",
        "font-weight: 600",
        "text-shadow: 0 2px 5px rgba(0,0,0,0.92)",
      ].join(";");
    }
    const fsActive = Boolean(document.fullscreenElement || document.webkitFullscreenElement);
    if (fsActive && mount !== document.body) {
      if (getComputedStyle(mount).position === "static") mount.style.position = "relative";
      el.style.position = "fixed";
    } else if (mount !== document.body) {
      if (getComputedStyle(mount).position === "static") mount.style.position = "relative";
      el.style.position = "absolute";
    } else {
      el.style.position = "fixed";
    }
    el.style.zIndex = "2147483647";
    if (el.parentElement !== mount) {
      mount.appendChild(el);
      lastRenderKey = "";
    }
    el.style.bottom = `${state.bottomPct}%`;
    return el;
  }

  function syncHideNativeCC() {
    let styleEl = document.getElementById(HIDE_STYLE_ID);
    const shouldHide =
      state.enabled &&
      state.hideNativeCC &&
      (state.mode === "auto" || state.mode === "ocr" || cues.length > 0);
    if (shouldHide) {
      if (!styleEl) {
        styleEl = document.createElement("style");
        styleEl.id = HIDE_STYLE_ID;
        styleEl.textContent = `
          .ytp-caption-window-container,
          .bpx-player-subtitle-panel-wrap,
          .bilibili-player-video-subtitle,
          .iqp-subtitle,
          .txp_subtitle_container,
          .txp_subtitle_text,
          .player-timedtext-text-container {
            opacity: 0 !important;
            pointer-events: none !important;
          }
        `;
        (document.head || document.documentElement).appendChild(styleEl);
      }
    } else if (styleEl) {
      styleEl.remove();
    }
  }

  function saveVocabItem(lines) {
    const classified = classifyCueLines(lines);
    const zh = (classified.find((i) => i.role === "zh")?.text || lines[0] || "").trim();
    const py = (classified.find((i) => i.role === "py")?.text || "").trim();
    const vi = (classified.find((i) => i.role === "vi")?.text || "").trim();
    if (!zh && !vi) return;

    const video = getActiveVideo();
    const ts = video ? Math.floor(video.currentTime) : 0;
    chrome.storage.local.get(["vocabList"], (saved) => {
      const list = Array.isArray(saved.vocabList) ? saved.vocabList : [];
      if (list.some((item) => item.zh === zh && item.vi === vi)) {
        showToast("Đã có trong sổ từ vựng");
        return;
      }
      list.unshift({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        zh,
        py,
        vi,
        url: window.location.href,
        title: (document.title || "").replace(" - YouTube", "").slice(0, 60),
        timeSec: ts,
        savedAt: new Date().toISOString(),
      });
      chrome.storage.local.set({ vocabList: list.slice(0, 500) }, () => {
        showToast("★ Đã lưu câu vào từ vựng");
      });
    });
  }

  function renderLines(el, lines) {
    if (!state.enabled || !lines || lines.length === 0) {
      if (lastRenderKey !== "") {
        el.innerHTML = "";
        lastRenderKey = "";
      }
      return;
    }

    const classified = classifyCueLines(lines);
    const visible = filterClassified(classified);
    const key =
      visible.map((i) => `${i.role}:${i.text}`).join("\n") +
      `|${state.bgOpacity}|${state.fontSize}|${state.displayMode}`;
    if (key === lastRenderKey) return;
    lastRenderKey = key;

    const box = document.createElement("div");
    box.className = "ss-box";
    box.style.background = `rgba(10, 12, 18, ${state.bgOpacity})`;

    const actions = document.createElement("div");
    actions.className = "ss-actions";

    const btnReplay = document.createElement("button");
    btnReplay.className = "ss-act-btn";
    btnReplay.textContent = "↺ Lặp";
    btnReplay.title = "Lặp lại câu (phím S)";
    btnReplay.addEventListener("click", (e) => {
      e.stopPropagation();
      replayCurrentCue();
    });

    const btnCopy = document.createElement("button");
    btnCopy.className = "ss-act-btn";
    btnCopy.textContent = "Copy";
    btnCopy.title = "Sao chép câu";
    btnCopy.addEventListener("click", (e) => {
      e.stopPropagation();
      navigator.clipboard?.writeText(lines.join("\n")).then(() => showToast("Đã copy câu"));
    });

    const btnSave = document.createElement("button");
    btnSave.className = "ss-act-btn";
    btnSave.textContent = "★ Lưu";
    btnSave.title = "Lưu vào sổ từ vựng";
    btnSave.addEventListener("click", (e) => {
      e.stopPropagation();
      saveVocabItem(lines);
    });

    actions.appendChild(btnReplay);
    actions.appendChild(btnCopy);
    actions.appendChild(btnSave);
    box.appendChild(actions);

    visible.forEach((item, idx) => {
      const div = document.createElement("div");
      div.textContent = item.text;
      if (item.role === "zh") {
        div.style.color = "#f8fafc";
        div.style.fontSize = `${Math.max(13, Math.round(state.fontSize * (visible.length >= 2 ? 0.92 : 1)))}px`;
        div.style.letterSpacing = "0.02em";
      } else if (item.role === "py") {
        div.style.color = "#93c5fd";
        div.style.fontSize = `${Math.max(11, Math.round(state.fontSize * 0.62))}px`;
        div.style.fontWeight = "500";
        div.style.marginTop = "2px";
        div.style.letterSpacing = "0.01em";
      } else {
        div.style.color = "#facc15";
        div.style.fontSize = `${state.fontSize}px`;
        if (idx > 0) div.style.marginTop = "3px";
      }
      box.appendChild(div);
    });

    el.innerHTML = "";
    el.appendChild(box);
  }

  function findCueIndex(t) {
    let lo = 0;
    let hi = cues.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const c = cues[mid];
      if (t < c.start) hi = mid - 1;
      else if (t > c.end) lo = mid + 1;
      else return mid;
    }
    return -1;
  }

  function seekToCue(idx) {
    const video = getActiveVideo();
    if (!video || cues.length === 0) return;
    const clamped = Math.max(0, Math.min(cues.length - 1, idx));
    pausedCueIdx = -1;
    lastCueIdx = clamped;
    video.currentTime = Math.max(0, cues[clamped].start + state.offsetSec + 0.02);
    if (video.paused) video.play().catch(() => {});
  }

  function replayCurrentCue() {
    const video = getActiveVideo();
    if (!video || cues.length === 0) return;
    const t = video.currentTime - state.offsetSec;
    let idx = findCueIndex(t);
    if (idx === -1) {
      idx = lastCueIdx >= 0 ? lastCueIdx : cues.findLastIndex((c) => c.start <= t);
    }
    if (idx >= 0) {
      seekToCue(idx);
      showToast(`↺ Câu ${idx + 1}/${cues.length}`);
    }
  }

  function stepCue(delta) {
    const video = getActiveVideo();
    if (!video || cues.length === 0) return;
    const t = video.currentTime - state.offsetSec;
    let idx = findCueIndex(t);
    if (idx === -1) {
      idx = cues.findIndex((c) => c.start > t);
      if (idx === -1) idx = cues.length - 1;
      else if (delta < 0) idx = Math.max(0, idx - 1);
      else idx = Math.min(cues.length - 1, idx);
    } else {
      idx = Math.max(0, Math.min(cues.length - 1, idx + delta));
    }
    seekToCue(idx);
    showToast(`${delta < 0 ? "⏮" : "⏭"} Câu ${idx + 1}/${cues.length}`);
  }

  const SITE_CAPTION_SELECTORS = {
    youtube: [".ytp-caption-window-container .ytp-caption-segment"],
    bilibili: [
      ".bpx-player-subtitle-panel-text",
      ".bpx-player-subtitle-panel-wrap .bpx-player-subtitle-panel-major-group span",
      ".bilibili-player-video-subtitle .subtitle-item-text",
      "[class*='subtitle-text' i]",
      "[class*='subtitle' i] span",
    ],
    iqiyi: [
      ".iqp-subtitle",
      "[class*='iqp-subtitle'] span",
      "[class*='subtitle-item']",
    ],
    tencent: [
      ".txp_subtitle_text",
      ".txp_subtitle_container span",
      "[class*='txp_subtitle']",
    ],
    youku: [
      "[class*='youku-subtitle']",
      "[class*='ykplayer-subtitle']",
      "[class*='h5player-subtitle']",
      ".yk-subtitle",
      "[class*='subtitle-item' i]",
      "[class*='subtitle-line' i]",
      "[class*='subtitle-text' i]",
      "[class*='cc-text' i]",
    ],
    mgtv: [
      "[class*='mgtv-subtitle']",
      "[class*='subtitle-wrap'] span",
    ],
    viki: [".vjs-text-track-display span", ".vjs-text-track-cue", "[class*='subtitle' i]"],
    netflix: [
      ".player-timedtext-text-container span",
      ".player-timedtext-text-container",
    ],
    generic: [
      ".vjs-text-track-display",
      ".jw-text-track-cue",
      ".plyr__caption",
      "[class*='subtitle-text']",
      "[class*='caption-text']",
    ],
  };

  function readActiveCaptionText() {
    const site = getSiteKey();
    const selectors = SITE_CAPTION_SELECTORS[site] || SITE_CAPTION_SELECTORS.generic;

    const MENU_NOISE_RE = /(Lồng tiếng|Thuyết Minh|Dịch tự động|Bahasa Melayu|Bahasa Indonesia|Português|Español|简体中文|繁體中文|ภาษาไทย|한국어|Tiếng Anh|Tiếng Việt|Phụ đề\s|Cài đặt|\d{1,2}:\d{2}\s*\/\s*\d{1,2}:\d{2}|\b\d+(?:\.\d+)?X\b|\b(?:360|480|720|1080|2160)P\b)/i;
    const BAD_ANCESTOR_SEL = `#${OVERLAY_ID}, button, [role='button'], ul, li, select, option, nav, header, [class*='menu' i], [class*='setting' i], [class*='popup' i], [class*='dropdown' i], [class*='dialog' i], [class*='picker' i], [class*='panel-list' i], [class*='control' i], [class*='toolbar' i]`;

    function isLikelySubtitleEl(e) {
      if (!e || e.closest(BAD_ANCESTOR_SEL)) return false;
      const st = getComputedStyle(e);
      if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity || "1") < 0.1) return false;
      const r = e.getBoundingClientRect();
      if (r.width < 12 || r.height < 8) return false;
      // Exclude big container blocks (like full subtitle-selector panels)
      if (r.height > 180 || e.children.length > 4) return false;
      return true;
    }

    if (site === "youtube") {
      // YouTube native CC container is intentionally hidden with opacity:0 by SubStudio
      const segs = document.querySelectorAll(".ytp-caption-window-container .ytp-caption-segment");
      if (segs && segs.length > 0) {
        const ytText = Array.from(segs)
          .map((e) => (e.textContent || "").replace(/\s+/g, " ").trim())
          .filter(Boolean)
          .join(" ")
          .trim();
        if (ytText) return ytText;
      }
    }

    for (const sel of selectors) {
      const els = document.querySelectorAll(sel);
      if (els && els.length > 0) {
        const isKnownSub = sel.includes("ytp-caption") || sel.includes("bpx-player-subtitle") || sel.includes("player-timedtext") || sel.includes("txp_subtitle") || sel.includes("iqp-subtitle");
        const filtered = isKnownSub
          ? Array.from(els).filter((e) => !e.closest(`#${OVERLAY_ID}`))
          : Array.from(els).filter(isLikelySubtitleEl);
        if (filtered.length === 0) continue;
        // Prefer leaf elements so parent+child don't duplicate text
        const leaves = filtered.filter((e) => !filtered.some((other) => other !== e && e.contains(other)));
        const text = leaves
          .map((e) => (isKnownSub ? (e.textContent || "") : (e.innerText || e.textContent || "")).replace(/\s+/g, " ").trim())
          .filter((t) => t && t.length <= 160 && (isKnownSub || (!MENU_NOISE_RE.test(t) && !/^(CC|HD|4K|720P|1080P|VIP|\d+:\d+)$/i.test(t))))
          .join(" ")
          .trim();
        if (text && text.length <= 240 && (isKnownSub || !MENU_NOISE_RE.test(text))) return text;
      }
    }

    // Smart fallback for sites with randomized CSS hashes (e.g., youku.tv)
    const videoForBox = getActiveVideo();
    if (videoForBox && (site === "youku" || site === "bilibili" || site === "iqiyi" || site === "tencent" || site === "mgtv" || site === "viki" || site === "generic")) {
      const vr = videoForBox.getBoundingClientRect();
      if (vr.width > 200 && vr.height > 150) {
        const root = getMountContainer(videoForBox) || document.body;
        const nodes = root.querySelectorAll("div, span, p");
        const hits = [];
        for (const el of nodes) {
          if (el.children.length > 2) continue;
          if (!isLikelySubtitleEl(el)) continue;
          const r = el.getBoundingClientRect();
          if (r.width < 20 || r.height < 10 || r.bottom > vr.bottom - 48 || r.top < vr.top + vr.height * 0.58) continue;
          const centerX = (r.left + r.right) / 2;
          if (centerX < vr.left + vr.width * 0.15 || centerX > vr.right - vr.width * 0.15) continue;
          const txt = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
          if (!txt || txt.length < 2 || txt.length > 120 || MENU_NOISE_RE.test(txt)) continue;
          if (/^(\d{1,2}:\d{2}|\d+(\.\d+)?X|720P|1080P|4K|HD|CC|VIP|Cài đặt)$/i.test(txt)) continue;
          if (el.children.length === 0 || txt.length <= 60) hits.push({ el, txt, top: r.top });
        }
        if (hits.length > 0) {
          hits.sort((a, b) => a.top - b.top);
          const dedup = [];
          for (const h of hits) {
            if (!dedup.some((d) => d.includes(h.txt) || h.txt.includes(d))) dedup.push(h.txt);
          }
          const combined = dedup.join(" ").trim();
          if (combined && combined.length <= 180) return combined;
        }
      }
    }

    // Fallback: HTML5 native video.textTracks (activeCues)
    const video = getActiveVideo();
    if (video && video.textTracks && video.textTracks.length > 0) {
      for (const track of Array.from(video.textTracks)) {
        if (track.activeCues && track.activeCues.length > 0) {
          const text = Array.from(track.activeCues)
            .map((c) => (c.text || "").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim())
            .filter(Boolean)
            .join(" ")
            .trim();
          if (text) return text;
        }
      }
    }
    return "";
  }

  function readYouTubeCaptionText() {
    return readActiveCaptionText();
  }

  const liveLocalCache = new Map();

  function handleLiveCaptionChange() {
    if (state.mode !== "auto" || !state.enabled) return;
    const raw = readYouTubeCaptionText();
    if (!raw) {
      lastLiveRaw = "";
      liveTranslated = "";
      return;
    }
    if (raw === lastLiveRaw) return;
    lastLiveRaw = raw;

    const target = state.targetLang || "vi";
    const normRaw = raw.replace(/\s+/g, " ").trim();
    const key = `${target}|${normRaw}`;
    if (liveLocalCache.has(key)) {
      liveTranslated = liveLocalCache.get(key);
      lastRenderKey = "";
      return;
    }

    clearTimeout(liveDebounceTimer);
    const snapshotRaw = normRaw;
    const reqId = ++pendingReqId;
    chrome.runtime.sendMessage(
      {
        type: "TRANSLATE",
        text: snapshotRaw,
        targetLang: target,
        sourceLang: "auto",
      },
      (res) => {
        if (chrome.runtime.lastError) return;
        if (res?.ok && res.translated) {
          if (liveLocalCache.size > 600) {
            liveLocalCache.delete(liveLocalCache.keys().next().value);
          }
          liveLocalCache.set(key, res.translated);
          if (snapshotRaw === lastLiveRaw.replace(/\s+/g, " ").trim() || reqId === pendingReqId) {
            liveTranslated = res.translated;
            lastRenderKey = "";
          }
        }
      }
    );
  }


  function loadOcrRegion() {
    try {
      chrome.storage.local.get([OCR_REGION_KEY], (res) => {
        const map = res?.[OCR_REGION_KEY] || {};
        const saved = map[window.location.hostname];
        if (saved && saved.w > 0.05 && saved.h > 0.03) {
          ocrRegion = saved;
        }
      });
    } catch (_e) {}
  }

  function saveOcrRegion(reg) {
    ocrRegion = {
      x: Math.max(0, Math.min(0.9, reg.x)),
      y: Math.max(0, Math.min(0.92, reg.y)),
      w: Math.max(0.12, Math.min(1 - reg.x, reg.w)),
      h: Math.max(0.05, Math.min(1 - reg.y, reg.h)),
    };
    try {
      chrome.storage.local.get([OCR_REGION_KEY], (res) => {
        const map = res?.[OCR_REGION_KEY] || {};
        map[window.location.hostname] = ocrRegion;
        chrome.storage.local.set({ [OCR_REGION_KEY]: map });
      });
    } catch (_e) {}
  }

  function getActiveVideoForOcr() {
    if (typeof getActiveVideo === "function") {
      const v = getActiveVideo();
      if (v) return v;
    }
    const vids = Array.from(document.querySelectorAll("video")).filter((v) => {
      const r = v.getBoundingClientRect();
      return r.width >= 200 && r.height >= 120;
    });
    vids.sort((a, b) => {
      const ra = a.getBoundingClientRect();
      const rb = b.getBoundingClientRect();
      return rb.width * rb.height - ra.width * ra.height;
    });
    return vids[0] || null;
  }

  function closeOcrEditor() {
    if (ocrEditorEl) {
      ocrEditorEl.remove();
      ocrEditorEl = null;
    }
  }

  function openOcrEditor() {
    closeOcrEditor();
    const video = getActiveVideoForOcr();
    if (!video) return;
    const vr = video.getBoundingClientRect();
    let draft = { ...ocrRegion };

    const wrap = document.createElement("div");
    wrap.style.cssText = `
      position: fixed;
      z-index: 2147483647;
      border: 2px dashed #facc15;
      background: rgba(250, 204, 21, 0.12);
      border-radius: 6px;
      cursor: move;
      box-sizing: border-box;
      user-select: none;
    `;

    const applyBox = () => {
      wrap.style.left = `${vr.left + draft.x * vr.width}px`;
      wrap.style.top = `${vr.top + draft.y * vr.height}px`;
      wrap.style.width = `${draft.w * vr.width}px`;
      wrap.style.height = `${draft.h * vr.height}px`;
    };
    applyBox();

    const bar = document.createElement("div");
    bar.style.cssText = `
      position: absolute;
      left: 50%;
      top: -36px;
      transform: translateX(-50%);
      display: flex;
      gap: 6px;
      background: rgba(15, 17, 23, 0.94);
      border: 1px solid rgba(250, 204, 21, 0.5);
      border-radius: 8px;
      padding: 4px 8px;
      white-space: nowrap;
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 12px;
      cursor: default;
    `;
    const btnStyle = "border:none;border-radius:5px;padding:3px 9px;font-weight:600;cursor:pointer;font-size:11.5px;";
    bar.innerHTML = `
      <span style="color:#facc15;align-self:center;margin-right:2px;">Kéo khung bao quanh sub cứng</span>
      <button data-act="save" style="${btnStyle}background:#facc15;color:#0f1117;">Lưu</button>
      <button data-act="reset" style="${btnStyle}background:#1e293b;color:#f8fafc;">Mặc định</button>
      <button data-act="cancel" style="${btnStyle}background:#3b151a;color:#fca5a5;">Hủy</button>
    `;
    wrap.appendChild(bar);

    const handle = document.createElement("div");
    handle.style.cssText = `
      position: absolute;
      right: -5px;
      bottom: -5px;
      width: 14px;
      height: 14px;
      background: #facc15;
      border-radius: 3px;
      cursor: nwse-resize;
    `;
    wrap.appendChild(handle);

    let dragMode = null;
    let startX = 0, startY = 0;
    let startDraft = null;

    wrap.addEventListener("mousedown", (e) => {
      if (e.target.closest("button")) return;
      e.preventDefault();
      e.stopPropagation();
      dragMode = e.target === handle ? "resize" : "move";
      startX = e.clientX;
      startY = e.clientY;
      startDraft = { ...draft };
    });

    const onMove = (e) => {
      if (!dragMode) return;
      const dx = (e.clientX - startX) / vr.width;
      const dy = (e.clientY - startY) / vr.height;
      if (dragMode === "move") {
        draft.x = Math.max(0, Math.min(1 - startDraft.w, startDraft.x + dx));
        draft.y = Math.max(0, Math.min(1 - startDraft.h, startDraft.y + dy));
      } else {
        draft.w = Math.max(0.12, Math.min(1 - startDraft.x, startDraft.w + dx));
        draft.h = Math.max(0.05, Math.min(1 - startDraft.y, startDraft.h + dy));
      }
      applyBox();
    };
    const onUp = () => { dragMode = null; };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);

    bar.addEventListener("click", (e) => {
      const act = e.target?.dataset?.act;
      if (!act) return;
      e.stopPropagation();
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      if (act === "save") {
        saveOcrRegion(draft);
        ocrPrevLuma = null;
      } else if (act === "reset") {
        saveOcrRegion({ x: 0.12, y: 0.76, w: 0.76, h: 0.20 });
        ocrPrevLuma = null;
      }
      closeOcrEditor();
    });

    document.documentElement.appendChild(wrap);
    ocrEditorEl = wrap;
  }

  function computeLumaDiff(canvas) {
    // Compare bright subtitle-pixel mask (luma >= 185) so background camera pans don't trigger OCR
    const W = 48, H = 12;
    const tmp = document.createElement("canvas");
    tmp.width = W;
    tmp.height = H;
    const tctx = tmp.getContext("2d");
    tctx.drawImage(canvas, 0, 0, W, H);
    const data = tctx.getImageData(0, 0, W, H).data;
    const cur = new Uint8Array(W * H);
    let brightCount = 0;
    for (let i = 0; i < W * H; i++) {
      const y = data[i * 4] * 0.299 + data[i * 4 + 1] * 0.587 + data[i * 4 + 2] * 0.114;
      if (y >= 185) {
        cur[i] = 1;
        brightCount++;
      }
    }
    if (!ocrPrevLuma) {
      ocrPrevLuma = cur;
      return brightCount >= 3 ? 100 : 0;
    }
    let changed = 0;
    for (let i = 0; i < cur.length; i++) {
      if (cur[i] !== ocrPrevLuma[i]) changed++;
    }
    ocrPrevLuma = cur;
    // Percentage of changed bright pixels (0..100)
    return (changed / cur.length) * 100;
  }

  let ocrCanvas = null;
  let ocrCtx = null;
  let ocrVideoTainted = false;
  let ocrLastVideoSrc = "";
  let ocrReqSeq = 0;

  function ensureOcrCanvas(w, h) {
    if (!ocrCanvas) {
      ocrCanvas = document.createElement("canvas");
      ocrCtx = ocrCanvas.getContext("2d", { willReadFrequently: true });
    }
    if (ocrCanvas.width !== w || ocrCanvas.height !== h) {
      ocrCanvas.width = w;
      ocrCanvas.height = h;
    }
    return ocrCanvas;
  }

  function cropDirectFromVideo(video, force = false) {
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return null;
    const srcKey = video.currentSrc || video.src || "";
    if (srcKey && srcKey !== ocrLastVideoSrc) {
      ocrLastVideoSrc = srcKey;
      ocrVideoTainted = false;
    }
    if (ocrVideoTainted) return null;
    try {
      const vw = video.videoWidth;
      const vh = video.videoHeight;
      const sx = Math.max(0, ocrRegion.x * vw);
      const sy = Math.max(0, ocrRegion.y * vh);
      const sw = Math.max(20, ocrRegion.w * vw);
      const sh = Math.max(12, ocrRegion.h * vh);
      const cw = Math.min(640, Math.round(sw));
      const ch = Math.max(12, Math.round((cw / sw) * sh));
      const c = ensureOcrCanvas(cw, ch);
      ocrCtx.drawImage(video, sx, sy, sw, sh, 0, 0, cw, ch);
      const diff = computeLumaDiff(c);
      if (!force && diff < 1.2) return { diff, jpeg: null };
      return { diff, jpeg: c.toDataURL("image/jpeg", 0.62) };
    } catch (_e) {
      ocrVideoTainted = true;
      return null;
    }
  }

  function cropImageDataUrl(dataUrl, vr, force = false) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const sxRatio = img.width / window.innerWidth;
        const syRatio = img.height / window.innerHeight;
        const x = Math.max(0, (vr.left + ocrRegion.x * vr.width) * sxRatio);
        const y = Math.max(0, (vr.top + ocrRegion.y * vr.height) * syRatio);
        const w = Math.max(20, ocrRegion.w * vr.width * sxRatio);
        const h = Math.max(12, ocrRegion.h * vr.height * syRatio);
        const cw = Math.min(640, Math.round(w));
        const ch = Math.max(12, Math.round((cw / w) * h));
        const c = ensureOcrCanvas(cw, ch);
        ocrCtx.drawImage(img, x, y, w, h, 0, 0, cw, ch);
        const diff = computeLumaDiff(c);
        if (!force && diff < 1.2) {
          resolve({ diff, jpeg: null });
          return;
        }
        resolve({ diff, jpeg: c.toDataURL("image/jpeg", 0.62) });
      };
      img.onerror = () => resolve(null);
      img.src = dataUrl;
    });
  }

  let ocrUnchangedTicks = 0;
  let ocrDisplayedText = "";

  function sendOcrJpeg(jpeg, eng, force) {
    const reqId = ++ocrReqSeq;
    const prevText = (!force && ocrDisplayedText) ? ocrDisplayedText : "";
    const useTwoPhase = (eng === "winocr" || eng === "lite" || eng === "full");
    ocrLastSentAt = Date.now();
    if (force) ocrLines = ["Đang đọc & dịch..."];
    let released = false;
    const release = () => {
      if (!released) {
        released = true;
        ocrBusy = false;
      }
    };
    const guardTimer = setTimeout(release, 2200);
    chrome.runtime.sendMessage(
      {
        type: "OCR_FRAME",
        payload: {
          image: jpeg,
          target_lang: state.targetLang || "vi",
          source_lang: "auto",
          add_pinyin: true,
          ocr_mode: eng,
          prev_text: prevText,
          ocr_only: useTwoPhase,
        },
      },
      (res) => {
        clearTimeout(guardTimer);
        release();
        if (reqId !== ocrReqSeq) return;
        if (!res?.ok) {
          if (force) ocrLines = [res?.error || "Không thể OCR lúc này."];
          return;
        }
        if (res.same) return;
        if (!res.text) {
          ocrDisplayedText = "";
          ocrLines = force ? ["Không thấy chữ trong vùng quét."] : [];
          return;
        }
        ocrDisplayedText = res.text;
        // Phase 1: Render Hán + Pinyin immediately (~20-35ms), plus cached translation if already available
        const next = [res.text];
        if (res.pinyin) next.push(res.pinyin);
        if (res.translation) next.push(res.translation);
        ocrLines = next;

        // Phase 2: Fetch translation asynchronously without blocking OCR scanning
        if (res.pending_tr && !res.translation) {
          const textKey = res.text;
          const pyVal = res.pinyin || "";
          chrome.runtime.sendMessage(
            {
              type: "OCR_TRANSLATE",
              payload: {
                text: textKey,
                target_lang: state.targetLang || "vi",
                source_lang: "auto",
                add_pinyin: true,
              },
            },
            (trRes) => {
              if (trRes?.ok && trRes.translation && ocrDisplayedText === textKey) {
                const updated = [textKey];
                if (pyVal) updated.push(pyVal);
                updated.push(trRes.translation);
                ocrLines = updated;
              }
            }
          );
        }
      }
    );
  }

  let ocrLastSentAt = 0;
  function pollOcrOnce(force = false) {
    if (!force && (state.mode !== "ocr" || !state.enabled || state.ocrOnDemand)) return;
    if (ocrEditorEl || ocrBusy) return;
    if (!force && document.hidden) return;
    const eng = state.ocrEngine || "winocr";
    // Adaptive polling: 100ms when subtitle is active/changing, relax to 200ms after >1s unchanged
    const baseCd = eng === "gemini" ? 1800 : (eng === "winocr" ? (ocrUnchangedTicks > 10 ? 200 : 100) : 500);
    const now = Date.now();
    if (!force && now - ocrLastSentAt < baseCd) return;
    const video = getActiveVideoForOcr();
    if (!video) return;
    if (!force && (video.paused || video.ended)) return;

    // Fast path: direct <video> canvas crop (~1ms, zero full-screen screenshot IPC)
    const direct = cropDirectFromVideo(video, force);
    if (direct !== null) {
      if (!force && (!direct.jpeg || direct.diff < 1.2)) {
        ocrUnchangedTicks = Math.min(50, ocrUnchangedTicks + 1);
        return;
      }
      ocrUnchangedTicks = 0;
      if (direct.jpeg) {
        ocrBusy = true;
        sendOcrJpeg(direct.jpeg, eng, force);
        return;
      }
    }

    // Fallback for cross-origin tainted <video>: captureVisibleTab
    const vr = video.getBoundingClientRect();
    ocrBusy = true;
    chrome.runtime.sendMessage({ type: "CAPTURE_VISIBLE_TAB" }, async (cap) => {
      if (!cap?.ok || !cap.dataUrl) {
        ocrBusy = false;
        return;
      }
      const cropped = await cropImageDataUrl(cap.dataUrl, vr, force);
      if (!cropped || (!force && (!cropped.jpeg || cropped.diff < 1.2)) || !cropped.jpeg) {
        ocrUnchangedTicks = Math.min(50, ocrUnchangedTicks + 1);
        ocrBusy = false;
        return;
      }
      ocrUnchangedTicks = 0;
      sendOcrJpeg(cropped.jpeg, eng, force);
    });
  }

  function syncOcrLoop() {
    if (state.mode === "ocr" && state.enabled && !state.ocrOnDemand) {
      if (!ocrTimer) {
        ocrPrevLuma = null;
        ocrTimer = setInterval(() => pollOcrOnce(false), 100);
        pollOcrOnce(false);
      }
    } else if (ocrTimer) {
      clearInterval(ocrTimer);
      ocrTimer = null;
      if (state.mode !== "ocr") ocrLines = [];
      ocrPrevLuma = null;
    }
  }

  function startCaptionObserver() {
    if (captionObserver) captionObserver.disconnect();
    captionObserver = new MutationObserver(() => handleLiveCaptionChange());
    const target = getMountContainer(getActiveVideo()) || document.body;
    captionObserver.observe(target, {
      childList: true,
      subtree: true,
      characterData: true,
    });
  }

  function tick() {
    const video = getActiveVideo();
    if (video && state.enabled) {
      const el = ensureOverlay(video);
      if (state.mode === "auto") {
        const raw = readYouTubeCaptionText();
        if (raw !== lastLiveRaw) handleLiveCaptionChange();
        if (raw) renderLines(el, liveTranslated ? [raw, liveTranslated] : [raw, "Đang dịch..."]);
        else renderLines(el, null);
      } else if (state.mode === "ocr") {
        const safeBottomPct = Math.max(2, Math.min(45, Math.round((1 - ocrRegion.y) * 100) + 2));
        el.style.bottom = `${safeBottomPct}%`;
        renderLines(el, ocrLines.length ? ocrLines : null);
      } else if (cues.length > 0) {
        const t = video.currentTime - state.offsetSec;
        const idx = findCueIndex(t);

        if (state.autoPause && !video.paused && lastCueIdx >= 0 && lastCueIdx !== pausedCueIdx) {
          const prev = cues[lastCueIdx];
          if (prev && t >= prev.end - 0.06 && idx !== lastCueIdx) {
            video.pause();
            pausedCueIdx = lastCueIdx;
            renderLines(el, prev.lines);
            rafId = requestAnimationFrame(tick);
            return;
          }
        }

        if (idx >= 0) {
          lastCueIdx = idx;
          renderLines(el, cues[idx].lines);
        } else {
          renderLines(el, null);
        }
      } else {
        renderLines(el, null);
      }
    } else {
      const el = document.getElementById(OVERLAY_ID);
      if (el) el.innerHTML = "";
      lastRenderKey = "";
    }
    rafId = requestAnimationFrame(tick);
  }

  function persistState() {
    chrome.storage.local.set({
      enabled: state.enabled,
      hideNativeCC: state.hideNativeCC,
      displayMode: state.displayMode,
      autoPause: state.autoPause,
      shortcutsEnabled: state.shortcutsEnabled,
      targetLang: state.targetLang,
      offsetSec: state.offsetSec,
      fontSize: state.fontSize,
      bgOpacity: state.bgOpacity,
      bottomPct: state.bottomPct,
    });
  }

  document.addEventListener("keydown", (e) => {
    if (!state.shortcutsEnabled) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const tag = (e.target?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select" || e.target?.isContentEditable) return;

    const k = e.key.toLowerCase();
    if (k === "q") {
      e.preventDefault();
      state.mode = "ocr";
      state.enabled = true;
      pollOcrOnce(true);
      return;
    }
    if (k === "h") {
      e.preventDefault();
      state.enabled = !state.enabled;
      lastRenderKey = "";
      persistState();
      syncHideNativeCC();
      return;
    }
    if (!state.enabled || cues.length === 0) return;
    if (k === "a") {
      e.preventDefault();
      stepCue(-1);
    } else if (k === "s") {
      e.preventDefault();
      replayCurrentCue();
    } else if (k === "d") {
      e.preventDefault();
      stepCue(1);
    } else if (k === "p") {
      e.preventDefault();
      state.displayMode = state.displayMode === "all" ? "bilingual" : "all";
      lastRenderKey = "";
      persistState();
      showToast(state.displayMode === "all" ? "Pinyin: Bật" : "Pinyin: Tắt");
    } else if (k === "q") {
      e.preventDefault();
      state.mode = "ocr";
      state.enabled = true;
      pollOcrOnce(true);
    } else if (k === "h") {
      e.preventDefault();
      state.enabled = !state.enabled;
      lastRenderKey = "";
      persistState();
      syncHideNativeCC();
    }
  });

  chrome.storage.local.get(
    [
      "enabled",
      "hideNativeCC",
      "displayMode",
      "autoPause",
      "shortcutsEnabled",
      "targetLang",
      "offsetSec",
      "fontSize",
      "bgOpacity",
      "bottomPct",
    ],
    (saved) => {
      state = { ...state, ...saved };
      syncHideNativeCC();
    }
  );

  function handleFullscreenChange() {
    lastRenderKey = "";
    const syncNow = () => {
      const video = getActiveVideo();
      if (video && state.enabled) {
        ensureOverlay(video);
        loadOcrRegion();
  syncOcrLoop();
  startCaptionObserver();
        syncHideNativeCC();
      }
    };
    syncNow();
    setTimeout(syncNow, 150);
    setTimeout(syncNow, 450);
  }
  document.addEventListener("fullscreenchange", handleFullscreenChange);
  document.addEventListener("webkitfullscreenchange", handleFullscreenChange);

  document.addEventListener("yt-navigate-finish", () => {
    lastLiveRaw = "";
    liveTranslated = "";
    lastRenderKey = "";
    lastCueIdx = -1;
    pausedCueIdx = -1;
    startCaptionObserver();
    syncHideNativeCC();
  });

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type === "GET_STATUS") {
      sendResponse({
        ...state,
        cueCount: cues.length,
        hasRawSrt: Boolean(rawSrtContent),
        pageUrl: window.location.href,
      });
      return true;
    }

    if (msg.type === "GET_RAW_SRT") {
      sendResponse({ ok: Boolean(rawSrtContent), fileName: state.fileName, content: rawSrtContent });
      return true;
    }

    if (msg.type === "LOAD_SRT") {
      rawSrtContent = msg.content || "";
      cues = parseSRT(rawSrtContent);
      state.fileName = msg.fileName || "subtitle.srt";
      state.mode = "srt";
      state.enabled = true;
      lastCueIdx = -1;
      pausedCueIdx = -1;
      lastRenderKey = "";
      syncHideNativeCC();
      sendResponse({ ok: true, cueCount: cues.length, fileName: state.fileName });
      return true;
    }

    if (msg.type === "CLEAR_SRT") {
      cues = [];
      rawSrtContent = "";
      state.fileName = "";
      lastCueIdx = -1;
      pausedCueIdx = -1;
      lastRenderKey = "";
      syncHideNativeCC();
      sendResponse({ ok: true });
      return true;
    }

    if (msg.type === "UPDATE_STATE") {
      state = { ...state, ...msg.payload };
      lastRenderKey = "";
      pausedCueIdx = -1;
      if (msg.payload?.targetLang) {
        lastLiveRaw = "";
        liveTranslated = "";
        handleLiveCaptionChange();
      }
      syncHideNativeCC();
      syncOcrLoop();
      persistState();
      sendResponse({ ok: true, state });
      return true;
    }

    if (msg.type === "TRIGGER_OCR_SHOT") {
      state.mode = "ocr";
      state.enabled = true;
      pollOcrOnce(true);
      sendResponse({ ok: true });
      return true;
    }

    if (msg.type === "OPEN_OCR_EDITOR") {
      openOcrEditor();
      sendResponse({ ok: true });
      return true;
    }
  });

  startCaptionObserver();
  syncHideNativeCC();
  if (!rafId) rafId = requestAnimationFrame(tick);
})();
