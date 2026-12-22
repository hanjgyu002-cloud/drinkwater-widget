#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "[1/4] Preparing Python virtual environment..."
python3 -m venv .venv_mac
source .venv_mac/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller

echo "[2/4] Building macOS .icns icon..."
ICON_ARG=""
if [[ -f "app_icon.png" ]] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  rm -rf app_icon.iconset
  mkdir -p app_icon.iconset
  for sz in 16 32 128 256; do
    sips -z "$sz" "$sz" app_icon.png --out "app_icon.iconset/icon_${sz}x${sz}.png" >/dev/null
    sz2=$((sz * 2))
    sips -z "$sz2" "$sz2" app_icon.png --out "app_icon.iconset/icon_${sz}x${sz}@2x.png" >/dev/null
  done
  iconutil -c icns app_icon.iconset -o app_icon.icns
  rm -rf app_icon.iconset
  ICON_ARG="--icon app_icon.icns"
fi

echo "[3/4] Building WaterWidget.app..."
python -m PyInstaller \
  --windowed \
  --onedir \
  --noconfirm \
  --clean \
  --name WaterWidget \
  $ICON_ARG \
  --add-data "characters:characters" \
  --exclude-module numpy \
  --exclude-module scipy \
  --exclude-module pandas \
  --exclude-module tkinter \
  --exclude-module PIL \
  main.py

echo "[4/4] Packaging WaterWidget_Mac.dmg..."
rm -rf dist/dmg_stage dist/WaterWidget_Mac.dmg
mkdir -p dist/dmg_stage
cp -R dist/WaterWidget.app dist/dmg_stage/
ln -s /Applications dist/dmg_stage/Applications

hdiutil create \
  -volname "WaterWidget" \
  -srcfolder dist/dmg_stage \
  -ov \
  -format UDZO \
  dist/WaterWidget_Mac.dmg

rm -rf dist/dmg_stage
echo "Done: dist/WaterWidget_Mac.dmg"
