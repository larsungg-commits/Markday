$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ReleaseDir = Split-Path -Parent $ScriptDir
$RootDir = Split-Path -Parent $ReleaseDir
$VenvPy = Join-Path $RootDir ".venv\Scripts\python.exe"
$WorkDir = Join-Path $env:TEMP "markday_pyi_work"
$DistAppDir = Join-Path $ReleaseDir "Markday"
$SpecFile = Join-Path $ScriptDir "markday.spec"
$IssFile = Join-Path $ScriptDir "markday_setup.iss"
$PortableZip = Join-Path $ReleaseDir "Markday_Portable.zip"
$SetupExe = Join-Path $ReleaseDir "Markday_Setup.exe"

Write-Host "[1/6] Building web bundle (web/index.html)..." -ForegroundColor Cyan
& $VenvPy (Join-Path $RootDir "core\web_builder.py")
if ($LASTEXITCODE -ne 0) { throw "web_builder.py failed" }

Write-Host "[2/6] Running unit tests..." -ForegroundColor Cyan
& $VenvPy -m unittest discover -s (Join-Path $RootDir "tests") -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed" }

Write-Host "[3/6] Cleaning temporary build directories..." -ForegroundColor Cyan
if (Test-Path $WorkDir) { Remove-Item -Recurse -Force $WorkDir }
if (Test-Path $DistAppDir) { Remove-Item -Recurse -Force $DistAppDir }
if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }
if (Test-Path $SetupExe) { Remove-Item -Force $SetupExe }
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null

Write-Host "[4/6] Packaging standalone app with PyInstaller..." -ForegroundColor Cyan
& $VenvPy -m PyInstaller --noconfirm --clean --distpath $ReleaseDir --workpath $WorkDir $SpecFile
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

if (Test-Path (Join-Path $DistAppDir "Personal")) {
    throw "SECURITY ABORT: Personal/ folder leaked into release directory!"
}
if (Test-Path (Join-Path $DistAppDir "data")) {
    throw "SECURITY ABORT: data/ folder leaked into release directory!"
}

Write-Host "[5/6] Creating portable ZIP archive..." -ForegroundColor Cyan
Compress-Archive -Path $DistAppDir -DestinationPath $PortableZip -CompressionLevel Optimal

Write-Host "[6/6] Compiling Windows Installer (Inno Setup 6)..." -ForegroundColor Cyan
$IsccCandidates = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
    $Cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($Cmd) { $Iscc = $Cmd.Source }
}
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) not found!" }

& $Iscc $IssFile
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed" }

# Clean up intermediate directories so release/ stays tidy
if (Test-Path $WorkDir) { Remove-Item -Recurse -Force $WorkDir }
if (Test-Path $DistAppDir) { Remove-Item -Recurse -Force $DistAppDir }

Write-Host ""
Write-Host "Build completed successfully:" -ForegroundColor Green
Get-Item $SetupExe, $PortableZip | ForEach-Object {
    $mb = [math]::Round($_.Length / 1MB, 2)
    Write-Host ("  {0} ({1} MB)" -f $_.FullName, $mb)
}
