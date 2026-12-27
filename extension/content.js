(() => {
  if (window.__LOCAL_SRT_OVERLAY_V3__) return;
  window.__LOCAL_SRT_OVERLAY_V3__ = true;

  const OVERLAY_ID = "local-srt-overlay-container";
  const HIDE_STYLE_ID = "local-srt-hide-yt-cc-style";

  let cues = [];
  let rawSrtContent = "";
  let state = {
    mode: "srt",            // "ai" | "auto" | "srt"
    enabled: true,
    hideNativeCC: true,
    displayMode: "bilingual",
    targetLang: "vi",
    offsetSec: 0,
    fontSize: 22,
    bgOpacity: 0.72,
    bottomPct: 12,
    fileName: "",
  };

  let lastRenderKey = "";
  let rafId = null;

  let captionObserver = null;
  let lastLiveRaw = "";
  let liveTranslated = "";
  let liveDebounceTimer = null;
  let pendingReqId = 0;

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

  function getMountContainer(video) {
    if (document.fullscreenElement) return document.fullscreenElement;
    const ytPlayer = document.getElementById("movie_player");
    if (ytPlayer) return ytPlayer;
    return video?.parentElement || document.body;
  }

  function ensureOverlay(video) {
    let el = document.getElementById(OVERLAY_ID);
    const mount = getMountContainer(video);
    if (!el) {
      el = document.createElement("div");
      el.id = OVERLAY_ID;
      el.style.cssText = [
        "position: absolute",
        "left: 50%",
        "transform: translateX(-50%)",
        "max-width: 86%",
        "text-align: center",
        "z-index: 2147483647",
        "pointer-events: none",
        "line-height: 1.4",
        "font-family: 'Microsoft YaHei', 'Noto Sans CJK SC', 'PingFang SC', 'Segoe UI', Arial, sans-serif",
        "font-weight: 600",
        "text-shadow: 0 2px 4px rgba(0,0,0,0.92)",
      ].join(";");
    }
    if (mount !== document.body) {
      if (getComputedStyle(mount).position === "static") mount.style.position = "relative";
      el.style.position = "absolute";
    } else {
      el.style.position = "fixed";
    }
    if (el.parentElement !== mount) mount.appendChild(el);
    el.style.bottom = `${state.bottomPct}%`;
    return el;
  }

  function syncHideNativeCC() {
    let styleEl = document.getElementById(HIDE_STYLE_ID);
    const shouldHide =
      state.enabled &&
      state.hideNativeCC &&
      (state.mode === "auto" || cues.length > 0);
    if (shouldHide) {
      if (!styleEl) {
        styleEl = document.createElement("style");
        styleEl.id = HIDE_STYLE_ID;
        styleEl.textContent = `
          .ytp-caption-window-container {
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

  function renderLines(el, lines) {
    if (!state.enabled || !lines || lines.length === 0) {
      if (lastRenderKey !== "") {
        el.innerHTML = "";
        lastRenderKey = "";
      }
      return;
    }

    const filtered =
      state.displayMode === "vi_only" && lines.length >= 2
        ? [lines[lines.length - 1]]
        : lines;

    const key =
      filtered.join("\n") +
      `|${state.bgOpacity}|${state.fontSize}|${state.displayMode}`;
    if (key === lastRenderKey) return;
    lastRenderKey = key;

    const box = document.createElement("div");
    box.style.cssText = [
      "display: inline-block",
      `background: rgba(0, 0, 0, ${state.bgOpacity})`,
      "padding: 5px 14px",
      "border-radius: 6px",
    ].join(";");

    filtered.forEach((line, idx) => {
      const div = document.createElement("div");
      div.textContent = line;
      if (filtered.length >= 2) {
        if (idx === 0) {
          div.style.color = "#ffffff";
          div.style.fontSize = `${Math.max(12, Math.round(state.fontSize * 0.88))}px`;
        } else {
          div.style.color = "#ffe066";
          div.style.fontSize = `${state.fontSize}px`;
          div.style.marginTop = "2px";
        }
      } else {
        div.style.color = state.displayMode === "vi_only" ? "#ffe066" : "#ffffff";
        div.style.fontSize = `${state.fontSize}px`;
      }
      box.appendChild(div);
    });

    el.innerHTML = "";
    el.appendChild(box);
  }

  function findCue(t) {
    let lo = 0;
    let hi = cues.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const c = cues[mid];
      if (t < c.start) hi = mid - 1;
      else if (t > c.end) lo = mid + 1;
      else return c;
    }
    return null;
  }

  function readYouTubeCaptionText() {
    const container = document.querySelector(".ytp-caption-window-container");
    if (!container) return "";
    const segments = container.querySelectorAll(".ytp-caption-segment");
    if (!segments || segments.length === 0) return "";
    return Array.from(segments)
      .map((s) => s.textContent.replace(/\s+/g, " ").trim())
      .filter(Boolean)
      .join(" ")
      .trim();
  }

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

    clearTimeout(liveDebounceTimer);
    liveDebounceTimer = setTimeout(() => {
      const reqId = ++pendingReqId;
      chrome.runtime.sendMessage(
        {
          type: "TRANSLATE",
          text: raw,
          targetLang: state.targetLang || "vi",
          sourceLang: "auto",
        },
        (res) => {
          if (reqId !== pendingReqId || chrome.runtime.lastError) return;
          if (res?.ok && res.translated) liveTranslated = res.translated;
        }
      );
    }, 80);
  }

  function startCaptionObserver() {
    if (captionObserver) captionObserver.disconnect();
    captionObserver = new MutationObserver(() => handleLiveCaptionChange());
    const target = document.getElementById("movie_player") || document.body;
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
        if (raw) renderLines(el, liveTranslated ? [raw, liveTranslated] : [raw]);
        else renderLines(el, null);
      } else if (cues.length > 0) {
        const cue = findCue(video.currentTime - state.offsetSec);
        renderLines(el, cue ? cue.lines : null);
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
      targetLang: state.targetLang,
      offsetSec: state.offsetSec,
      fontSize: state.fontSize,
      bgOpacity: state.bgOpacity,
      bottomPct: state.bottomPct,
    });
  }

  chrome.storage.local.get(
    [
      "enabled",
      "hideNativeCC",
      "displayMode",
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

  document.addEventListener("fullscreenchange", () => {
    const video = getActiveVideo();
    if (video && state.enabled) ensureOverlay(video);
  });

  document.addEventListener("yt-navigate-finish", () => {
    lastLiveRaw = "";
    liveTranslated = "";
    lastRenderKey = "";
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
      lastRenderKey = "";
      syncHideNativeCC();
      sendResponse({ ok: true, cueCount: cues.length, fileName: state.fileName });
      return true;
    }

    if (msg.type === "CLEAR_SRT") {
      cues = [];
      rawSrtContent = "";
      state.fileName = "";
      lastRenderKey = "";
      syncHideNativeCC();
      sendResponse({ ok: true });
      return true;
    }

    if (msg.type === "UPDATE_STATE") {
      state = { ...state, ...msg.payload };
      lastRenderKey = "";
      if (msg.payload?.targetLang) {
        lastLiveRaw = "";
        liveTranslated = "";
        handleLiveCaptionChange();
      }
      syncHideNativeCC();
      persistState();
      sendResponse({ ok: true, state });
      return true;
    }
  });

  startCaptionObserver();
  syncHideNativeCC();
  if (!rafId) rafId = requestAnimationFrame(tick);
})();
