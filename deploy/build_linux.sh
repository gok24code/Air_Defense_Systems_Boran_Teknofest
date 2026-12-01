#!/usr/bin/env bash
# BORAN — Linux derleme ve kurulum/kisayol scripti
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "== 1/2: PyInstaller ile Linux paketi derleniyor =="
python3 -m pip install -q pyinstaller
python3 -m PyInstaller --clean --noconfirm deploy/boran.spec

OUT_DIR="$ROOT/deploy/output/BORAN-Linux"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
cp -R "$ROOT/dist/BORAN" "$OUT_DIR/app"

cat > "$OUT_DIR/install.sh" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail

SRC="$(cd "$(dirname "$0")/app" && pwd)"
DEFAULT_DIR="$HOME/.local/share/BORAN"
read -r -p "Kurulum klasoru [$DEFAULT_DIR]: " TARGET_DIR
TARGET_DIR="${TARGET_DIR:-$DEFAULT_DIR}"

mkdir -p "$TARGET_DIR"
cp -R "$SRC"/. "$TARGET_DIR/"
chmod +x "$TARGET_DIR/BORAN"

DESKTOP_FILE="$HOME/.local/share/applications/boran.desktop"
mkdir -p "$(dirname "$DESKTOP_FILE")"
cat > "$DESKTOP_FILE" << DESK
[Desktop Entry]
Name=BORAN
Comment=Teknofest Hava Savunma Sistemi
Exec="$TARGET_DIR/BORAN"
Terminal=false
Type=Application
Categories=Utility;Science;
DESK

if [[ -d "$HOME/Desktop" ]]; then
  cp "$DESKTOP_FILE" "$HOME/Desktop/BORAN.desktop"
  chmod +x "$HOME/Desktop/BORAN.desktop"
fi

echo "[TAMAM] BORAN kuruldu -> $TARGET_DIR"
echo "Veri dizini: $HOME/Documents/BORAN/"
EOF

chmod +x "$OUT_DIR/install.sh"

echo "== 2/2: Arsiv olusturuluyor =="
tar -czf "$ROOT/deploy/output/BORAN-Linux.tar.gz" -C "$ROOT/deploy/output" BORAN-Linux
echo "[TAMAM] Linux paketi: $ROOT/deploy/output/BORAN-Linux.tar.gz"
