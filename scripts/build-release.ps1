param([string]$Configuration = "Release")

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$build = Join-Path $root "build"
$stage = Join-Path $build "Avatar-Studio-V3-win-x64"
$dist = Join-Path $root "dist"
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if (-not (Test-Path -LiteralPath $csc)) { throw "64-bit .NET Framework C# compiler was not found: $csc" }
if (Test-Path -LiteralPath $build) { Remove-Item -LiteralPath $build -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage, $dist | Out-Null

$references = @(
    "/reference:System.dll",
    "/reference:System.Core.dll",
    "/reference:System.Windows.Forms.dll",
    "/reference:System.Web.Extensions.dll",
    "/reference:System.IO.Compression.dll",
    "/reference:System.IO.Compression.FileSystem.dll"
)

function Build-WinExe {
    param([string]$Source, [string]$Output)
    & $csc /nologo /target:winexe /platform:anycpu /optimize+ @references "/out:$Output" $Source
    if ($LASTEXITCODE -ne 0) { throw "C# build failed: $Source" }
}

Build-WinExe -Source (Join-Path $root "launcher\AvatarStudio.cs") -Output (Join-Path $stage "AvatarStudio.exe")
Build-WinExe -Source (Join-Path $root "launcher\AvatarStudioUpdater.cs") -Output (Join-Path $stage "AvatarStudioUpdater.exe")
Build-WinExe -Source (Join-Path $root "installer\AvatarStudioSetup.cs") -Output (Join-Path $dist "AvatarStudioSetup.exe")

$rootFiles = @(
    "avatar-server.js", "digital-human.html", "digital-human.css", "digital-human.js",
    "version.json", "SetupRuntime.ps1", "InstallDigitalHumanAI.ps1", "安装数字人AI组件.cmd",
    "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md"
)
foreach ($file in $rootFiles) { Copy-Item -LiteralPath (Join-Path $root $file) -Destination $stage -Force }

New-Item -ItemType Directory -Force -Path `
    (Join-Path $stage "voice-studio"), `
    (Join-Path $stage "overrides\EchoMimicV3\config") | Out-Null
Copy-Item -LiteralPath (Join-Path $root "voice-studio\digital_human_pipeline.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "voice-studio\select_avatar_reference.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "voice-studio\download_musetalk_models.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "voice-studio\download_echomimic_models.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "voice-studio\download_longcat_models.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "voice-studio\wangp_avatar_worker.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "voice-studio\run_installer_command.py") -Destination (Join-Path $stage "voice-studio") -Force
Copy-Item -LiteralPath (Join-Path $root "overrides\EchoMimicV3\infer_flash.py") -Destination (Join-Path $stage "overrides\EchoMimicV3") -Force
Copy-Item -LiteralPath (Join-Path $root "overrides\EchoMimicV3\config\config.yaml") -Destination (Join-Path $stage "overrides\EchoMimicV3\config") -Force

$zip = Join-Path $dist "Avatar-Studio-V3-win-x64.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zip -CompressionLevel Optimal

Add-Type -AssemblyName System.IO.Compression.FileSystem
$forbiddenPrefixes = @(
    "voice-studio/models/", "voice-studio/jobs/", "voice-studio/output/",
    "voice-studio/cache/", "voice-studio/backups/", "voice-studio/downloads/",
    "voice-studio/.venv", "voice-studio/engines/", "voice-studio/runtime/",
    "data-location.txt"
)
$archive = [IO.Compression.ZipFile]::OpenRead($zip)
try {
    foreach ($entry in $archive.Entries) {
        $relative = $entry.FullName.Replace("\", "/").TrimStart("/")
        foreach ($prefix in $forbiddenPrefixes) {
            if ($relative.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
                throw "Release package contains protected user or AI data: $relative"
            }
        }
    }
}
finally {
    $archive.Dispose()
}

$releaseFiles = @((Join-Path $dist "AvatarStudioSetup.exe"), $zip)
$hashLines = foreach ($releaseFile in $releaseFiles) {
    $hash = Get-FileHash -Algorithm SHA256 -LiteralPath $releaseFile
    "$($hash.Hash.ToLowerInvariant())  $([IO.Path]::GetFileName($releaseFile))"
}
[IO.File]::WriteAllText(
    (Join-Path $dist "SHA256SUMS.txt"),
    (($hashLines -join "`r`n") + "`r`n"),
    [Text.UTF8Encoding]::new($false)
)
Write-Host "Release package built: $zip" -ForegroundColor Green
