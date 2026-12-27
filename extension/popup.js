const SERVER_URL = "http://127.0.0.1:8765";

const serverDot = document.getElementById("serverDot");
const serverText = document.getElementById("serverText");
const statusText = document.getElementById("statusText");
const progressWrap = document.getElementById("progressWrap");
const progressBar = document.getElementById("progressBar");

const tabAi = document.getElementById("tabAi");
const tabAuto = document.getElementById("tabAuto");
const tabSrt = document.getElementById("tabSrt");
const panelAi = document.getElementById("panelAi");
const panelAuto = document.getElementById("panelAuto");
const panelSrt = document.getElementById("panelSrt");

const whisperModelSelect = document.getElementById("whisperModel");
const sourceLangSelect = document.getElementById("sourceLang");
const targetLangSelect = document.getElementById("targetLang");
const generateBtn = document.getElementById("generateBtn");
const downloadBtn = document.getElementById("downloadBtn");

const srtFileInput = document.getElementById("srtFile");
const clearBtn = document.getElementById("clearBtn");
const offsetVal = document.getElementById("offsetVal");
const offsetMinus = document.getElementById("offsetMinus");
const offsetPlus = document.getElementById("offsetPlus");
const offsetReset = document.getElementById("offsetReset");

const hideNativeCCCheck = document.getElementById("hideNativeCC");
const toggleBtn = document.getElementById("toggleBtn");
const displayModeBtn = document.getElementById("displayModeBtn");
const fontSizeInput = document.getElementById("fontSize");
const fontSizeVal = document.getElementById("fontSizeVal");
const bgOpacityInput = document.getElementById("bgOpacity");
const bgOpacityVal = document.getElementById("bgOpacityVal");
const bottomPctInput = document.getElementById("bottomPct");
const bottomPctVal = document.getElementById("bottomPctVal");

let activeTabUI = "ai";
let serverOnline = false;
let pollTimer = null;
let currentPageUrl = "";

let currentState = {
  mode: "srt",
  enabled: true,
  hideNativeCC: true,
  displayMode: "bilingual",
  targetLang: "vi",
  offsetSec: 0,
  fontSize: 22,
  bgOpacity: 0.72,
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
  activeTabUI = name;
  tabAi.classList.toggle("active", name === "ai");
  tabAuto.classList.toggle("active", name === "auto");
  tabSrt.classList.toggle("active", name === "srt");
  panelAi.classList.toggle("active", name === "ai");
  panelAuto.classList.toggle("active", name === "auto");
  panelSrt.classList.toggle("active", name === "srt");
  if (name === "auto") pushState({ mode: "auto" });
  else if (name === "srt" || currentState.cueCount > 0) pushState({ mode: "srt" });
}

function updateUI() {
  targetLangSelect.value = currentState.targetLang;
  hideNativeCCCheck.checked = currentState.hideNativeCC;
  toggleBtn.textContent = currentState.enabled ? "Đang Bật" : "Đang Tắt";
  displayModeBtn.textContent =
    currentState.displayMode === "bilingual" ? "Song ngữ" : "Chỉ bản dịch";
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
      setProgress(null, "Đang bật chế độ Auto Dịch từ CC YouTube.");
    } else if (currentState.cueCount > 0) {
      setProgress(null, `Đang phát: ${currentState.fileName} (${currentState.cueCount} câu, trễ 0ms)`);
    } else {
      setProgress(null, "Chưa có phụ đề. Bấm 'Tạo SRT & Tự nạp' hoặc chọn file .SRT.");
    }
  }
}

async function checkServer() {
  try {
    const res = await fetch(`${SERVER_URL}/health`, { method: "GET" });
    if (res.ok) {
      const data = await res.json();
      serverOnline = true;
      serverDot.classList.add("ok");
      serverText.textContent = `Server sẵn sàng (${(data.device || "cpu").toUpperCase()})`;
      generateBtn.disabled = Boolean(pollTimer);
      return;
    }
  } catch (_e) {}
  serverOnline = false;
  serverDot.classList.remove("ok");
  serverText.textContent = "Chưa bật server Python (chạy start_server.bat)";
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
          setProgress(100, `Hoàn tất & đã tự nạp: ${loadRes.fileName} (${loadRes.cueCount} câu)`);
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
  setProgress(5, "Đang gửi link video tới server Python...");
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
tabSrt.addEventListener("click", () => switchTab("srt"));

targetLangSelect.addEventListener("change", () =>
  pushState({ targetLang: targetLangSelect.value })
);
hideNativeCCCheck.addEventListener("change", () =>
  pushState({ hideNativeCC: hideNativeCCCheck.checked })
);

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
displayModeBtn.addEventListener("click", () =>
  pushState({
    displayMode: currentState.displayMode === "bilingual" ? "vi_only" : "bilingual",
  })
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
  const res = await sendToActiveTab({ type: "GET_STATUS" });
  if (res) {
    currentState = { ...currentState, ...res };
    if (res.pageUrl) currentPageUrl = res.pageUrl;
    if (res.mode === "auto") switchTab("auto");
    updateUI();
  }
  await checkServer();
  chrome.storage.local.get(["activeJobId"], (saved) => {
    if (saved.activeJobId && serverOnline) {
      generateBtn.disabled = true;
      pollJob(saved.activeJobId);
    }
  });
}

init();
