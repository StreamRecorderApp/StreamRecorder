#!/usr/bin/env bash
# Compila StreamRecorder para macOS (Apple Silicon) sin usar GitHub Actions.
#
# Uso, en el Mac:
#   git clone https://github.com/StreamRecorderApp/StreamRecorder.git
#   cd StreamRecorder
#   git checkout 0.10.12            # la versión que se va a publicar
#   bash packaging/macos/build.sh
#
# Los instaladores quedan en dist-macos/.
#
# Firma del actualizador (opcional): si tienes la clave privada que usa el CI,
#   export TAURI_SIGNING_PRIVATE_KEY="$(cat ~/.tauri/streamrecorder.key)"
#   export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="..."
# y se genera también el .app.tar.gz con su .sig para las actualizaciones automáticas.
set -euo pipefail

cd "$(dirname "$0")/../.."
ROOT="$(pwd)"
OUT="$ROOT/dist-macos"
TRIPLE="aarch64-apple-darwin"

fail() { echo "[X] $1" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

[ "$(uname -s)" = "Darwin" ] || fail "Esto hay que ejecutarlo en macOS."
[ "$(uname -m)" = "arm64" ] || echo "[!] Aviso: no parece un Mac Apple Silicon ($(uname -m)); el instalador saldrá para esa arquitectura."

xcode-select -p >/dev/null 2>&1 || fail "Faltan las herramientas de Xcode: xcode-select --install"
have node   || fail "Falta Node 20+: brew install node"
have cargo  || fail "Falta Rust: curl https://sh.rustup.rs -sSf | sh"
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
if [ -n "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
  echo "   con firma del actualizador"
  npm run tauri build -- --config src-tauri/tauri.ci.conf.json
else
  echo "   sin firma del actualizador (solo .app y .dmg)"
  npm run tauri build
fi
cd "$ROOT"

mkdir -p "$OUT"
cp app/src-tauri/target/release/bundle/dmg/*.dmg "$OUT"/ 2>/dev/null || true
cp -R app/src-tauri/target/release/bundle/macos/*.app "$OUT"/ 2>/dev/null || true
cp app/src-tauri/target/release/bundle/macos/*.app.tar.gz "$OUT"/ 2>/dev/null || true
cp app/src-tauri/target/release/bundle/macos/*.app.tar.gz.sig "$OUT"/ 2>/dev/null || true

echo
echo "Listo. En $OUT:"
ls -lh "$OUT"
echo
echo "Súbelo al release en borrador 0.10.12 (GitHub → Releases → 0.10.12 → Attach binaries)"
echo "o con: gh release upload 0.10.12 dist-macos/* --repo StreamRecorderApp/StreamRecorder"
