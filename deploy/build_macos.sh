#!/usr/bin/env bash
# BORAN — macOS .app ve .dmg derleme scripti
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "== 1/2: PyInstaller ile BORAN.app derleniyor =="
python3 -m pip install -q pyinstaller
python3 -m PyInstaller --clean --noconfirm deploy/boran.spec

APP_PATH="$ROOT/dist/BORAN.app"
if [[ ! -d "$APP_PATH" ]]; then
  echo "[HATA] BORAN.app olusturulamadi!"
  exit 1
fi

echo "== 2/2: BORAN-macOS.dmg olusturuluyor =="
mkdir -p "$ROOT/deploy/output"
DMG_STAGING="$ROOT/deploy/output/dmg_staging"
rm -rf "$DMG_STAGING"
mkdir -p "$DMG_STAGING"
cp -R "$APP_PATH" "$DMG_STAGING/"
ln -s /Applications "$DMG_STAGING/Applications"

DMG_OUT="$ROOT/deploy/output/BORAN-macOS.dmg"
rm -f "$DMG_OUT"
hdiutil create -volname "BORAN" -srcfolder "$DMG_STAGING" -ov -format UDZO "$DMG_OUT"
rm -rf "$DMG_STAGING"

echo ""
echo "[TAMAM] Uygulama : $APP_PATH"
echo "[TAMAM] DMG Imaj : $DMG_OUT"
echo "Not: Model (best.pt), kalibrasyon ve perflog verileri ~/Documents/BORAN/ altinda saklanir."
