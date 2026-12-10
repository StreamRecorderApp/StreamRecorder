#!/usr/bin/env bash
# Compila StreamRecorder para macOS (Apple Silicon) sin usar GitHub Actions.
#
# Uso, en el Mac:
#   git clone https://github.com/StreamRecorderApp/StreamRecorder.git
#   cd StreamRecorder
#   bash packaging/macos/build.sh            # .app + .zip (sin .dmg)
#   bash packaging/macos/build.sh --dmg      # intenta también el .dmg
#
# El .dmg usa hdiutil, que en macOS nuevos está obsoleto y puede fallar; el .zip
# del .app funciona igual para instalar a mano (se descomprime y se arrastra a
# Aplicaciones). Los instaladores quedan en dist-macos/.
#
# Firma del actualizador (opcional): si tienes la clave privada que usa el CI,
#   export TAURI_SIGNING_PRIVATE_KEY="$(cat ~/.tauri/streamrecorder.key)"
#   export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="..."
# y se genera también el .app.tar.gz con su .sig para las actualizaciones.
set -euo pipefail

cd "$(dirname "$0")/../.."
ROOT="$(pwd)"
OUT="$ROOT/dist-macos"
TRIPLE="aarch64-apple-darwin"
WITH_DMG=0
for arg in "$@"; do
  [ "$arg" = "--dmg" ] && WITH_DMG=1
done

fail() { echo "[X] $1" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

[ "$(uname -s)" = "Darwin" ] || fail "Esto hay que ejecutarlo en macOS."
[ "$(uname -m)" = "arm64" ] || echo "[!] Aviso: no parece un Mac Apple Silicon ($(uname -m))."

xcode-select -p >/dev/null 2>&1 || fail "Faltan las herramientas de Xcode: xcode-select --install"
have node    || fail "Falta Node 20+: brew install node"
have cargo   || fail "Falta Rust: curl https://sh.rustup.rs -sSf | sh"
have python3 || fail "Falta Python 3.12+: brew install python"

echo "== 1/4: dependencias de Python"
python3 -m venv .venv-mac
# shellcheck disable=SC1091
source .venv-mac/bin/activate
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements.txt pyinstaller

echo "== 2/4: motor (PyInstaller)"
python -m PyInstaller --noconfirm --distpath dist StreamRecorderEngine.spec

echo "== 3/4: motor junto a la app"
mkdir -p app/src-tauri/binaries
cp "dist/StreamRecorderEngine" "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"

echo "== 4/4: app (Tauri)"
cd app
npm ci
BUNDLES="app"
[ "$WITH_DMG" = "1" ] && BUNDLES="app,dmg"
if [ -n "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
  echo "   con firma del actualizador"
  npm run tauri build -- --bundles "$BUNDLES" --config src-tauri/tauri.ci.conf.json
else
  echo "   sin firma del actualizador"
  npm run tauri build -- --bundles "$BUNDLES"
fi
cd "$ROOT"

VERSION=$(python -c 'import json;print(json.load(open("app/src-tauri/tauri.conf.json"))["version"])')
APP="app/src-tauri/target/release/bundle/macos/StreamRecorder.app"
[ -d "$APP" ] || fail "No se generó $APP"

mkdir -p "$OUT"
ditto -c -k --keepParent "$APP" "$OUT/StreamRecorder-${VERSION}-macos-arm64.zip"
cp app/src-tauri/target/release/bundle/macos/*.app.tar.gz "$OUT"/ 2>/dev/null || true
cp app/src-tauri/target/release/bundle/macos/*.app.tar.gz.sig "$OUT"/ 2>/dev/null || true
cp app/src-tauri/target/release/bundle/dmg/*.dmg "$OUT"/ 2>/dev/null || true

echo
echo "Listo. En $OUT:"
ls -lh "$OUT"
echo
echo "Súbelo al release en borrador de $VERSION (GitHub → Releases → borrador → Attach binaries)"
echo "o con: gh release upload $VERSION dist-macos/* --repo StreamRecorderApp/StreamRecorder"
