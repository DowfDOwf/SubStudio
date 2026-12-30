// Handles live CC translation (CORS-free) with parallel Google race + fast timeout
const translateCache = new Map();
const inFlight = new Map();
const MAX_CACHE = 2000;

async function fetchWithTimeout(url, timeoutMs = 2000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function tryGoogleClient(text, targetLang, sourceLang, client) {
  const url =
    `https://translate.googleapis.com/translate_a/single?client=${client}` +
    `&sl=${encodeURIComponent(sourceLang)}` +
    `&tl=${encodeURIComponent(targetLang)}` +
    `&dt=t&q=${encodeURIComponent(text)}`;
  const res = await fetchWithTimeout(url, 1200);
  if (!res.ok) throw new Error(`Google(${client}) HTTP ${res.status}`);
  const data = await res.json();
  if (Array.isArray(data?.[0])) {
    const out = data[0].map((item) => item?.[0] || "").join("").trim();
    if (out) return out;
  }
  throw new Error(`Google(${client}) empty`);
}

async function tryMyMemory(text, targetLang, sourceLang) {
  const sl = sourceLang === "auto" ? "autodetect" : sourceLang;
  const url =
    `https://api.mymemory.translated.net/get?q=${encodeURIComponent(text)}` +
    `&langpair=${encodeURIComponent(`${sl}|${targetLang}`)}`;
  const res = await fetchWithTimeout(url, 2500);
  if (!res.ok) throw new Error(`MyMemory HTTP ${res.status}`);
  const data = await res.json();
  const translated = (data?.responseData?.translatedText || "").trim();
  if (!translated || translated.toUpperCase().includes("MYMEMORY WARNING")) {
    throw new Error("MyMemory unavailable");
  }
  return translated;
}

async function translateText(text, targetLang = "vi", sourceLang = "auto") {
  const clean = (text || "").replace(/\s+/g, " ").trim();
  if (!clean) return "";
  const cacheKey = `${sourceLang}->${targetLang}|${clean}`;
  if (translateCache.has(cacheKey)) return translateCache.get(cacheKey);

  if (inFlight.has(cacheKey)) return inFlight.get(cacheKey);

  const task = (async () => {
    let translated = "";
    try {
      translated = await Promise.any([
        tryGoogleClient(clean, targetLang, sourceLang, "gtx"),
        tryGoogleClient(clean, targetLang, sourceLang, "dict-chrome-ex"),
      ]);
    } catch (_err) {
      translated = await tryMyMemory(clean, targetLang, sourceLang);
    }
    if (translateCache.size >= MAX_CACHE) {
      translateCache.delete(translateCache.keys().next().value);
    }
    translateCache.set(cacheKey, translated);
    return translated;
  })().finally(() => {
    inFlight.delete(cacheKey);
  });

  inFlight.set(cacheKey, task);
  return task;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "TRANSLATE") {
    translateText(msg.text, msg.targetLang || "vi", msg.sourceLang || "auto")
      .then((translated) => sendResponse({ ok: true, translated }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg?.type === "CAPTURE_VISIBLE_TAB") {
    const windowId = sender?.tab?.windowId ?? null;
    chrome.tabs.captureVisibleTab(windowId, { format: "jpeg", quality: 65 }, (dataUrl) => {
      if (chrome.runtime.lastError || !dataUrl) {
        sendResponse({ ok: false, error: chrome.runtime.lastError?.message || "Capture failed" });
      } else {
        sendResponse({ ok: true, dataUrl });
      }
    });
    return true;
  }

  if (msg?.type === "OCR_TRANSLATE") {
    fetch("http://127.0.0.1:8765/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload || {}),
    })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          sendResponse({ ok: false, status: res.status, error: data.error || `HTTP ${res.status}` });
        } else {
          sendResponse(data);
        }
      })
      .catch((err) => sendResponse({ ok: false, offline: true, error: String(err) }));
    return true;
  }

  if (msg?.type === "OCR_FRAME") {
    fetch("http://127.0.0.1:8765/ocr", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload || {}),
    })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          sendResponse({ ok: false, status: res.status, error: data.error || `HTTP ${res.status}` });
        } else {
          sendResponse(data);
        }
      })
      .catch((err) => sendResponse({ ok: false, offline: true, error: String(err) }));
    return true;
  }
});
