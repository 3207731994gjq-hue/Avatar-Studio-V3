"use strict";

const fs = require("fs");
const http = require("http");
const path = require("path");
const { execFile, spawn } = require("child_process");

const appRoot = __dirname;
const port = Number(process.env.PORT || getArgValue("--port") || 8003);
const dataRoot = path.resolve(process.env.AVATAR_STUDIO_DATA_ROOT || getArgValue("--data-root") || appRoot);
const digitalHumanRoot = path.join(dataRoot, "voice-studio");
const outputDir = path.join(digitalHumanRoot, "output");
const jobsDir = path.join(digitalHumanRoot, "jobs");
const pipelinePath = path.join(appRoot, "voice-studio", "digital_human_pipeline.py");
const installerPath = path.join(appRoot, "InstallDigitalHumanAI.ps1");
const studioVersion = readStudioVersion();
const f5Python = path.join(digitalHumanRoot, ".venv-f5", "Scripts", "python.exe");
const legacyPython = path.join(digitalHumanRoot, ".venv", "Scripts", "python.exe");
const museTalkPython = path.join(digitalHumanRoot, ".venv-musetalk", "Scripts", "python.exe");
const echoPython = path.join(digitalHumanRoot, ".venv-echomimic-v3", "Scripts", "python.exe");
const wanGpRoot = path.join(digitalHumanRoot, "engines", "Wan2GP");
const wanGpPython = path.join(wanGpRoot, "env_venv", "Scripts", "python.exe");
const wanGpWorker = path.join(appRoot, "voice-studio", "wangp_avatar_worker.py");
const f5SitePackages = path.join(digitalHumanRoot, ".venv-f5", "Lib", "site-packages");
const ffmpegPath = firstExisting([
  path.join(appRoot, "ffmpeg.exe"),
  path.join(appRoot, "runtime", "ffmpeg", "bin", "ffmpeg.exe"),
  path.join(dataRoot, "ffmpeg.exe"),
]) || "ffmpeg";
const ffprobePath = firstExisting([
  path.join(appRoot, "ffprobe.exe"),
  path.join(appRoot, "runtime", "ffmpeg", "bin", "ffprobe.exe"),
  path.join(dataRoot, "ffprobe.exe"),
]) || "ffprobe";

const jobs = new Map();
const videoExtensions = new Set([".3gp", ".avi", ".m2ts", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".mts", ".ogv", ".ts", ".webm", ".wmv"]);
const mimeTypes = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".m4v": "video/mp4",
  ".mkv": "video/x-matroska",
  ".mov": "video/quicktime",
  ".mp4": "video/mp4",
  ".webm": "video/webm",
};

fs.mkdirSync(outputDir, { recursive: true });
fs.mkdirSync(jobsDir, { recursive: true });
applyBundledEngineOverrides();

const server = http.createServer(async (request, response) => {
  const url = new URL(request.url, `http://${request.headers.host || "127.0.0.1"}`);
  try {
    if ((request.method === "GET" || request.method === "HEAD") && url.pathname === "/api/video-file") {
      handleVideoFile(request, response, url);
      return;
    }
    if (request.method === "POST" && url.pathname === "/api/reveal-file") {
      await handleRevealFile(request, response);
      return;
    }
    if (request.method === "POST" && url.pathname === "/api/open-file") {
      await handleOpenFile(request, response);
      return;
    }
    if (request.method === "GET" && url.pathname === "/api/digital-human/status") {
      await handleStatus(response);
      return;
    }
    if (request.method === "POST" && url.pathname === "/api/digital-human/choose-file") {
      await handleChooseFile(request, response);
      return;
    }
    if (request.method === "POST" && url.pathname === "/api/digital-human/start") {
      await handleStart(request, response);
      return;
    }
    if (request.method === "GET" && url.pathname === "/api/digital-human/job") {
      handleJob(response, url);
      return;
    }
    if (request.method === "POST" && url.pathname === "/api/digital-human/cancel") {
      await handleCancel(request, response);
      return;
    }
    if (request.method === "POST" && url.pathname === "/api/digital-human/install") {
      handleInstall(response);
      return;
    }
    if (request.method === "GET" || request.method === "HEAD") {
      serveStatic(request, response, url);
      return;
    }
    sendJson(response, 405, { ok: false, message: "Method not allowed" });
  } catch (error) {
    console.error(error);
    if (!response.headersSent) {
      sendJson(response, 500, { ok: false, message: error.message || "Server error" });
    } else {
      response.end();
    }
  }
});

server.listen(port, "127.0.0.1", () => {
  console.log(`Avatar Studio V3: http://127.0.0.1:${port}/digital-human.html`);
});

function getArgValue(name) {
  const index = process.argv.indexOf(name);
  return index >= 0 ? process.argv[index + 1] : "";
}

function firstExisting(candidates) {
  return candidates.find((candidate) => fs.existsSync(candidate)) || "";
}

function executableAvailable(candidate) {
  return path.isAbsolute(candidate) ? fs.existsSync(candidate) : true;
}

function readStudioVersion() {
  try {
    const value = JSON.parse(fs.readFileSync(path.join(appRoot, "version.json"), "utf8")).version;
    return String(value || "3.2.0");
  } catch (_) {
    return "3.2.0";
  }
}

function fileAtLeast(file, minimum = 1) {
  try {
    return !fs.existsSync(`${file}.aria2`) && fs.statSync(file).size >= minimum;
  } catch (_) {
    return false;
  }
}

function applyBundledEngineOverrides() {
  const bundled = path.join(appRoot, "overrides", "EchoMimicV3", "infer_flash.py");
  const target = path.join(digitalHumanRoot, "engines", "EchoMimicV3", "infer_flash.py");
  if (!fs.existsSync(bundled) || !fs.existsSync(path.dirname(target))) return;
  try {
    const source = fs.readFileSync(bundled);
    const existing = fs.existsSync(target) ? fs.readFileSync(target) : null;
    if (!existing || !source.equals(existing)) {
      fs.copyFileSync(bundled, target);
      console.log("Applied bundled EchoMimicV3 continuity update.");
    }
  } catch (error) {
    console.warn(`Unable to apply EchoMimicV3 update: ${error.message}`);
  }
}

function serveStatic(request, response, url) {
  const allowed = new Set(["/digital-human.html", "/digital-human.css", "/digital-human.js", "/version.json"]);
  const pathname = url.pathname === "/" ? "/digital-human.html" : decodeURIComponent(url.pathname);
  if (!allowed.has(pathname)) {
    response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Not found");
    return;
  }
  const target = path.join(appRoot, pathname.slice(1));
  fs.readFile(target, (error, content) => {
    if (error) {
      response.writeHead(error.code === "ENOENT" ? 404 : 500);
      response.end(error.code === "ENOENT" ? "Not found" : "Server error");
      return;
    }
    response.writeHead(200, {
      "Content-Type": mimeTypes[path.extname(target).toLowerCase()] || "application/octet-stream",
      "Cache-Control": "no-store",
    });
    response.end(request.method === "HEAD" ? undefined : content);
  });
}

async function handleStatus(response) {
  const python = getPipelinePython();
  const f5Ready = fs.existsSync(path.join(f5SitePackages, "f5_tts"));
  const torchReady = fs.existsSync(path.join(f5SitePackages, "torch"));
  const museRoot = path.join(digitalHumanRoot, "engines", "MuseTalk");
  const echoRoot = path.join(digitalHumanRoot, "engines", "EchoMimicV3");
  const echoModels = path.join(digitalHumanRoot, "models", "echomimic-v3");
  const requiredEchoFiles = [
    [echoPython, 1],
    [path.join(echoRoot, "infer_flash.py"), 1000],
    [path.join(echoModels, "Wan2.1-Fun-V1.1-1.3B-InP", "config.json"), 100],
    [path.join(echoModels, "Wan2.1-Fun-V1.1-1.3B-InP", "Wan2.1_VAE.pth"), 500_000_000],
    [path.join(echoModels, "Wan2.1-Fun-V1.1-1.3B-InP", "models_t5_umt5-xxl-enc-bf16.pth"), 11_000_000_000],
    [path.join(echoModels, "Wan2.1-Fun-V1.1-1.3B-InP", "models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth"), 4_700_000_000],
    [path.join(echoModels, "EchoMimicV3", "echomimicv3-flash-pro", "diffusion_pytorch_model.safetensors"), 3_700_000_000],
    [path.join(echoModels, "chinese-wav2vec2-base", "config.json"), 100],
    [path.join(echoModels, "chinese-wav2vec2-base", "preprocessor_config.json"), 100],
    [path.join(echoModels, "chinese-wav2vec2-base", "pytorch_model.bin"), 350_000_000],
  ];
  const bodyMotionReady = requiredEchoFiles.every(([file, minimum]) => fileAtLeast(file, minimum));
  const proEnvironmentReady = [
    wanGpPython,
    path.join(wanGpRoot, "wgp.py"),
    path.join(wanGpRoot, "shared", "api.py"),
    path.join(wanGpRoot, "wgp_config.json"),
    wanGpWorker,
  ].every((file) => fileAtLeast(file));
  const requiredProFiles = [
    [path.join(wanGpRoot, "ckpts", "longcat_avatar_v1_5_quanto_bf16_int8.safetensors"), 14_000_000_000],
    [path.join(wanGpRoot, "loras", "longcat_avatar_v1_5", "dmd_lora.safetensors"), 2_000_000_000],
    [path.join(wanGpRoot, "ckpts", "umt5-xxl", "models_t5_umt5-xxl-enc-quanto_int8.safetensors"), 1_000_000_000],
    [path.join(wanGpRoot, "ckpts", "whisper-large-v3", "model.safetensors"), 1_000_000_000],
    [path.join(wanGpRoot, "ckpts", "Wan2.1_VAE_bf16.safetensors"), 100_000_000],
  ];
  const proModelReady = requiredProFiles.every(([file, minimum]) => fileAtLeast(file, minimum));
  const proReady = proEnvironmentReady && proModelReady;
  const lipSyncReady = fs.existsSync(path.join(museRoot, "scripts", "inference.py"))
    && fs.existsSync(path.join(museRoot, "models", "musetalkV15", "unet.pth"))
    && fs.existsSync(museTalkPython);
  const previewReady = executableAvailable(ffmpegPath) && fs.existsSync(pipelinePath) && fs.existsSync(python);
  const status = {
    ok: true,
    studioVersion,
    ffmpeg: executableAvailable(ffmpegPath),
    pipeline: fs.existsSync(pipelinePath),
    python: fs.existsSync(python),
    f5Tts: f5Ready,
    torch: torchReady,
    cuda: false,
    gpuName: "",
    lipSyncEngine: lipSyncReady ? "MuseTalk" : "",
    proReady,
    proEnvironmentReady,
    proModelReady,
    proMotionEngine: proReady ? "LongCat Avatar 1.5 · 13.6B INT8" : "",
    bodyMotionReady,
    bodyMotionEngine: bodyMotionReady ? "EchoMimicV3 Flash" : "",
    voiceEngine: f5Ready ? "F5-TTS v1 Base" : "",
    qualityProfile: "Studio",
    features: {
      naturalDuration: true,
      fixedDuration: true,
      burnedSubtitles: true,
      sidecarSubtitles: true,
      studioExport: true,
      semanticBodyMotion: true,
      proSemanticBodyMotion: true,
      nativeProLipSync: true,
      slidingWindowAvatar: true,
      motionPrompt: true,
      motionIntensity: true,
      motionStyle: true,
      handSafety: true,
      automaticReferenceFrame: true,
      chunkCrossfade: true,
      naturalPaceProtection: true,
      safeUpdater: true,
    },
    previewReady,
    fullReady: false,
    outputDir,
    dataRoot,
  };
  if (torchReady) {
    const probe = await runCommand("nvidia-smi", ["--query-gpu=name", "--format=csv,noheader"], 5000);
    if (probe.ok) {
      status.gpuName = probe.stdout.trim().split(/\r?\n/)[0] || "NVIDIA GPU";
      status.cuda = Boolean(status.gpuName);
    }
  }
  status.fullReady = Boolean(previewReady && f5Ready && status.cuda && lipSyncReady);
  sendJson(response, 200, status);
}

async function handleChooseFile(request, response) {
  if (process.platform !== "win32") {
    sendJson(response, 400, { ok: false, message: "文件选择器目前仅支持 Windows" });
    return;
  }
  const body = await readJsonBody(request);
  const kind = body.kind === "audio" ? "audio" : "video";
  try {
    const filePath = await chooseWindowsFile(kind);
    sendJson(response, 200, filePath ? { ok: true, filePath } : { ok: false, canceled: true });
  } catch (error) {
    sendJson(response, 500, { ok: false, message: error.message || "选择文件失败" });
  }
}

async function handleStart(request, response) {
  const body = await readJsonBody(request);
  const mode = body.mode === "full" ? "full" : "preview";
  const referenceVideo = cleanPath(body.referenceVideo);
  const python = getPipelinePython();
  if (!fs.existsSync(python) || !fs.existsSync(pipelinePath)) {
    sendJson(response, 503, { ok: false, message: "数字人本地运行环境尚未准备完成" });
    return;
  }
  if (!referenceVideo || !path.isAbsolute(referenceVideo) || !fs.existsSync(referenceVideo) || !isVideoPath(referenceVideo)) {
    sendJson(response, 400, { ok: false, message: "请选择有效的参考视频" });
    return;
  }
  const referenceText = String(body.referenceText || "").trim();
  const scriptText = String(body.scriptText || "").trim();
  if (mode === "full" && !referenceText) {
    sendJson(response, 400, { ok: false, message: "为保证音色克隆质量，请填写参考声音对应的原文" });
    return;
  }
  if (mode === "full" && !scriptText) {
    sendJson(response, 400, { ok: false, message: "完整生成需要填写目标解说文案" });
    return;
  }
  const jobId = `dh-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const jobDir = path.join(jobsDir, jobId);
  fs.mkdirSync(jobDir, { recursive: true });
  const spec = {
    jobId,
    mode,
    referenceVideo,
    referenceStart: clamp(Number(body.referenceStart) || 0, 0, 3600),
    referenceDuration: clamp(Number(body.referenceDuration) || 10, 2, 15),
    targetDuration: clamp(Number(body.targetDuration) || 50, 5, 300),
    referenceText,
    scriptText,
    outputName: String(body.outputName || "AvatarStudio数字人").trim(),
    motionEngine: ["longcat_pro", "ai_body"].includes(body.motionEngine) ? body.motionEngine : "source",
    motionIntensity: ["subtle", "natural", "expressive"].includes(body.motionIntensity) ? body.motionIntensity : "natural",
    motionStyle: ["presenter", "product", "restrained", "expressive", "head_shoulders"].includes(body.motionStyle) ? body.motionStyle : "presenter",
    handSafety: ["safe", "hidden", "simple"].includes(body.handSafety) ? body.handSafety : "safe",
    motionResolution: [512, 576].includes(Number(body.motionResolution)) ? Number(body.motionResolution) : 512,
    proResolution: ["480x832", "416x736", "384x672", "832x480", "736x416", "672x384"].includes(String(body.proResolution))
      ? String(body.proResolution)
      : "480x832",
    proLipSync: body.proLipSync === "musetalk" ? "musetalk" : "native",
    motionReferenceTime: clamp(Number.isFinite(Number(body.motionReferenceTime)) ? Number(body.motionReferenceTime) : -1, -1, 15),
    motionSeed: clamp(Number(body.motionSeed) || 43, 0, 2_147_483_647),
    motionPrompt: String(body.motionPrompt || "").trim().slice(0, 1200),
    motionMode: ["natural", "pingpong", "hold"].includes(body.motionMode) ? body.motionMode : "natural",
    durationMode: body.durationMode === "fixed" ? "fixed" : "natural",
    exactDuration: body.durationMode === "fixed" || body.exactDuration === true,
    qualityPreset: body.qualityPreset === "fast" ? "fast" : "studio",
    subtitleMode: ["sidecar", "burned"].includes(body.subtitleMode) ? body.subtitleMode : "off",
    voiceSpeed: clamp(Number(body.voiceSpeed) || 1, 0.8, 1.2),
    seed: Number.isFinite(Number(body.seed)) ? Number(body.seed) : 42,
    ffmpegPath,
    ffprobePath,
    rootDir: appRoot,
    dataRoot,
    digitalHumanRoot,
    jobDir,
    outputDir,
  };
  const specPath = path.join(jobDir, "spec.json");
  fs.writeFileSync(specPath, JSON.stringify(spec, null, 2), "utf8");
  const job = {
    id: jobId,
    mode,
    state: "running",
    stage: "starting",
    progress: 0,
    message: "正在启动数字人任务",
    logs: [],
    createdAt: new Date().toISOString(),
    outputPath: "",
    previewPath: "",
    subtitlePath: "",
    process: null,
  };
  jobs.set(jobId, job);
  const child = spawn(python, [pipelinePath, "--spec", specPath], {
    cwd: digitalHumanRoot,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
    env: {
      ...process.env,
      PYTHONUTF8: "1",
      HF_HOME: path.join(digitalHumanRoot, "models", "huggingface"),
      TORCH_HOME: path.join(digitalHumanRoot, "models", "torch"),
    },
  });
  job.process = child;
  consumeOutput(job, child.stdout, true);
  consumeOutput(job, child.stderr, false);
  child.on("error", (error) => {
    job.state = "failed";
    job.message = error.message || "数字人任务启动失败";
    job.logs.push(job.message);
    job.process = null;
  });
  child.on("close", (code) => {
    if (job.state !== "canceled") {
      job.state = code === 0 ? "completed" : "failed";
      job.progress = code === 0 ? 100 : job.progress;
      if (code !== 0 && job.message === "正在启动数字人任务") {
        job.message = `数字人任务失败（退出码 ${code}）`;
      }
      job.finishedAt = new Date().toISOString();
    }
    job.process = null;
  });
  sendJson(response, 202, { ok: true, jobId });
}

function consumeOutput(job, stream, parseJson) {
  if (!stream) return;
  let buffer = "";
  stream.setEncoding("utf8");
  stream.on("data", (chunk) => {
    buffer += chunk;
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() || "";
    lines.forEach((line) => applyLog(job, line, parseJson));
  });
  stream.on("end", () => {
    if (buffer.trim()) applyLog(job, buffer, parseJson);
  });
}

function applyLog(job, value, parseJson) {
  const line = String(value || "").trim();
  if (!line) return;
  if (parseJson) {
    try {
      const event = JSON.parse(line);
      if (event.type === "progress") {
        job.stage = String(event.stage || job.stage);
        job.progress = clamp(Number(event.progress) || 0, 0, 100);
        job.message = String(event.message || job.message);
      } else if (event.type === "result") {
        job.outputPath = String(event.outputPath || "");
        job.previewPath = String(event.previewPath || "");
        job.subtitlePath = String(event.subtitlePath || "");
        job.message = String(event.message || "生成完成");
      } else if (event.type === "error") {
        job.message = String(event.message || "数字人任务失败");
        if (event.previewPath) job.previewPath = String(event.previewPath);
      }
    } catch (_) {
      job.logs.push(line);
    }
  } else {
    job.logs.push(line);
  }
  job.logs = job.logs.slice(-120);
}

function handleJob(response, url) {
  const job = jobs.get(String(url.searchParams.get("id") || ""));
  if (!job) {
    sendJson(response, 404, { ok: false, message: "任务不存在或服务已重启" });
    return;
  }
  sendJson(response, 200, {
    ok: true,
    job: {
      id: job.id,
      mode: job.mode,
      state: job.state,
      stage: job.stage,
      progress: job.progress,
      message: job.message,
      logs: job.logs,
      createdAt: job.createdAt,
      finishedAt: job.finishedAt || "",
      outputPath: job.outputPath,
      previewPath: job.previewPath,
      subtitlePath: job.subtitlePath,
    },
  });
}

async function handleCancel(request, response) {
  const body = await readJsonBody(request);
  const job = jobs.get(String(body.jobId || ""));
  if (!job) {
    sendJson(response, 404, { ok: false, message: "任务不存在" });
    return;
  }
  if (job.process) {
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(job.process.pid), "/T", "/F"], { windowsHide: true });
    } else {
      job.process.kill("SIGTERM");
    }
  }
  job.state = "canceled";
  job.message = "任务已取消";
  job.process = null;
  sendJson(response, 200, { ok: true });
}

function handleInstall(response) {
  if (process.platform !== "win32" || !fs.existsSync(installerPath)) {
    sendJson(response, 404, { ok: false, message: "找不到 Windows AI 组件安装器" });
    return;
  }
  const child = spawn("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", installerPath, "-DataRoot", dataRoot], {
    cwd: appRoot,
    detached: true,
    stdio: "ignore",
    windowsHide: false,
  });
  child.unref();
  sendJson(response, 200, { ok: true, message: "安装窗口已启动" });
}

function handleVideoFile(request, response, url) {
  const target = cleanPath(url.searchParams.get("absolutePath"));
  if (!target || !path.isAbsolute(target) || !fs.existsSync(target) || !isVideoPath(target)) {
    sendJson(response, 404, { ok: false, message: "视频文件不存在" });
    return;
  }
  streamMedia(request, response, target);
}

function streamMedia(request, response, target) {
  const stat = fs.statSync(target);
  const contentType = mimeTypes[path.extname(target).toLowerCase()] || "application/octet-stream";
  const range = request.headers.range;
  if (!range) {
    response.writeHead(200, {
      "Content-Type": contentType,
      "Content-Length": stat.size,
      "Accept-Ranges": "bytes",
      "Cache-Control": "no-store",
    });
    if (request.method === "HEAD") response.end();
    else fs.createReadStream(target).pipe(response);
    return;
  }
  const match = /^bytes=(\d*)-(\d*)$/.exec(range);
  if (!match) {
    response.writeHead(416, { "Content-Range": `bytes */${stat.size}` });
    response.end();
    return;
  }
  const start = match[1] ? Number(match[1]) : 0;
  const end = match[2] ? Math.min(Number(match[2]), stat.size - 1) : stat.size - 1;
  if (start > end || start >= stat.size) {
    response.writeHead(416, { "Content-Range": `bytes */${stat.size}` });
    response.end();
    return;
  }
  response.writeHead(206, {
    "Content-Type": contentType,
    "Content-Length": end - start + 1,
    "Content-Range": `bytes ${start}-${end}/${stat.size}`,
    "Accept-Ranges": "bytes",
    "Cache-Control": "no-store",
  });
  fs.createReadStream(target, { start, end }).pipe(response);
}

async function handleRevealFile(request, response) {
  const target = await readAbsoluteTarget(request, response);
  if (!target) return;
  spawn("explorer.exe", ["/select,", target], { detached: true, stdio: "ignore", windowsHide: false }).unref();
  sendJson(response, 200, { ok: true, target });
}

async function handleOpenFile(request, response) {
  const target = await readAbsoluteTarget(request, response);
  if (!target) return;
  const script = "Start-Process -FilePath $args[0]";
  spawn("powershell.exe", ["-NoProfile", "-Command", script, target], { detached: true, stdio: "ignore", windowsHide: true }).unref();
  sendJson(response, 200, { ok: true, target });
}

async function readAbsoluteTarget(request, response) {
  const body = await readJsonBody(request);
  const target = cleanPath(body.absolutePath);
  if (!target || !path.isAbsolute(target) || !fs.existsSync(target)) {
    sendJson(response, 404, { ok: false, message: "文件不存在" });
    return "";
  }
  return target;
}

function chooseWindowsFile(kind) {
  return new Promise((resolve, reject) => {
    const audio = kind === "audio";
    const title = audio ? "选择参考音频" : "选择数字人参考视频";
    const filter = audio
      ? "音频文件|*.wav;*.mp3;*.m4a;*.aac;*.flac;*.ogg|所有文件|*.*"
      : "视频文件|*.mp4;*.mov;*.mkv;*.avi;*.webm;*.m4v|所有文件|*.*";
    const script = [
      "Add-Type -AssemblyName System.Windows.Forms",
      "[Console]::OutputEncoding=[Text.UTF8Encoding]::new()",
      "$d=New-Object Windows.Forms.OpenFileDialog",
      `$d.Title='${title}'`,
      `$d.Filter='${filter}'`,
      "if($d.ShowDialog() -eq [Windows.Forms.DialogResult]::OK){[Console]::Write($d.FileName)}",
    ].join(";");
    execFile("powershell.exe", ["-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", script], {
      encoding: "utf8",
      timeout: 0,
      windowsHide: true,
    }, (error, stdout, stderr) => {
      if (error) reject(new Error(String(stderr || error.message)));
      else resolve(String(stdout || "").trim());
    });
  });
}

function getPipelinePython() {
  return fs.existsSync(f5Python) ? f5Python : legacyPython;
}

function isVideoPath(file) {
  return videoExtensions.has(path.extname(file).toLowerCase());
}

function cleanPath(value) {
  return String(value || "").trim().replace(/^["']|["']$/g, "");
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function readJsonBody(request) {
  return new Promise((resolve, reject) => {
    let body = "";
    request.on("data", (chunk) => {
      body += chunk;
      if (body.length > 1024 * 1024) {
        request.destroy();
        reject(new Error("Request body too large"));
      }
    });
    request.on("end", () => {
      try {
        resolve(JSON.parse(body || "{}"));
      } catch (error) {
        reject(error);
      }
    });
    request.on("error", reject);
  });
}

function runCommand(command, args, timeoutMs) {
  return new Promise((resolve) => {
    execFile(command, args, { encoding: "utf8", timeout: timeoutMs, windowsHide: true }, (error, stdout, stderr) => {
      resolve({ ok: !error, stdout: String(stdout || ""), stderr: String(stderr || "") });
    });
  });
}

function sendJson(response, statusCode, payload) {
  response.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  response.end(JSON.stringify(payload));
}

module.exports = { server };
