param(
    [switch]$NonInteractive,
    [string]$DataRoot = ""
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$resolvedDataRoot = if ([string]::IsNullOrWhiteSpace($DataRoot)) { $root } else { [IO.Path]::GetFullPath($DataRoot) }
$studio = Join-Path $resolvedDataRoot "voice-studio"
$runtimeRoot = Join-Path $studio "runtime"
$pythonRoot = Join-Path $runtimeRoot "python310"
$pythonExe = Join-Path $pythonRoot "python.exe"
$wanBootstrapRoot = Join-Path $runtimeRoot "python311"
$wanBootstrapPython = Join-Path $wanBootstrapRoot "python.exe"
$bundledSetuptools = Join-Path $pythonRoot "Lib\ensurepip\_bundled\setuptools-65.5.0-py3-none-any.whl"
$f5Venv = Join-Path $studio ".venv-f5"
$f5Python = Join-Path $f5Venv "Scripts\python.exe"
$museVenv = Join-Path $studio ".venv-musetalk"
$musePython = Join-Path $museVenv "Scripts\python.exe"
$echoVenv = Join-Path $studio ".venv-echomimic-v3"
$echoPython = Join-Path $echoVenv "Scripts\python.exe"
$engineRoot = Join-Path $studio "engines"
$museRoot = Join-Path $engineRoot "MuseTalk"
$echoRoot = Join-Path $engineRoot "EchoMimicV3"
$wanRoot = Join-Path $engineRoot "Wan2GP"
$wanPython = Join-Path $wanRoot "env_venv\Scripts\python.exe"
$echoOverrideRoot = Join-Path $root "overrides\EchoMimicV3"
$echoModelRoot = Join-Path $studio "models\echomimic-v3"
$downloadRoot = Join-Path $studio "downloads"
$logPath = Join-Path $studio "install-ai-components.log"
$commandRunner = Join-Path $studio "run_installer_command.py"
$commandLog = Join-Path $studio "install-current-command.log"

New-Item -ItemType Directory -Force -Path $runtimeRoot, $engineRoot, $downloadRoot | Out-Null

function Run-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList,
        [string]$WorkingDirectory = ""
    )
    Write-Host ""
    Write-Host ("RUN: " + $FilePath + " " + ($ArgumentList -join " ")) -ForegroundColor Cyan
    $runnerArguments = @("--log", $commandLog)
    if (-not [string]::IsNullOrWhiteSpace($WorkingDirectory)) {
        $runnerArguments += @("--cwd", $WorkingDirectory)
    }
    $runnerArguments += @("--", $FilePath)
    $runnerArguments += $ArgumentList
    & $pythonExe $commandRunner @runnerArguments
    $commandExitCode = $LASTEXITCODE
    if (Test-Path -LiteralPath $commandLog) {
        Get-Content -LiteralPath $commandLog -Tail 35
    }
    if ($commandExitCode -ne 0) {
        throw "Command failed with exit code ${commandExitCode}: $FilePath. Details: $commandLog"
    }
}

function Test-PythonReady {
    param(
        [Parameter(Mandatory = $true)][string]$PythonPath,
        [Parameter(Mandatory = $true)][string]$CheckCode
    )
    if (-not (Test-Path -LiteralPath $PythonPath)) {
        return $false
    }
    # PowerShell 5 turns native stderr into a terminating error when the
    # script-wide ErrorActionPreference is Stop. A missing optional package
    # is an expected "not ready" result here, not an installer failure.
    $previousErrorAction = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $checkOutput = & $PythonPath -c $CheckCode 2>&1
        $checkExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousErrorAction
    }
    return ($checkExitCode -eq 0)
}

function Install-GitHubSource {
    param(
        [Parameter(Mandatory = $true)][string]$Repository,
        [Parameter(Mandatory = $true)][string]$Branch,
        [Parameter(Mandatory = $true)][string]$TargetPath,
        [Parameter(Mandatory = $true)][string]$ReadyFile,
        [Parameter(Mandatory = $true)][string]$ArchiveName
    )
    $readyPath = Join-Path $TargetPath $ReadyFile
    if (Test-Path -LiteralPath $readyPath) {
        Write-Host "$Repository source is already installed; skipping its download." -ForegroundColor Green
        return
    }
    if (Test-Path -LiteralPath $TargetPath) {
        throw "Source target folder exists but is incomplete: $TargetPath"
    }

    $archive = Join-Path $downloadRoot $ArchiveName
    $extractRoot = Join-Path $downloadRoot ([IO.Path]::GetFileNameWithoutExtension($ArchiveName) + "-extracted")
    if (-not (Test-Path -LiteralPath $archive)) {
        Write-Host "Downloading $Repository source..." -ForegroundColor Yellow
        Invoke-WebRequest -UseBasicParsing `
            -Uri "https://codeload.github.com/$Repository/zip/refs/heads/$Branch" `
            -OutFile $archive
    }
    if (Test-Path -LiteralPath $extractRoot) {
        Remove-Item -LiteralPath $extractRoot -Recurse -Force
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $extractRoot -Force
    $sourceRoot = Get-ChildItem -LiteralPath $extractRoot -Directory | Select-Object -First 1
    if (-not $sourceRoot -or -not (Test-Path -LiteralPath (Join-Path $sourceRoot.FullName $ReadyFile))) {
        throw "Downloaded $Repository source archive is incomplete."
    }
    Copy-Item -LiteralPath $sourceRoot.FullName -Destination $TargetPath -Recurse
    if (-not (Test-Path -LiteralPath $readyPath)) {
        throw "$Repository source installation did not complete: $TargetPath"
    }
}

Start-Transcript -Path $logPath -Append | Out-Null
try {
    Write-Host "Seedance Digital Human AI Components Installer" -ForegroundColor Green
    Write-Host "This installs local Python, F5-TTS, MuseTalk, EchoMimicV3 Flash, WanGP and LongCat Avatar 1.5 Pro."
    Write-Host "The complete AI download is large and can take a long time. Existing and partial files are reused."

    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $pythonInstaller = Join-Path $downloadRoot "python-3.10.11-amd64.exe"
        if (-not (Test-Path -LiteralPath $pythonInstaller)) {
            Write-Host "Downloading Python 3.10.11 from python.org..." -ForegroundColor Yellow
            Invoke-WebRequest -UseBasicParsing `
                -Uri "https://www.python.org/ftp/python/3.10.11/python-3.10.11-amd64.exe" `
                -OutFile $pythonInstaller
        }
        $installArguments = "/quiet InstallAllUsers=0 Include_pip=1 Include_launcher=0 Include_test=0 PrependPath=0 Shortcuts=0 TargetDir=`"$pythonRoot`""
        $process = Start-Process -FilePath $pythonInstaller -ArgumentList $installArguments -Wait -PassThru
        if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $pythonExe)) {
            throw "Python 3.10 installation failed with exit code $($process.ExitCode)."
        }
    }

    if (-not (Test-Path -LiteralPath $wanBootstrapPython)) {
        $wanPythonInstaller = Join-Path $downloadRoot "python-3.11.9-amd64.exe"
        if (-not (Test-Path -LiteralPath $wanPythonInstaller)) {
            Write-Host "Downloading Python 3.11.9 for the Pro avatar engine..." -ForegroundColor Yellow
            Invoke-WebRequest -UseBasicParsing `
                -Uri "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe" `
                -OutFile $wanPythonInstaller
        }
        $wanInstallArguments = "/quiet InstallAllUsers=0 Include_pip=1 Include_launcher=0 Include_test=0 PrependPath=0 Shortcuts=0 TargetDir=`"$wanBootstrapRoot`""
        $wanInstallProcess = Start-Process -FilePath $wanPythonInstaller -ArgumentList $wanInstallArguments -Wait -PassThru
        if ($wanInstallProcess.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $wanBootstrapPython)) {
            throw "Python 3.11 installation for WanGP failed with exit code $($wanInstallProcess.ExitCode)."
        }
    }

    $f5Ready = Test-PythonReady -PythonPath $f5Python -CheckCode "import torch,f5_tts; assert torch.cuda.is_available()"
    if (-not $f5Ready) {
        if (-not (Test-Path -LiteralPath $f5Python)) {
            Run-Checked -FilePath $pythonExe -ArgumentList @("-m", "venv", $f5Venv)
        }
        Run-Checked -FilePath $f5Python -ArgumentList @("-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel")
        Run-Checked -FilePath $f5Python -ArgumentList @("-m", "pip", "install", "--upgrade", "torch", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cu121", "--retries", "20", "--timeout", "60", "--resume-retries", "20")
        Run-Checked -FilePath $f5Python -ArgumentList @("-m", "pip", "install", "--upgrade", "f5-tts", "--retries", "20", "--timeout", "60", "--resume-retries", "20")
    }
    else {
        Write-Host "F5-TTS is already installed; skipping its downloads." -ForegroundColor Green
    }
    Run-Checked -FilePath $f5Python -ArgumentList @("-c", "import torch,f5_tts; print('F5-TTS OK'); print('CUDA:',torch.cuda.is_available()); print('GPU:',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')")

    $f5ModelCache = Join-Path $studio "models\f5-huggingface"
    New-Item -ItemType Directory -Force -Path $f5ModelCache | Out-Null
    $f5Checkpoint = Get-ChildItem -LiteralPath $f5ModelCache -File -Filter "model_1250000.safetensors" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    $vocosCheckpoint = Get-ChildItem -LiteralPath $f5ModelCache -File -Filter "pytorch_model.bin" -Recurse -ErrorAction SilentlyContinue | Where-Object { $_.FullName -match "vocos" } | Select-Object -First 1
    if (-not $f5Checkpoint -or -not $vocosCheckpoint) {
        $env:HF_HUB_DISABLE_XET = "1"
        $env:HF_HUB_DOWNLOAD_TIMEOUT = "60"
        $env:MPLCONFIGDIR = Join-Path $studio "models\matplotlib-cache"
        New-Item -ItemType Directory -Force -Path $env:MPLCONFIGDIR | Out-Null
        Run-Checked -FilePath $f5Python -ArgumentList @("-c", "from f5_tts.api import F5TTS; F5TTS(model='F5TTS_v1_Base',device='cuda',hf_cache_dir=r'$f5ModelCache'); print('F5-TTS voice model and Vocos OK')")
    }
    else {
        Write-Host "F5-TTS voice model weights are already installed; skipping their downloads." -ForegroundColor Green
    }

    Install-GitHubSource `
        -Repository "TMElyralab/MuseTalk" `
        -Branch "main" `
        -TargetPath $museRoot `
        -ReadyFile "scripts\inference.py" `
        -ArchiveName "MuseTalk-main.zip"

    if (-not (Test-Path -LiteralPath $musePython)) {
        Run-Checked -FilePath $pythonExe -ArgumentList @("-m", "venv", $museVenv)
    }
    Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel")
    $museTorchReady = Test-PythonReady -PythonPath $musePython -CheckCode "import torch,torchvision,torchaudio; assert torch.cuda.is_available()"
    if (-not $museTorchReady) {
        # Reuse the CUDA 12.1 Torch wheel already cached while installing F5-TTS.
        # MuseTalk does not pin Torch in requirements.txt and works with this matched trio.
        Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "torch==2.5.1+cu121", "torchvision==0.20.1+cu121", "torchaudio==2.5.1+cu121", "--index-url", "https://download.pytorch.org/whl/cu121", "--retries", "20", "--timeout", "60", "--resume-retries", "20")
    }
    else {
        Write-Host "MuseTalk CUDA PyTorch is already installed; skipping its downloads." -ForegroundColor Green
    }
    Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "-r", (Join-Path $museRoot "requirements.txt"))
    $mmlabReady = Test-PythonReady -PythonPath $musePython -CheckCode "import mmcv,mmengine,mmdet,mmpose; assert mmcv.__version__.startswith('2.0.')"
    if (-not $mmlabReady) {
        # The upstream requirements.txt omits the MMLab packages used by
        # MuseTalk preprocessing. mmcv-lite supplies the APIs required by
        # RTMPose on Windows without compiling CUDA/C++ operators locally.
        # Chumpy's legacy setup imports pip and therefore must be built
        # outside pip's isolated build environment.
        Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "chumpy==0.70", "--no-build-isolation", "--no-cache-dir", "--retries", "20", "--timeout", "60")
        Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "mmengine==0.10.7", "mmcv-lite==2.0.1", "mmdet==3.1.0", "mmpose==1.1.0", "--retries", "20", "--timeout", "60", "--resume-retries", "20")
    }
    else {
        Write-Host "MuseTalk MMLab dependencies are already installed; skipping their downloads." -ForegroundColor Green
    }
    # Keep the Hub client compatible with transformers 4.39.2. Version 1.x
    # breaks that dependency and its Xet transport stalled at zero bytes here.
    Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "--upgrade", "huggingface_hub==0.30.2")

    # MMPose 1.1 imports pkg_resources, which was removed from newer
    # setuptools releases. Restore the Python-bundled compatible wheel
    # offline after all dependency installation steps.
    if (-not (Test-Path -LiteralPath $bundledSetuptools)) {
        throw "Bundled setuptools compatibility wheel is missing: $bundledSetuptools"
    }
    Run-Checked -FilePath $musePython -ArgumentList @("-m", "pip", "install", "--no-index", "--force-reinstall", $bundledSetuptools)

    # YAPF 0.43 can loop forever while writing its optional grammar pickle on
    # Windows. MMEngine only needs the in-memory grammar, so disable the two
    # cache writes. This makes MMPose startup deterministic after reinstall.
    $yapfPygram = Join-Path $museVenv "Lib\site-packages\yapf_third_party\_ylib2to3\pygram.py"
    if (Test-Path -LiteralPath $yapfPygram) {
        $yapfSource = [System.IO.File]::ReadAllText($yapfPygram)
        $yapfSource = $yapfSource.Replace("driver.load_grammar(_GRAMMAR_FILE)", "driver.load_grammar(_GRAMMAR_FILE, save=False)")
        $yapfSource = $yapfSource.Replace("driver.load_grammar(_PATTERN_GRAMMAR_FILE)", "driver.load_grammar(_PATTERN_GRAMMAR_FILE, save=False)")
        [System.IO.File]::WriteAllText($yapfPygram, $yapfSource, [System.Text.UTF8Encoding]::new($false))
    }

    $modelsRoot = Join-Path $museRoot "models"
    $modelDownloader = Join-Path $studio "download_musetalk_models.py"
    if (-not (Test-Path -LiteralPath $modelDownloader)) {
        throw "MuseTalk model downloader is missing: $modelDownloader"
    }
    New-Item -ItemType Directory -Force -Path $modelsRoot | Out-Null
    $env:HF_HUB_DISABLE_XET = "1"
    $env:HF_HUB_DOWNLOAD_TIMEOUT = "45"
    $env:HF_HUB_ETAG_TIMEOUT = "20"
    Run-Checked -FilePath $musePython -ArgumentList @($modelDownloader, "--models-dir", $modelsRoot)
    Run-Checked -FilePath $musePython -ArgumentList @("-c", "from pathlib import Path; import torch,transformers,huggingface_hub,mmcv,mmengine,mmdet,mmpose; root=Path(r'$modelsRoot'); required=['musetalkV15/unet.pth','musetalkV15/musetalk.json','sd-vae/config.json','sd-vae/diffusion_pytorch_model.bin','whisper/config.json','whisper/pytorch_model.bin','whisper/preprocessor_config.json','dwpose/dw-ll_ucoco_384.pth','face-parse-bisent/79999_iter.pth','face-parse-bisent/resnet18-5c106cde.pth']; missing=[p for p in required if not (root/p).is_file() or (root/p).stat().st_size==0]; assert not missing, 'Missing models: '+', '.join(missing); assert torch.cuda.is_available(); print('MuseTalk models and MMLab OK'); print('Hub:',huggingface_hub.__version__); print('Transformers:',transformers.__version__); print('MMLab:',mmcv.__version__,mmengine.__version__,mmdet.__version__,mmpose.__version__); print('CUDA:',torch.cuda.is_available()); print('GPU:',torch.cuda.get_device_name(0))")

    Write-Host ""
    Write-Host "Preparing EchoMimicV3 Flash body-motion engine..." -ForegroundColor Green
    Install-GitHubSource `
        -Repository "antgroup/echomimic_v3" `
        -Branch "main" `
        -TargetPath $echoRoot `
        -ReadyFile "src\wan_vae.py" `
        -ArchiveName "EchoMimicV3-main.zip"

    if (-not (Test-Path -LiteralPath (Join-Path $echoOverrideRoot "infer_flash.py"))) {
        throw "EchoMimicV3 RTX 3060 override is missing: $echoOverrideRoot"
    }
    Copy-Item -LiteralPath (Join-Path $echoOverrideRoot "infer_flash.py") -Destination (Join-Path $echoRoot "infer_flash.py") -Force
    Copy-Item -LiteralPath (Join-Path $echoOverrideRoot "config\config.yaml") -Destination (Join-Path $echoRoot "config\config.yaml") -Force

    if (-not (Test-Path -LiteralPath $echoPython)) {
        Run-Checked -FilePath $pythonExe -ArgumentList @("-m", "venv", $echoVenv)
    }
    $echoSitePackages = Join-Path $echoVenv "Lib\site-packages"
    New-Item -ItemType Directory -Force -Path $echoSitePackages | Out-Null
    [System.IO.File]::WriteAllText(
        (Join-Path $echoSitePackages "_musetalk_cuda_runtime.pth"),
        "../../../.venv-musetalk/Lib/site-packages`r`n",
        [System.Text.UTF8Encoding]::new($false)
    )
    Run-Checked -FilePath $echoPython -ArgumentList @("-m", "pip", "install", "--upgrade", "pip", "wheel")
    Run-Checked -FilePath $echoPython -ArgumentList @(
        "-m", "pip", "install",
        "numpy==1.26.4", "transformers==4.49.0", "diffusers==0.30.2",
        "moviepy==2.2.1", "decord==0.6.0", "pyloudnorm==0.2.0",
        "sentencepiece==0.2.2", "ftfy==6.3.1", "omegaconf", "einops",
        "safetensors", "librosa", "scikit-image", "opencv-python", "accelerate",
        "--retries", "20", "--timeout", "60", "--resume-retries", "20"
    )

    Write-Host ""
    Write-Host "Preparing WanGP / LongCat Avatar 1.5 Pro..." -ForegroundColor Green
    Install-GitHubSource `
        -Repository "DeepBeepMeep/Wan2GP" `
        -Branch "main" `
        -TargetPath $wanRoot `
        -ReadyFile "wgp.py" `
        -ArchiveName "Wan2GP-main.zip"

    $wanReady = (Test-Path -LiteralPath (Join-Path $wanRoot "wgp_config.json")) -and `
        (Test-PythonReady -PythonPath $wanPython -CheckCode "import torch; assert torch.cuda.is_available(); import huggingface_hub")
    if (-not $wanReady) {
        Run-Checked -FilePath $wanBootstrapPython `
            -ArgumentList @("setup.py", "install", "--env", "venv", "--auto") `
            -WorkingDirectory $wanRoot
    }
    else {
        Write-Host "WanGP CUDA environment is already installed; skipping dependency downloads." -ForegroundColor Green
    }

    $longcatDownloader = Join-Path $studio "download_longcat_models.py"
    if (-not (Test-Path -LiteralPath $longcatDownloader)) {
        throw "LongCat model downloader is missing: $longcatDownloader"
    }
    $env:HF_HUB_DISABLE_XET = "1"
    $env:HF_HUB_DOWNLOAD_TIMEOUT = "180"
    $env:HF_HUB_ETAG_TIMEOUT = "30"
    Run-Checked -FilePath $wanPython -ArgumentList @($longcatDownloader, "--wangp-root", $wanRoot)
    Run-Checked -FilePath $wanPython -ArgumentList @(
        "-c",
        "from pathlib import Path; import torch; root=Path(r'$wanRoot'); required={'ckpts/longcat_avatar_v1_5_quanto_bf16_int8.safetensors':14000000000,'loras/longcat_avatar_v1_5/dmd_lora.safetensors':2000000000,'ckpts/umt5-xxl/models_t5_umt5-xxl-enc-quanto_int8.safetensors':1000000000,'ckpts/whisper-large-v3/model.safetensors':1000000000,'ckpts/Wan2.1_VAE_bf16.safetensors':100000000}; bad=[p for p,n in required.items() if not (root/p).is_file() or (root/p).stat().st_size<n]; assert not bad, 'Missing/incomplete: '+', '.join(bad); assert torch.cuda.is_available(); print('LongCat Avatar 1.5 Pro core models OK'); print('GPU:',torch.cuda.get_device_name(0))"
    )

    $echoDownloader = Join-Path $studio "download_echomimic_models.py"
    if (-not (Test-Path -LiteralPath $echoDownloader)) {
        throw "EchoMimicV3 model downloader is missing: $echoDownloader"
    }
    New-Item -ItemType Directory -Force -Path $echoModelRoot | Out-Null
    $env:HF_HUB_DISABLE_XET = "1"
    $env:HF_HUB_DOWNLOAD_TIMEOUT = "120"
    $env:HF_HUB_ETAG_TIMEOUT = "30"
    Run-Checked -FilePath $echoPython -ArgumentList @($echoDownloader, "--models-dir", $echoModelRoot)
    Run-Checked -FilePath $echoPython -ArgumentList @(
        "-c",
        "from pathlib import Path; import torch; root=Path(r'$echoModelRoot'); required={'Wan2.1-Fun-V1.1-1.3B-InP/Wan2.1_VAE.pth':500_000_000,'Wan2.1-Fun-V1.1-1.3B-InP/models_t5_umt5-xxl-enc-bf16.pth':11_000_000_000,'Wan2.1-Fun-V1.1-1.3B-InP/models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth':4_700_000_000,'EchoMimicV3/echomimicv3-flash-pro/diffusion_pytorch_model.safetensors':3_700_000_000,'chinese-wav2vec2-base/pytorch_model.bin':350_000_000}; bad=[p for p,n in required.items() if not (root/p).is_file() or (root/p).stat().st_size<n]; assert not bad, 'Missing/incomplete: '+', '.join(bad); assert torch.cuda.is_available(); print('EchoMimicV3 Flash OK'); print('GPU:',torch.cuda.get_device_name(0))"
    )

    Write-Host ""
    Write-Host "All requested components were installed." -ForegroundColor Green
    Write-Host "Restart Digital Human Studio so it can detect the new environments."
    if (-not $NonInteractive) {
        [System.Windows.Forms.MessageBox]::Show(
            "F5-TTS, MuseTalk, EchoMimicV3 and LongCat Avatar 1.5 Pro were installed. Restart Avatar Studio V3.",
            "Avatar Studio V3"
        ) | Out-Null
    }
}
catch {
    Write-Host ""
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ("Installation log: " + $logPath) -ForegroundColor Yellow
    if (-not $NonInteractive) {
        [System.Windows.Forms.MessageBox]::Show(
            "Installation did not finish. Check voice-studio\install-ai-components.log.",
            "Avatar Studio V3"
        ) | Out-Null
    }
}
finally {
    Stop-Transcript | Out-Null
    if (-not $NonInteractive) {
        Read-Host "Press Enter to close"
    }
}
