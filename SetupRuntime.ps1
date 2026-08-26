param([switch]$NonInteractive)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$runtime = Join-Path $root "runtime"
$download = Join-Path $runtime "downloads"
$nodeExe = Join-Path $runtime "node.exe"
$ffmpegRoot = Join-Path $runtime "ffmpeg"
$ffmpegExe = Join-Path $ffmpegRoot "bin\ffmpeg.exe"
$ffprobeExe = Join-Path $ffmpegRoot "bin\ffprobe.exe"

New-Item -ItemType Directory -Force -Path $runtime, $download | Out-Null
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

try {
    if (-not (Test-Path -LiteralPath $nodeExe)) {
        $nodeVersion = "v24.15.0"
        $nodeZip = Join-Path $download "node-$nodeVersion-win-x64.zip"
        $nodeExtract = Join-Path $download "node-$nodeVersion"
        if (-not (Test-Path -LiteralPath $nodeZip)) {
            Write-Host "Downloading portable Node.js $nodeVersion..." -ForegroundColor Cyan
            Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/$nodeVersion/node-$nodeVersion-win-x64.zip" -OutFile $nodeZip
        }
        if (Test-Path -LiteralPath $nodeExtract) { Remove-Item -LiteralPath $nodeExtract -Recurse -Force }
        Expand-Archive -LiteralPath $nodeZip -DestinationPath $nodeExtract -Force
        $downloadedNode = Get-ChildItem -LiteralPath $nodeExtract -Recurse -File -Filter "node.exe" | Select-Object -First 1
        if (-not $downloadedNode) { throw "Portable Node.js archive is incomplete." }
        Copy-Item -LiteralPath $downloadedNode.FullName -Destination $nodeExe -Force
    }

    if (-not (Test-Path -LiteralPath $ffmpegExe) -or -not (Test-Path -LiteralPath $ffprobeExe)) {
        $ffmpegZip = Join-Path $download "ffmpeg-release-essentials.zip"
        $ffmpegExtract = Join-Path $download "ffmpeg-extracted"
        Write-Host "Downloading FFmpeg essentials build..." -ForegroundColor Cyan
        Invoke-WebRequest -UseBasicParsing -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $ffmpegZip
        if (Test-Path -LiteralPath $ffmpegExtract) { Remove-Item -LiteralPath $ffmpegExtract -Recurse -Force }
        Expand-Archive -LiteralPath $ffmpegZip -DestinationPath $ffmpegExtract -Force
        $downloadedFfmpeg = Get-ChildItem -LiteralPath $ffmpegExtract -Recurse -File -Filter "ffmpeg.exe" | Select-Object -First 1
        if (-not $downloadedFfmpeg) { throw "FFmpeg archive is incomplete." }
        $distributionRoot = Split-Path -Parent (Split-Path -Parent $downloadedFfmpeg.FullName)
        if (Test-Path -LiteralPath $ffmpegRoot) { Remove-Item -LiteralPath $ffmpegRoot -Recurse -Force }
        Copy-Item -LiteralPath $distributionRoot -Destination $ffmpegRoot -Recurse -Force
    }

    if (-not (Test-Path -LiteralPath $nodeExe)) { throw "Node.js runtime is missing after setup." }
    if (-not (Test-Path -LiteralPath $ffmpegExe) -or -not (Test-Path -LiteralPath $ffprobeExe)) { throw "FFmpeg runtime is missing after setup." }
    Write-Host "Avatar Studio portable runtime is ready." -ForegroundColor Green
    if (-not $NonInteractive) { Read-Host "Press Enter to close" }
    exit 0
}
catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if (-not $NonInteractive) { Read-Host "Press Enter to close" }
    exit 1
}
