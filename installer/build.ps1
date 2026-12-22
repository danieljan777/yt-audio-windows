# Buduje dist\yt-audio-setup-*.exe. Uruchom w folderze projektu:
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # bez tego pobieranie w PowerShell 5 jest bardzo wolne

$root = Split-Path $PSScriptRoot -Parent
$build = "$root\build"
$dl = "$build\downloads"
$app = "$build\app"

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what - blad $LASTEXITCODE" } }

function Download($url, $name) {
    Write-Host "pobieram $name"
    Invoke-WebRequest -UseBasicParsing $url -OutFile "$dl\$name"
}

function Verify($name, $sums) {
    $hash = (Get-FileHash "$dl\$name" -Algorithm SHA256).Hash
    if (-not (Select-String -Path "$dl\$sums" -SimpleMatch $hash -Quiet)) { throw "$name - zla suma SHA256" }
}

$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'brak Inno Setup: winget install --exact --id JRSoftware.InnoSetup --version 6.7.3' }

if (Test-Path $build) { Remove-Item $build -Recurse -Force }
New-Item -ItemType Directory -Force $dl, "$app\python", "$app\tools", "$app\licenses" | Out-Null

# --- Python (ta sama wersja, ktora instaluje pakiety) ---
$version = & py -3.13 -c "import platform; print(platform.python_version())"
Check 'py -3.13'
Download "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip" 'python.zip'
Expand-Archive "$dl\python.zip" "$app\python" -Force
if ((Get-AuthenticodeSignature "$app\python\python.exe").Status -ne 'Valid') { throw 'python.exe bez poprawnego podpisu' }
# wlacza site-packages i dodaje folder aplikacji (..) do sys.path
Set-Content "$app\python\python313._pth" -Encoding ascii -Value 'python313.zip', '.', 'Lib\site-packages', '..', 'import site'
& py -3.13 -m pip install --disable-pip-version-check --target "$app\python\Lib\site-packages" pip -r "$root\requirements.txt"
Check 'pip install'

# --- ffmpeg ---
$ffmpeg = 'ffmpeg-master-latest-win64-gpl-shared.zip'
$release = 'https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest'
Download "$release/$ffmpeg" $ffmpeg
Download "$release/checksums.sha256" 'ffmpeg.sha256'
Verify $ffmpeg 'ffmpeg.sha256'
Expand-Archive "$dl\$ffmpeg" "$dl\ffmpeg" -Force
$folder = (Get-ChildItem "$dl\ffmpeg" -Directory | Select-Object -First 1).FullName
Copy-Item "$folder\bin\ffmpeg.exe", "$folder\bin\ffprobe.exe", "$folder\bin\*.dll" "$app\tools"
Copy-Item "$folder\LICENSE.txt" "$app\licenses\ffmpeg.txt"

# --- deno ---
$deno = 'deno-x86_64-pc-windows-msvc.zip'
$release = 'https://github.com/denoland/deno/releases/latest/download'
Download "$release/$deno" $deno
Download "$release/$deno.sha256sum" 'deno.sha256'
Verify $deno 'deno.sha256'
Expand-Archive "$dl\$deno" "$app\tools" -Force
Download 'https://raw.githubusercontent.com/denoland/deno/main/LICENSE.md' 'deno-license.md'
Copy-Item "$dl\deno-license.md" "$app\licenses\deno.md"

# --- aplikacja ---
Copy-Item "$root\*.py" $app
Copy-Item "$root\static" $app -Recurse

# --- sprawdzenie zlozonej aplikacji, zanim powstanie instalator ---
$python = "$app\python\python.exe"
& $python -B -c "import sys, tray; tray.draw_icon().save(sys.argv[1], sizes=[(16,16),(32,32),(48,48),(64,64)])" "$app\yt-audio.ico"
Check 'ikona'
& $python -B -c "import app, tray, account, pip, config, webview, clr; print(config.tool_options())"
Check 'import aplikacji'
$output = & "$app\tools\ffmpeg.exe" -hide_banner -version
Check 'ffmpeg'
$output[0]
$output = & "$app\tools\deno.exe" --version
Check 'deno'
$output[0]

& $iscc "$root\installer\yt-audio.iss"
Check 'ISCC'
Get-ChildItem "$root\dist\*.exe" | Select-Object Name, @{n='MB'; e={[math]::Round($_.Length / 1MB)}}
