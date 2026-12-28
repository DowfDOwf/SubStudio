// Handles live CC translation (CORS-free) with automatic multi-endpoint fallback
const translateCache = new Map();
const MAX_CACHE = 1000;

async function tryGoogleGtx(text, targetLang, sourceLang, client) {
  const url =
    `https://translate.googleapis.com/translate_a/single?client=${client}` +
    `&sl=${encodeURIComponent(sourceLang)}` +
    `&tl=${encodeURIComponent(targetLang)}` +
    `&dt=t&q=${encodeURIComponent(text)}`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Google(${client}) HTTP ${res.status}`);
  const data = await res.json();
  if (Array.isArray(data?.[0])) {
    return data[0].map((item) => item?.[0] || "").join("").trim();
  }
  throw new Error(`Google(${client}) empty response`);
}

async function tryMyMemory(text, targetLang, sourceLang) {
  const sl = sourceLang === "auto" ? "autodetect" : sourceLang;
  const url =
    `https://api.mymemory.translated.net/get?q=${encodeURIComponent(text)}` +
    `&langpair=${encodeURIComponent(`${sl}|${targetLang}`)}`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`MyMemory HTTP ${res.status}`);
  const data = await res.json();
  const translated = (data?.responseData?.translatedText || "").trim();
  if (!translated || translated.toUpperCase().includes("MYMEMORY WARNING")) {
    throw new Error("MyMemory unavailable");
  }
  return translated;
}

async function translateText(text, targetLang = "vi", sourceLang = "auto") {
  const clean = (text || "").trim();
  if (!clean) return "";
  const cacheKey = `${sourceLang}->${targetLang}|${clean}`;
  if (translateCache.has(cacheKey)) return translateCache.get(cacheKey);

  let translated = "";
  let lastErr = null;
  const strategies = [
    () => tryGoogleGtx(clean, targetLang, sourceLang, "gtx"),
    () => tryGoogleGtx(clean, targetLang, sourceLang, "dict-chrome-ex"),
    () => tryMyMemory(clean, targetLang, sourceLang),
  ];

  for (const fn of strategies) {
    try {
      const out = await fn();
      if (out) {
        translated = out;
        break;
      }
    } catch (err) {
      lastErr = err;
    }
  }

  if (!translated) throw lastErr || new Error("All translators failed");

  if (translateCache.size >= MAX_CACHE) {
    translateCache.delete(translateCache.keys().next().value);
  }
  translateCache.set(cacheKey, translated);
  return translated;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "TRANSLATE") {
    translateText(msg.text, msg.targetLang || "vi", msg.sourceLang || "auto")
      .then((translated) => sendResponse({ ok: true, translated }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
});
