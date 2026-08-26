const elements = {
  previewDot: document.querySelector("#previewDot"),
  previewStatus: document.querySelector("#previewStatus"),
  voiceDot: document.querySelector("#voiceDot"),
  voiceStatus: document.querySelector("#voiceStatus"),
  lipDot: document.querySelector("#lipDot"),
  lipStatus: document.querySelector("#lipStatus"),
  motionDot: document.querySelector("#motionDot"),
  motionStatus: document.querySelector("#motionStatus"),
  proDot: document.querySelector("#proDot"),
  proStatus: document.querySelector("#proStatus"),
  gpuDot: document.querySelector("#gpuDot"),
  gpuStatus: document.querySelector("#gpuStatus"),
  referenceVideo: document.querySelector("#referenceVideo"),
  chooseVideoButton: document.querySelector("#chooseVideoButton"),
  referenceStart: document.querySelector("#referenceStart"),
  referenceDuration: document.querySelector("#referenceDuration"),
  referencePreview: document.querySelector("#referencePreview"),
  referenceText: document.querySelector("#referenceText"),
  scriptText: document.querySelector("#scriptText"),
  wordCount: document.querySelector("#wordCount"),
  durationHint: document.querySelector("#durationHint"),
  targetDuration: document.querySelector("#targetDuration"),
  durationMode: document.querySelector("#durationMode"),
  motionEngine: document.querySelector("#motionEngine"),
  motionIntensity: document.querySelector("#motionIntensity"),
  motionStyle: document.querySelector("#motionStyle"),
  handSafety: document.querySelector("#handSafety"),
  motionResolution: document.querySelector("#motionResolution"),
  proResolution: document.querySelector("#proResolution"),
  proLipSync: document.querySelector("#proLipSync"),
  proMotionOptions: document.querySelector("#proMotionOptions"),
  echoResolutionField: document.querySelector("#echoResolutionField"),
  motionEngineNotice: document.querySelector("#motionEngineNotice"),
  motionReferenceTime: document.querySelector("#motionReferenceTime"),
  motionSeed: document.querySelector("#motionSeed"),
  motionPrompt: document.querySelector("#motionPrompt"),
  motionPromptCount: document.querySelector("#motionPromptCount"),
  aiMotionOptions: document.querySelector("#aiMotionOptions"),
  motionMode: document.querySelector("#motionMode"),
  qualityPreset: document.querySelector("#qualityPreset"),
  voiceSpeed: document.querySelector("#voiceSpeed"),
  subtitleMode: document.querySelector("#subtitleMode"),
  outputName: document.querySelector("#outputName"),
  exactDuration: document.querySelector("#exactDuration"),
  fixedDurationOptions: document.querySelector("#fixedDurationOptions"),
  previewButton: document.querySelector("#previewButton"),
  generateButton: document.querySelector("#generateButton"),
  cancelButton: document.querySelector("#cancelButton"),
  jobState: document.querySelector("#jobState"),
  progressBar: document.querySelector("#progressBar"),
  progressValue: document.querySelector("#progressValue"),
  progressMessage: document.querySelector("#progressMessage"),
  resultPreview: document.querySelector("#resultPreview"),
  openResultButton: document.querySelector("#openResultButton"),
  revealResultButton: document.querySelector("#revealResultButton"),
  openSubtitleButton: document.querySelector("#openSubtitleButton"),
  readinessNotice: document.querySelector("#readinessNotice"),
  installAiButton: document.querySelector("#installAiButton"),
  refreshStatusButton: document.querySelector("#refreshStatusButton"),
  jobLogs: document.querySelector("#jobLogs"),
};

const state = {
  status: null,
  jobId: "",
  pollTimer: null,
  resultPath: "",
  subtitlePath: "",
};

elements.chooseVideoButton.addEventListener("click", chooseReferenceVideo);
elements.referenceVideo.addEventListener("change", updateReferencePreview);
elements.scriptText.addEventListener("input", updateTextMetrics);
elements.targetDuration.addEventListener("input", updateTextMetrics);
elements.durationMode.addEventListener("change", updateDurationMode);
elements.motionEngine.addEventListener("change", updateMotionEngine);
elements.motionPrompt.addEventListener("input", updateMotionPromptCount);
document.querySelectorAll("[data-motion-example]").forEach((button) => {
  button.addEventListener("click", () => {
    elements.motionPrompt.value = button.dataset.motionExample || "";
    updateMotionPromptCount();
    saveForm();
  });
});
elements.previewButton.addEventListener("click", () => startJob("preview"));
elements.generateButton.addEventListener("click", () => startJob("full"));
elements.cancelButton.addEventListener("click", cancelJob);
elements.openResultButton.addEventListener("click", () => useResult("open"));
elements.revealResultButton.addEventListener("click", () => useResult("reveal"));
elements.openSubtitleButton.addEventListener("click", () => useResult("subtitle"));
elements.installAiButton.addEventListener("click", installAiComponents);
elements.refreshStatusButton.addEventListener("click", loadStatus);

restoreForm();
updateReferencePreview();
updateDurationMode();
updateMotionEngine();
updateMotionPromptCount();
updateTextMetrics();
if (window.location.protocol === "file:") {
  showLocalFileLaunchError();
} else {
  loadStatus();
}

function showLocalFileLaunchError() {
  [elements.previewDot, elements.voiceDot, elements.lipDot, elements.motionDot, elements.proDot, elements.gpuDot].forEach((dot) => {
    dot.classList.remove("ready");
    dot.classList.add("warn");
  });
  elements.previewStatus.textContent = "启动方式错误";
  elements.voiceStatus.textContent = "无法连接后台";
  elements.lipStatus.textContent = "无法连接后台";
  elements.motionStatus.textContent = "无法连接后台";
  elements.proStatus.textContent = "无法连接后台";
  elements.gpuStatus.textContent = "无法连接后台";
  elements.readinessNotice.textContent = "不能直接打开digital-human.html。请关闭本页，双击“数字人工具.cmd”，再从http://127.0.0.1:8003打开。";
  elements.previewButton.disabled = true;
  elements.generateButton.disabled = true;
  elements.installAiButton.disabled = true;
  elements.refreshStatusButton.disabled = true;
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.message || `请求失败：${response.status}`);
  }
  return payload;
}

async function loadStatus() {
  try {
    const status = await requestJson("/api/digital-human/status");
    state.status = status;
    setStatus(elements.previewDot, elements.previewStatus, status.previewReady, status.previewReady ? "可用" : "未准备");
    setStatus(elements.voiceDot, elements.voiceStatus, status.f5Tts, status.voiceEngine || (status.f5Tts ? "F5-TTS已就绪" : "F5-TTS未安装"));
    setStatus(elements.lipDot, elements.lipStatus, Boolean(status.lipSyncEngine), status.lipSyncEngine ? `${status.lipSyncEngine} 1.5` : "未安装");
    setStatus(elements.motionDot, elements.motionStatus, status.bodyMotionReady, status.bodyMotionReady ? (status.bodyMotionEngine || "EchoMimicV3 Flash") : "模型未就绪");
    setStatus(
      elements.proDot,
      elements.proStatus,
      status.proReady,
      status.proReady
        ? (status.proMotionEngine || "LongCat Avatar 1.5")
        : (status.proEnvironmentReady ? "13.6B 模型下载中/未完整" : "WanGP Pro 未安装")
    );
    setStatus(elements.gpuDot, elements.gpuStatus, status.cuda, status.cuda ? status.gpuName : (status.torch ? "CUDA不可用" : "PyTorch未安装"));
    updateMotionEngine();
    const allReady = status.fullReady && status.proReady;
    elements.readinessNotice.classList.toggle("ready", allReady);
    elements.readinessNotice.textContent = allReady
      ? `Avatar Studio ${status.studioVersion || "3.2"} Pro 已就绪：${status.voiceEngine || "F5-TTS"} + ${status.proMotionEngine || "LongCat Avatar 1.5"} + 原生口型 / ${status.lipSyncEngine || "MuseTalk"} + ${status.gpuName}。`
      : status.fullReady && status.proEnvironmentReady
        ? "基础数字人已就绪；LongCat Avatar 1.5 Pro 的大模型权重仍在下载或尚未完整，快速模式和稳定口型模式可以继续使用。"
      : `完整环境尚未就绪。${status.runtimeMessage || "请检查F5-TTS、CUDA和MuseTalk。"}`;
    elements.installAiButton.disabled = allReady;
  } catch (error) {
    elements.readinessNotice.textContent = error.message;
  }
}

async function installAiComponents() {
  const confirmed = window.confirm(
    "将打开可见的PowerShell安装窗口，安装 F5-TTS、MuseTalk、EchoMimicV3、WanGP 和 LongCat Avatar 1.5 模型。完整本地组件体积很大，但会复用已有文件且不会清理历史任务或成片。是否继续？"
  );
  if (!confirmed) return;
  elements.installAiButton.disabled = true;
  try {
    const result = await requestJson("/api/digital-human/install", {
      method: "POST",
      body: JSON.stringify({}),
    });
    elements.readinessNotice.textContent = `${result.message}。请保持安装窗口开启，完成后点击“刷新安装状态”。`;
  } catch (error) {
    elements.installAiButton.disabled = false;
    showMessage(error.message, true);
  }
}

function setStatus(dot, label, ready, text) {
  dot.classList.toggle("ready", Boolean(ready));
  dot.classList.toggle("warn", !ready);
  label.textContent = text;
}

async function chooseReferenceVideo() {
  elements.chooseVideoButton.disabled = true;
  try {
    const result = await requestJson("/api/digital-human/choose-file", {
      method: "POST",
      body: JSON.stringify({ kind: "video" }),
    });
    if (result.ok && result.filePath) {
      elements.referenceVideo.value = result.filePath;
      updateReferencePreview();
      saveForm();
    }
  } catch (error) {
    showMessage(error.message, true);
  } finally {
    elements.chooseVideoButton.disabled = false;
  }
}

function updateReferencePreview() {
  const filePath = elements.referenceVideo.value.trim();
  if (!filePath) {
    elements.referencePreview.removeAttribute("src");
    return;
  }
  elements.referencePreview.src = `/api/video-file?absolutePath=${encodeURIComponent(filePath)}`;
  elements.referencePreview.load();
  saveForm();
}

function updateTextMetrics() {
  const text = elements.scriptText.value.trim();
  const englishWords = text ? (text.match(/[A-Za-z0-9']+/g) || []).length : 0;
  const chineseChars = (text.match(/[\u3400-\u9fff]/g) || []).length;
  const target = Math.max(1, Number(elements.targetDuration.value) || 50);
  const recommendedMin = Math.round(target / 60 * 132);
  const recommendedMax = Math.round(target / 60 * 162);
  elements.wordCount.textContent = `${englishWords}词 / ${chineseChars}个汉字`;
  elements.durationHint.textContent = elements.durationMode.value === "natural"
    ? "自然语速会自动防止过快朗读，并以优化后的配音长度生成成片"
    : `英文${target}秒建议约${recommendedMin}～${recommendedMax}词`;
  saveForm();
}

function updateDurationMode() {
  const fixed = elements.durationMode.value === "fixed";
  elements.targetDuration.disabled = !fixed;
  elements.fixedDurationOptions.hidden = !fixed;
  updateTextMetrics();
}

function updateMotionEngine() {
  const engine = elements.motionEngine.value;
  const pro = engine === "longcat_pro";
  const aiBody = engine === "ai_body";
  const generatedMotion = pro || aiBody;
  elements.aiMotionOptions.hidden = !generatedMotion;
  elements.proMotionOptions.hidden = !pro;
  elements.echoResolutionField.hidden = !aiBody;
  elements.motionMode.disabled = generatedMotion;
  elements.motionIntensity.disabled = !generatedMotion;
  const bodyReady = selectedMotionEngineReady();
  elements.generateButton.disabled = !state.status?.fullReady || !bodyReady;
  const noticeTitle = elements.motionEngineNotice.querySelector("strong");
  const noticeText = elements.motionEngineNotice.querySelector("span");
  if (pro) {
    noticeTitle.textContent = "Pro 动作描述会直接参与生成";
    noticeText.textContent = "WanGP / LongCat Video Avatar 1.5 会同时读取音频、人物图和动作文字，控制身体、头部、表情与原生口型，并用身份锚点和重叠滑窗保持连续。";
  } else if (aiBody) {
    noticeTitle.textContent = "快速模式支持动作描述";
    noticeText.textContent = "EchoMimicV3 会把常见中文动作转换为控制词，适合快速预览；动作细节与物理稳定性低于 Pro 模式。";
  }
  if (aiBody && state.status && !state.status.bodyMotionReady) {
    elements.motionStatus.textContent = "EchoMimicV3 模型未就绪";
  }
  if (pro && state.status && !state.status.proReady) {
    elements.proStatus.textContent = state.status.proEnvironmentReady ? "13.6B 模型下载中/未完整" : "WanGP Pro 未安装";
  }
  saveForm();
}

function selectedMotionEngineReady() {
  const engine = elements.motionEngine.value;
  if (engine === "longcat_pro") return Boolean(state.status?.proReady);
  if (engine === "ai_body") return Boolean(state.status?.bodyMotionReady);
  return true;
}

function updateMotionPromptCount() {
  const length = elements.motionPrompt.value.length;
  elements.motionPromptCount.textContent = `${length} / 1200`;
}

function collectPayload(mode) {
  return {
    mode,
    referenceVideo: elements.referenceVideo.value.trim(),
    referenceStart: Number(elements.referenceStart.value) || 0,
    referenceDuration: Number(elements.referenceDuration.value) || 10,
    referenceText: elements.referenceText.value.trim(),
    scriptText: elements.scriptText.value.trim(),
    targetDuration: Number(elements.targetDuration.value) || 50,
    durationMode: elements.durationMode.value,
    motionEngine: elements.motionEngine.value,
    motionIntensity: elements.motionIntensity.value,
    motionStyle: elements.motionStyle.value,
    handSafety: elements.handSafety.value,
    motionResolution: Number(elements.motionResolution.value) || 512,
    proResolution: elements.proResolution.value,
    proLipSync: elements.proLipSync.value,
    motionReferenceTime: Number.isFinite(Number(elements.motionReferenceTime.value)) ? Number(elements.motionReferenceTime.value) : -1,
    motionSeed: Number(elements.motionSeed.value) || 43,
    motionPrompt: elements.motionPrompt.value.trim(),
    motionMode: elements.motionMode.value,
    qualityPreset: elements.qualityPreset.value,
    voiceSpeed: Number(elements.voiceSpeed.value) || 1,
    subtitleMode: elements.subtitleMode.value,
    outputName: elements.outputName.value.trim() || "Seedance数字人",
    exactDuration: elements.exactDuration.checked,
    seed: 42,
  };
}

async function startJob(mode) {
  if (state.jobId) return;
  const payload = collectPayload(mode);
  if (!payload.referenceVideo) {
    showMessage("请先选择Seedance参考视频", true);
    return;
  }
  if (mode === "full" && (!payload.referenceText || !payload.scriptText)) {
    showMessage("完整生成需要填写参考原文和目标解说文案", true);
    return;
  }
  if (mode === "full" && payload.motionEngine === "ai_body" && !state.status?.bodyMotionReady) {
    showMessage("AI半身动作模型尚未就绪，请刷新安装状态，或切换到稳定口型模式。", true);
    return;
  }
  if (mode === "full" && payload.motionEngine === "longcat_pro" && !state.status?.proReady) {
    showMessage("LongCat Avatar 1.5 Pro 权重仍在下载或尚未安装完整。可等待完成后刷新状态，或暂时切换到快速本地模式。", true);
    return;
  }

  saveForm();
  setBusy(true);
  setProgress(0, "正在提交任务");
  elements.jobLogs.textContent = "任务已提交";
  try {
    const result = await requestJson("/api/digital-human/start", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.jobId = result.jobId;
    state.pollTimer = window.setInterval(pollJob, 1000);
    await pollJob();
  } catch (error) {
    setBusy(false);
    showMessage(error.message, true);
  }
}

async function pollJob() {
  if (!state.jobId) return;
  try {
    const result = await requestJson(`/api/digital-human/job?id=${encodeURIComponent(state.jobId)}`);
    const job = result.job;
    elements.jobState.textContent = translateState(job.state);
    setProgress(job.progress, job.message || job.stage);
    elements.jobLogs.textContent = job.logs?.length ? job.logs.join("\n") : "暂无错误日志";

    const resultPath = job.outputPath || job.previewPath;
    if (resultPath) {
      state.resultPath = resultPath;
      elements.resultPreview.src = `/api/video-file?absolutePath=${encodeURIComponent(resultPath)}`;
      elements.resultPreview.load();
      elements.openResultButton.disabled = false;
      elements.revealResultButton.disabled = false;
    }
    if (job.subtitlePath) {
      state.subtitlePath = job.subtitlePath;
      elements.openSubtitleButton.disabled = false;
    }

    if (["completed", "failed", "canceled"].includes(job.state)) {
      stopPolling();
      setBusy(false);
      if (job.state === "failed") {
        showMessage(job.message || "任务失败", true);
      }
      await loadStatus();
    }
  } catch (error) {
    stopPolling();
    setBusy(false);
    showMessage(error.message, true);
  }
}

async function cancelJob() {
  if (!state.jobId) return;
  try {
    await requestJson("/api/digital-human/cancel", {
      method: "POST",
      body: JSON.stringify({ jobId: state.jobId }),
    });
    stopPolling();
    setBusy(false);
    setProgress(0, "任务已取消");
  } catch (error) {
    showMessage(error.message, true);
  }
}

async function useResult(action) {
  const targetPath = action === "subtitle" ? state.subtitlePath : state.resultPath;
  if (!targetPath) return;
  const endpoint = action === "reveal" ? "/api/reveal-file" : "/api/open-file";
  try {
    await requestJson(endpoint, {
      method: "POST",
      body: JSON.stringify({ absolutePath: targetPath }),
    });
  } catch (error) {
    showMessage(error.message, true);
  }
}

function setBusy(busy) {
  elements.previewButton.disabled = busy || !state.status?.previewReady;
  const bodyReady = selectedMotionEngineReady();
  elements.generateButton.disabled = busy || !state.status?.fullReady || !bodyReady;
  elements.cancelButton.disabled = !busy;
  elements.chooseVideoButton.disabled = busy;
}

function setProgress(value, message) {
  const safeValue = Math.max(0, Math.min(100, Number(value) || 0));
  elements.progressBar.style.width = `${safeValue}%`;
  elements.progressValue.textContent = `${Math.round(safeValue)}%`;
  elements.progressMessage.textContent = message || "处理中";
}

function showMessage(message, isError) {
  elements.jobState.textContent = isError ? "需要处理" : "提示";
  elements.progressMessage.textContent = message;
}

function translateState(value) {
  return ({ running: "正在生成", completed: "已完成", failed: "生成失败", canceled: "已取消" })[value] || value;
}

function stopPolling() {
  if (state.pollTimer) window.clearInterval(state.pollTimer);
  state.pollTimer = null;
  state.jobId = "";
}

function saveForm() {
  const data = {
    referenceVideo: elements.referenceVideo.value,
    referenceStart: elements.referenceStart.value,
    referenceDuration: elements.referenceDuration.value,
    referenceText: elements.referenceText.value,
    scriptText: elements.scriptText.value,
    targetDuration: elements.targetDuration.value,
    durationMode: elements.durationMode.value,
    motionEngine: elements.motionEngine.value,
    motionIntensity: elements.motionIntensity.value,
    motionStyle: elements.motionStyle.value,
    handSafety: elements.handSafety.value,
    motionResolution: elements.motionResolution.value,
    proResolution: elements.proResolution.value,
    proLipSync: elements.proLipSync.value,
    motionReferenceTime: elements.motionReferenceTime.value,
    motionSeed: elements.motionSeed.value,
    motionPrompt: elements.motionPrompt.value,
    motionMode: elements.motionMode.value,
    qualityPreset: elements.qualityPreset.value,
    voiceSpeed: elements.voiceSpeed.value,
    subtitleMode: elements.subtitleMode.value,
    outputName: elements.outputName.value,
    exactDuration: elements.exactDuration.checked,
  };
  localStorage.setItem("digitalHumanStudioForm", JSON.stringify(data));
}

function restoreForm() {
  try {
    const data = JSON.parse(localStorage.getItem("digitalHumanStudioForm") || "{}");
    Object.entries(data).forEach(([key, value]) => {
      if (!elements[key]) return;
      if (elements[key].type === "checkbox") elements[key].checked = Boolean(value);
      else elements[key].value = value;
    });
    if (localStorage.getItem("digitalHumanMotionModeVersion") !== "2") {
      elements.motionMode.value = "natural";
      localStorage.setItem("digitalHumanMotionModeVersion", "2");
    }
    if (localStorage.getItem("digitalHumanMotionEngineVersion") !== "4") {
      elements.motionEngine.value = "longcat_pro";
      localStorage.setItem("digitalHumanMotionEngineVersion", "4");
    }
    if (!data.durationMode) elements.durationMode.value = "natural";
    if (!data.motionStyle) elements.motionStyle.value = "presenter";
    if (!data.handSafety) elements.handSafety.value = "safe";
    if (!data.proResolution) elements.proResolution.value = "480x832";
    if (!data.proLipSync) elements.proLipSync.value = "native";
    if (data.motionReferenceTime === undefined) elements.motionReferenceTime.value = "-1";
    updateMotionPromptCount();
  } catch (error) {
    // Ignore stale local form data.
  }
}
