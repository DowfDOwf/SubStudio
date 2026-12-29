const SERVER_URL = "http://127.0.0.1:8765";

const serverDot = document.getElementById("serverDot");
const serverText = document.getElementById("serverText");
const statusText = document.getElementById("statusText");
const progressWrap = document.getElementById("progressWrap");
const progressBar = document.getElementById("progressBar");

const tabAi = document.getElementById("tabAi");
const tabAuto = document.getElementById("tabAuto");
const tabOcr = document.getElementById("tabOcr");
const tabSrt = document.getElementById("tabSrt");
const tabVocab = document.getElementById("tabVocab");
const panelAi = document.getElementById("panelAi");
const panelAuto = document.getElementById("panelAuto");
const panelOcr = document.getElementById("panelOcr");
const panelSrt = document.getElementById("panelSrt");
const panelVocab = document.getElementById("panelVocab");

const whisperModelSelect = document.getElementById("whisperModel");
const sourceLangSelect = document.getElementById("sourceLang");
const targetLangSelect = document.getElementById("targetLang");
const addPinyinCheck = document.getElementById("addPinyinCheck");
const generateBtn = document.getElementById("generateBtn");
const downloadBtn = document.getElementById("downloadBtn");

const srtFileInput = document.getElementById("srtFile");
const clearBtn = document.getElementById("clearBtn");
const offsetVal = document.getElementById("offsetVal");
const offsetMinus = document.getElementById("offsetMinus");
const offsetPlus = document.getElementById("offsetPlus");
const offsetReset = document.getElementById("offsetReset");

const vocabCountEl = document.getElementById("vocabCount");
const vocabListEl = document.getElementById("vocabList");
const exportVocabBtn = document.getElementById("exportVocabBtn");
const clearVocabBtn = document.getElementById("clearVocabBtn");

const hideNativeCCCheck = document.getElementById("hideNativeCC");
const ocrStatusHint = document.getElementById("ocrStatusHint");
const ocrToggleBtn = document.getElementById("ocrToggleBtn");
const ocrEditRegionBtn = document.getElementById("ocrEditRegionBtn");
const ocrEngineSelect = document.getElementById("ocrEngineSelect");
const ocrOnDemandCheck = document.getElementById("ocrOnDemandCheck");
const ocrShotBtn = document.getElementById("ocrShotBtn");
const toggleBtn = document.getElementById("toggleBtn");
const displayModeBtn = document.getElementById("displayModeBtn");
const autoPauseBtn = document.getElementById("autoPauseBtn");
const fontSizeInput = document.getElementById("fontSize");
const fontSizeVal = document.getElementById("fontSizeVal");
const bgOpacityInput = document.getElementById("bgOpacity");
const bgOpacityVal = document.getElementById("bgOpacityVal");
const bottomPctInput = document.getElementById("bottomPct");
const bottomPctVal = document.getElementById("bottomPctVal");

const DISPLAY_MODES = ["all", "bilingual", "vi_only", "zh_only"];
const DISPLAY_LABELS = {
  all: "Hán–Pinyin–Việt",
  bilingual: "Song ngữ",
  vi_only: "Chỉ bản dịch",
  zh_only: "Chỉ chữ gốc",
};

let serverOnline = false;
let serverOcrReady = false;
let serverWinOcrReady = false;
let serverGeminiReady = false;
let pollTimer = null;
let currentPageUrl = "";

let currentState = {
  mode: "srt",
  enabled: true,
  hideNativeCC: true,
  displayMode: "all",
  autoPause: false,
  targetLang: "vi",
  offsetSec: 0,
  fontSize: 22,
  bgOpacity: 0.78,
  bottomPct: 12,
  fileName: "",
  cueCount: 0,
  hasRawSrt: false,
};

function sendToActiveTab(message) {
  return new Promise((resolve) => {
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      if (!tabs[0]?.id) return resolve(null);
      if (tabs[0].url) currentPageUrl = tabs[0].url;
      chrome.tabs.sendMessage(tabs[0].id, message, (res) => {
        if (chrome.runtime.lastError) return resolve(null);
        resolve(res);
      });
    });
  });
}

function setProgress(pct, msg) {
  statusText.textContent = msg;
  if (pct === null) {
    progressWrap.style.display = "none";
  } else {
    progressWrap.style.display = "block";
    progressBar.style.width = `${Math.max(0, Math.min(100, pct))}%`;
  }
}

function switchTab(name) {
  tabAi.classList.toggle("active", name === "ai");
  tabAuto.classList.toggle("active", name === "auto");
  tabOcr.classList.toggle("active", name === "ocr");
  tabSrt.classList.toggle("active", name === "srt");
  tabVocab.classList.toggle("active", name === "vocab");
  panelAi.classList.toggle("active", name === "ai");
  panelAuto.classList.toggle("active", name === "auto");
  panelOcr.classList.toggle("active", name === "ocr");
  panelSrt.classList.toggle("active", name === "srt");
  panelVocab.classList.toggle("active", name === "vocab");

  if (name === "auto") pushState({ mode: "auto" });
  else if (name === "ocr") updateOcrUI();
  else if (name === "srt" || (name === "ai" && currentState.cueCount > 0)) pushState({ mode: "srt" });
  else if (name === "vocab") loadVocab();
}

function updateUI() {
  targetLangSelect.value = currentState.targetLang;
  hideNativeCCCheck.checked = currentState.hideNativeCC;

  toggleBtn.textContent = currentState.enabled ? "Đang Bật" : "Đang Tắt";
  toggleBtn.classList.toggle("on", currentState.enabled);

  displayModeBtn.textContent = DISPLAY_LABELS[currentState.displayMode] || "Song ngữ";

  autoPauseBtn.textContent = currentState.autoPause ? "Auto-Pause: Bật" : "Auto-Pause";
  autoPauseBtn.classList.toggle("on", currentState.autoPause);

  downloadBtn.disabled = !currentState.hasRawSrt;

  offsetVal.textContent = `${currentState.offsetSec >= 0 ? "+" : ""}${currentState.offsetSec.toFixed(1)}s`;
  fontSizeInput.value = currentState.fontSize;
  fontSizeVal.textContent = `${currentState.fontSize}px`;
  bgOpacityInput.value = Math.round(currentState.bgOpacity * 100);
  bgOpacityVal.textContent = `${Math.round(currentState.bgOpacity * 100)}%`;
  bottomPctInput.value = currentState.bottomPct;
  bottomPctVal.textContent = `${currentState.bottomPct}%`;

  if (!pollTimer) {
    if (currentState.mode === "auto") {
      setProgress(null, "Đang bật Auto Dịch từ CC YouTube.");
    } else if (currentState.cueCount > 0) {
      setProgress(null, `Đang phát: ${currentState.fileName} (${currentState.cueCount} câu)`);
    } else {
      setProgress(null, "Chưa có phụ đề. Bấm 'Tạo phụ đề AI' hoặc chọn file .SRT.");
    }
  }
}

function loadVocab() {
  chrome.storage.local.get(["vocabList"], (saved) => {
    const list = Array.isArray(saved.vocabList) ? saved.vocabList : [];
    vocabCountEl.textContent = String(list.length);
    exportVocabBtn.disabled = list.length === 0;
    clearVocabBtn.disabled = list.length === 0;

    if (list.length === 0) {
      vocabListEl.innerHTML =
        '<div class="hint">Rê chuột vào phụ đề đang phát rồi bấm <b>★ Lưu</b> để lưu câu cần học.</div>';
      return;
    }

    vocabListEl.innerHTML = "";
    list.forEach((item) => {
      const card = document.createElement("div");
      card.className = "vocab-item";

      const zh = document.createElement("div");
      zh.className = "vocab-zh";
      zh.textContent = item.zh || "";
      card.appendChild(zh);

      if (item.py) {
        const py = document.createElement("div");
        py.className = "vocab-py";
        py.textContent = item.py;
        card.appendChild(py);
      }

      if (item.vi) {
        const vi = document.createElement("div");
        vi.className = "vocab-vi";
        vi.textContent = item.vi;
        card.appendChild(vi);
      }

      const del = document.createElement("button");
      del.className = "vocab-del";
      del.textContent = "×";
      del.title = "Xóa câu này";
      del.addEventListener("click", () => {
        const next = list.filter((x) => x.id !== item.id);
        chrome.storage.local.set({ vocabList: next }, loadVocab);
      });
      card.appendChild(del);

      vocabListEl.appendChild(card);
    });
  });
}

function escapeCsv(val) {
  const s = String(val || "").replace(/"/g, '""');
  return `"${s}"`;
}

exportVocabBtn.addEventListener("click", () => {
  chrome.storage.local.get(["vocabList"], (saved) => {
    const list = Array.isArray(saved.vocabList) ? saved.vocabList : [];
    if (list.length === 0) return;
    const rows = [["Chữ Hán", "Pinyin", "Nghĩa tiếng Việt", "Nguồn", "Link"]];
    list.forEach((item) => {
      rows.push([item.zh, item.py, item.vi, item.title, item.url]);
    });
    const csv = "\uFEFF" + rows.map((r) => r.map(escapeCsv).join(",")).join("\r\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "SubStudio-Vocab-Anki.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
});

clearVocabBtn.addEventListener("click", () => {
  chrome.storage.local.set({ vocabList: [] }, loadVocab);
});

async function checkServer() {
  try {
    const res = await fetch(`${SERVER_URL}/health`, { method: "GET" });
    if (res.ok) {
      const data = await res.json();
      serverOnline = true;
      serverOcrReady = Boolean(data.ocr_ready);
      serverWinOcrReady = Boolean(data.winocr_ready);
      serverGeminiReady = Boolean(data.gemini_ready);
      serverDot.classList.add("ok");
      const dev = (data.device || "cpu").toUpperCase();
      serverText.textContent = `App SubStudio sẵn sàng (${dev})`;
      generateBtn.disabled = Boolean(pollTimer);
      updateOcrUI();
      return;
    }
  } catch (_e) {}
  serverOnline = false;
  serverOcrReady = false;
  serverGeminiReady = false;
  serverDot.classList.remove("ok");
  updateOcrUI();
  serverText.textContent = "Chưa mở app SubStudio trên máy tính";
  generateBtn.disabled = true;
}

async function pushState(patch) {
  currentState = { ...currentState, ...patch };
  updateUI();
  await sendToActiveTab({ type: "UPDATE_STATE", payload: patch });
}

function pollJob(jobId) {
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      const res = await fetch(`${SERVER_URL}/status/${jobId}`);
      if (res.status === 404) {
        // Stale jobId from a previous app session -> clear lock immediately
        clearInterval(pollTimer);
        pollTimer = null;
        chrome.storage.local.remove(["activeJobId"]);
        generateBtn.disabled = !serverOnline;
        setProgress(null, "Sẵn sàng.");
        return;
      }
      if (!res.ok) return;
      const data = await res.json();
      setProgress(data.progress ?? 0, data.message || "Đang xử lý...");

      if (data.state === "done" && data.srt) {
        clearInterval(pollTimer);
        pollTimer = null;
        generateBtn.disabled = !serverOnline;
        const loadRes = await sendToActiveTab({
          type: "LOAD_SRT",
          fileName: data.file_name || "ai_subtitle.srt",
          content: data.srt,
        });
        if (loadRes?.ok) {
          currentState.mode = "srt";
          currentState.fileName = loadRes.fileName;
          currentState.cueCount = loadRes.cueCount;
          currentState.hasRawSrt = true;
          currentState.enabled = true;
          chrome.storage.local.remove(["activeJobId"]);
          updateUI();
          setProgress(100, `Hoàn tất: ${loadRes.fileName} (${loadRes.cueCount} câu)`);
        }
      } else if (data.state === "error") {
        clearInterval(pollTimer);
        pollTimer = null;
        generateBtn.disabled = !serverOnline;
        chrome.storage.local.remove(["activeJobId"]);
        setProgress(null, `Lỗi: ${data.message || "Không xác định"}`);
      }
    } catch (_e) {}
  }, 1500);
}

generateBtn.addEventListener("click", async () => {
  if (!serverOnline) return checkServer();
  if (!currentPageUrl || !currentPageUrl.startsWith("http")) {
    return setProgress(null, "Hãy mở trang video hợp lệ rồi thử lại.");
  }
  generateBtn.disabled = true;
  setProgress(5, "Đang gửi link video tới SubStudio...");
  try {
    const res = await fetch(`${SERVER_URL}/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: currentPageUrl,
        model: whisperModelSelect.value,
        source_lang: sourceLangSelect.value,
        target_lang: targetLangSelect.value,
        bilingual: true,
        add_pinyin: addPinyinCheck.checked,
      }),
    });
    const data = await res.json();
    if (!res.ok || !data.job_id) {
      throw new Error(data.error || "Không khởi tạo được job");
    }
    chrome.storage.local.set({ activeJobId: data.job_id });
    pollJob(data.job_id);
  } catch (err) {
    generateBtn.disabled = false;
    setProgress(null, `Lỗi: ${err.message}`);
  }
});

downloadBtn.addEventListener("click", async () => {
  const res = await sendToActiveTab({ type: "GET_RAW_SRT" });
  if (!res?.ok || !res.content) return;
  const blob = new Blob([res.content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = res.fileName || "subtitle.srt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

tabAi.addEventListener("click", () => switchTab("ai"));
tabAuto.addEventListener("click", () => switchTab("auto"));
tabOcr.addEventListener("click", () => switchTab("ocr"));
tabSrt.addEventListener("click", () => switchTab("srt"));
tabVocab.addEventListener("click", () => switchTab("vocab"));

targetLangSelect.addEventListener("change", () =>
  pushState({ targetLang: targetLangSelect.value })
);
hideNativeCCCheck.addEventListener("change", () =>
  pushState({ hideNativeCC: hideNativeCCCheck.checked })
);
addPinyinCheck.addEventListener("change", () => {
  chrome.storage.local.set({ addPinyinPref: addPinyinCheck.checked });
});

srtFileInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const content = await file.text();
  const res = await sendToActiveTab({
    type: "LOAD_SRT",
    fileName: file.name,
    content,
  });
  if (res?.ok) {
    currentState.mode = "srt";
    currentState.fileName = res.fileName;
    currentState.cueCount = res.cueCount;
    currentState.hasRawSrt = true;
    currentState.enabled = true;
    updateUI();
  }
});

clearBtn.addEventListener("click", async () => {
  await sendToActiveTab({ type: "CLEAR_SRT" });
  currentState.fileName = "";
  currentState.cueCount = 0;
  currentState.hasRawSrt = false;
  srtFileInput.value = "";
  updateUI();
});

toggleBtn.addEventListener("click", () =>
  pushState({ enabled: !currentState.enabled })
);
displayModeBtn.addEventListener("click", () => {
  const idx = DISPLAY_MODES.indexOf(currentState.displayMode);
  const next = DISPLAY_MODES[(idx + 1) % DISPLAY_MODES.length];
  pushState({ displayMode: next });
});
autoPauseBtn.addEventListener("click", () =>
  pushState({ autoPause: !currentState.autoPause })
);

offsetMinus.addEventListener("click", () =>
  pushState({ offsetSec: Math.round((currentState.offsetSec - 0.5) * 10) / 10 })
);
offsetPlus.addEventListener("click", () =>
  pushState({ offsetSec: Math.round((currentState.offsetSec + 0.5) * 10) / 10 })
);
offsetReset.addEventListener("click", () => pushState({ offsetSec: 0 }));

fontSizeInput.addEventListener("input", () =>
  pushState({ fontSize: parseInt(fontSizeInput.value, 10) })
);
bgOpacityInput.addEventListener("input", () =>
  pushState({ bgOpacity: parseInt(bgOpacityInput.value, 10) / 100 })
);
bottomPctInput.addEventListener("input", () =>
  pushState({ bottomPct: parseInt(bottomPctInput.value, 10) })
);

async function init() {
  chrome.storage.local.get(["addPinyinPref"], (saved) => {
    if (typeof saved.addPinyinPref === "boolean") {
      addPinyinCheck.checked = saved.addPinyinPref;
    }
  });
  loadVocab();
  const res = await sendToActiveTab({ type: "GET_STATUS" });
  if (res) {
    currentState = { ...currentState, ...res };
    if (res.pageUrl) currentPageUrl = res.pageUrl;
    if (res.mode === "auto") switchTab("auto");
    else if (res.mode === "ocr") switchTab("ocr");
    updateUI();
  }
  await checkServer();
  chrome.storage.local.get(["activeJobId"], (saved) => {
    if (saved.activeJobId && serverOnline) {
      fetch(`${SERVER_URL}/status/${saved.activeJobId}`)
        .then((r) => {
          if (r.ok) {
            generateBtn.disabled = true;
            pollJob(saved.activeJobId);
          } else {
            chrome.storage.local.remove(["activeJobId"]);
            generateBtn.disabled = !serverOnline;
          }
        })
        .catch(() => {
          chrome.storage.local.remove(["activeJobId"]);
          generateBtn.disabled = !serverOnline;
        });
    }
  });
}

init();

function updateOcrUI() {
  if (!ocrToggleBtn || !ocrStatusHint) return;
  const eng = currentState.ocrEngine || "winocr";
  const onDemand = Boolean(currentState.ocrOnDemand);
  if (ocrEngineSelect) ocrEngineSelect.value = eng;
  if (ocrOnDemandCheck) ocrOnDemandCheck.checked = onDemand;

  const isOcrActive = currentState.mode === "ocr" && currentState.enabled;
  if (!serverOnline) {
    ocrStatusHint.innerHTML = 'Hãy mở <b>app SubStudio</b> trên máy tính để bật quét sub cứng.';
    ocrToggleBtn.textContent = "Chưa mở App";
    ocrToggleBtn.disabled = true;
    if (ocrShotBtn) ocrShotBtn.disabled = true;
    return;
  }
  if (eng === "gemini" && !serverGeminiReady) {
    ocrStatusHint.innerHTML = 'Chưa có <b>Gemini API Key</b> trong Cài đặt app SubStudio.';
    ocrToggleBtn.textContent = "Thiếu API Key";
    ocrToggleBtn.disabled = true;
    if (ocrShotBtn) ocrShotBtn.disabled = true;
    return;
  }
  if (eng !== "gemini" && !serverOcrReady) {
    ocrStatusHint.innerHTML = 'Cần cập nhật <b>app SubStudio lên v1.5.5</b> để dùng RapidOCR offline.';
    ocrToggleBtn.textContent = "Cần bản v1.5.5";
    ocrToggleBtn.disabled = true;
    if (ocrShotBtn) ocrShotBtn.disabled = true;
    return;
  }
  ocrToggleBtn.disabled = false;
  if (ocrShotBtn) ocrShotBtn.disabled = false;
  if (isOcrActive) {
    const label = eng === "gemini" ? "Gemini Vision (0% CPU)" : (eng === "winocr" ? (serverWinOcrReady ? "Windows OCR (siêu nhanh)" : "RapidOCR dự phòng") : (eng === "lite" ? "RapidOCR cân bằng" : "RapidOCR chuẩn xác"));
    ocrStatusHint.innerHTML = onDemand
      ? `Chế độ <b>${label}</b> đang chờ — bấm phím <b>Q</b> để dịch câu hiện tại (0% CPU nền).`
      : `Đang quét bằng <b>${label}</b>. Nếu lệch khung, bấm <b>Chỉnh vùng quét</b>.`;
    ocrToggleBtn.textContent = "Dừng quét";
    ocrToggleBtn.className = "danger";
  } else {
    ocrStatusHint.innerHTML = onDemand
      ? 'Đang bật chế độ <b>chỉ dịch khi bấm Q</b> — xem mượt 0% CPU.'
      : 'Sẵn sàng quét sub cứng. Khung mặc định đã đặt sẵn — bấm là chạy!';
    ocrToggleBtn.textContent = "Bắt đầu quét";
    ocrToggleBtn.className = "primary";
  }
}

ocrEngineSelect?.addEventListener("change", async () => {
  await pushState({ ocrEngine: ocrEngineSelect.value });
  updateOcrUI();
});

ocrOnDemandCheck?.addEventListener("change", async () => {
  await pushState({ ocrOnDemand: ocrOnDemandCheck.checked });
  updateOcrUI();
});

ocrToggleBtn?.addEventListener("click", async () => {
  const nextOn = !(currentState.mode === "ocr" && currentState.enabled);
  if (nextOn) {
    await pushState({
      mode: "ocr",
      enabled: true,
      ocrEngine: ocrEngineSelect?.value || "winocr",
      ocrOnDemand: Boolean(ocrOnDemandCheck?.checked),
    });
    setProgress(null, "Đã bật chế độ Quét Sub Cứng (OCR).");
  } else {
    await pushState({ mode: "auto" });
    setProgress(null, "Đã dừng Quét Sub Cứng.");
  }
  updateOcrUI();
});

ocrShotBtn?.addEventListener("click", async () => {
  await pushState({
    mode: "ocr",
    enabled: true,
    ocrEngine: ocrEngineSelect?.value || "winocr",
  });
  await sendToActiveTab({ type: "TRIGGER_OCR_SHOT" });
  window.close();
});

ocrEditRegionBtn?.addEventListener("click", async () => {
  await sendToActiveTab({ type: "OPEN_OCR_EDITOR" });
  window.close();
});
