// Handles live CC translation (CORS-free)
const translateCache = new Map();
const MAX_CACHE = 800;

async function translateText(text, targetLang = "vi", sourceLang = "auto") {
  const clean = (text || "").trim();
  if (!clean) return "";
  const cacheKey = `${sourceLang}->${targetLang}|${clean}`;
  if (translateCache.has(cacheKey)) return translateCache.get(cacheKey);

  const url =
    `https://translate.googleapis.com/translate_a/single?client=gtx` +
    `&sl=${encodeURIComponent(sourceLang)}` +
    `&tl=${encodeURIComponent(targetLang)}` +
    `&dt=t&q=${encodeURIComponent(clean)}`;

  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  const translated = Array.isArray(data?.[0])
    ? data[0].map((item) => item?.[0] || "").join("").trim()
    : "";

  if (translated) {
    if (translateCache.size >= MAX_CACHE) {
      translateCache.delete(translateCache.keys().next().value);
    }
    translateCache.set(cacheKey, translated);
  }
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
