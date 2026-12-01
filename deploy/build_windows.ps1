# BORAN — Windows .exe ve Inno Setup kurulum paketi derleme scripti
# PowerShell'de repo kokunden calistir: .\deploy\build_windows.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== 1/2: PyInstaller ile BORAN.exe derleniyor ==" -ForegroundColor Cyan
python -m pip install -q pyinstaller
python -m PyInstaller --clean --noconfirm deploy\boran.spec

if (-not (Test-Path "$Root\dist\BORAN\BORAN.exe")) {
    throw "dist\BORAN\BORAN.exe olusturulamadi!"
}

Write-Host "== 2/2: Inno Setup ile BORAN-Windows-Setup.exe olusturuluyor ==" -ForegroundColor Cyan
$IsccAdaylar = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccAdaylar | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($Iscc) {
    & $Iscc "$Root\deploy\boran_setup.iss"
    Write-Host "[TAMAM] Kurulum dosyasi: $Root\deploy\output\BORAN-Windows-Setup.exe" -ForegroundColor Green
} else {
    Write-Host "[UYARI] Inno Setup 6 bulunamadi. dist\BORAN\BORAN.exe hazir; kurulum sihirbazi icin Inno Setup 6 kurup tekrar calistirin." -ForegroundColor Yellow
}
