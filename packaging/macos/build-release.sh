#!/usr/bin/env bash
# Construye el zip macOS (Apple Silicon) de una o varias versiones que están
# como borrador en GitHub y deja el zip en dist-macos/<version>/.
#
# Uso, en el Mac y desde el clon del repo:
#   bash packaging/macos/build-release.sh 0.15.0-beta.10
#
# Reutiliza el packaging/macos/build.sh del tag (o el de main si el tag es
# anterior al script), con dos parches de compatibilidad:
#   - si PyInstaller genera StreamRecorderEngine.app en vez del ejecutable suelto;
#   - si el package-lock.json viejo no cuadra y `npm ci` falla (se usa npm install).
#
# Si exportas TAURI_SIGNING_PRIVATE_KEY (y su contraseña) y el tag tiene
# tauri.ci.conf.json, la app se firma para el actualizador y se generan también
# el .app.tar.gz y su .sig. En macOS la actualización automática necesita además
# la entrada darwin en latest.json (workflow «Firmar macOS»).
#
# Los tags se compilan en un worktree aparte para no tocar tu copia de trabajo.
set -uo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "[X] Ejecútalo dentro del clon del repo." >&2
  exit 1
}
cd "$ROOT"

TAGS=("$@")
if [ ${#TAGS[@]} -eq 0 ]; then
  echo "Uso: bash packaging/macos/build-release.sh <tag> [<tag> ...]" >&2
  exit 1
fi

OUT="$ROOT/dist-macos"
WT="${TMPDIR:-/tmp}/streamrecorder-mac-work"

fail() { echo "[X] $1" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

[ "$(uname -s)" = "Darwin" ] || fail "Esto hay que ejecutarlo en macOS."
[ "$(uname -m)" = "arm64" ] || echo "[!] Aviso: no parece un Mac Apple Silicon ($(uname -m))."
xcode-select -p >/dev/null 2>&1 || fail "Faltan las herramientas de Xcode: xcode-select --install"
have node    || fail "Falta Node 20+: brew install node"
have cargo   || fail "Falta Rust: curl https://sh.rustup.rs -sSf | sh"
have python3 || fail "Falta Python 3.12+: brew install python"
[ "$(python3 -c 'import platform; print(platform.machine())')" = "arm64" ] ||
  fail "python3 no es arm64 (¿Rosetta?). Usa un Python nativo."

mkdir -p "$OUT"
git fetch --tags --prune origin

# Worktree reutilizable: conserva target/ y node_modules entre ejecuciones.
git worktree prune
if git -C "$WT" rev-parse --git-dir >/dev/null 2>&1; then
  echo "[i] Reutilizando el worktree $WT"
else
  rm -rf "$WT"
  git worktree add --force --detach "$WT" HEAD >/dev/null 2>&1 ||
    fail "No se pudo crear el worktree en $WT"
fi

for TAG in "${TAGS[@]}"; do
  echo
  echo "================ $TAG ================"

  git -C "$WT" rev-parse --verify --quiet "refs/tags/$TAG" >/dev/null ||
    { echo "[X] No existe el tag $TAG (¿git fetch --tags?)"; continue; }
  git -C "$WT" checkout --force --detach "$TAG" >/dev/null 2>&1 ||
    { echo "[X] No se pudo cambiar el worktree a $TAG"; continue; }

  BUILD="$WT/packaging/macos/build.sh"
  if [ ! -f "$BUILD" ]; then
    mkdir -p "$(dirname "$BUILD")"
    git -C "$WT" show "origin/main:packaging/macos/build.sh" > "$BUILD" ||
      { echo "[X] No se pudo recuperar build.sh de main"; continue; }
  fi

  python3 - "$BUILD" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
s = p.read_text()
pairs = [
    # PyInstaller en macOS puede envolver el motor en un .app
    ('cp "dist/StreamRecorderEngine" "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"',
     'ENGINE="dist/StreamRecorderEngine"\n'
     '[ -f "$ENGINE" ] || ENGINE="dist/StreamRecorderEngine.app/Contents/MacOS/StreamRecorderEngine"\n'
     'cp "$ENGINE" "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"'),
    # lockfiles viejos: npm ci es estricto, npm install se adapta
    ('npm ci', 'npm ci || npm install'),
]
for old, new in pairs:
    if old in s and new not in s:
        s = s.replace(old, new)
p.write_text(s)
PY

  [ -f "$WT/scripts/preflight_release.py" ] ||
    { echo "[X] El tag $TAG no tiene scripts/preflight_release.py"; continue; }
  python3 "$WT/scripts/preflight_release.py" "$TAG" --root "$WT" ||
    { echo "[X] El preflight de $TAG falló"; continue; }
  grep -q 'matriz de tests del Mac' "$BUILD" ||
    { echo "[X] El build.sh de $TAG no incluye la matriz de tests; no se compila sin tests"; continue; }

  rm -rf "$WT/dist" "$WT/build"
  if [ -f "$WT/app/src-tauri/tauri.ci.conf.json" ]; then
    ( cd "$WT" && bash "$BUILD" )
  else
    # Tags viejos sin tauri.ci.conf.json: si se pasara la clave, build.sh
    # intentaría usar ese config y fallaría.
    ( cd "$WT" && env -u TAURI_SIGNING_PRIVATE_KEY -u TAURI_SIGNING_PRIVATE_KEY_PASSWORD bash "$BUILD" )
  fi
  [ $? -eq 0 ] || { echo "[X] Falló la compilación de $TAG (ver arriba)"; continue; }

  VERSION=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' \
    "$WT/app/src-tauri/tauri.conf.json")
  ZIP="$WT/dist-macos/StreamRecorder-${VERSION}-macos-arm64.zip"
  if [ ! -f "$ZIP" ]; then
    ZIP=$(ls "$WT"/dist-macos/StreamRecorder-*-macos-arm64.zip 2>/dev/null | tail -n 1)
  fi
  [ -n "${ZIP:-}" ] && [ -f "$ZIP" ] || { echo "[X] No se generó el zip de $TAG"; continue; }

  mkdir -p "$OUT/$TAG"
  mv -f "$ZIP" "$OUT/$TAG/"
  echo "[✓] $TAG -> $OUT/$TAG/$(basename "$ZIP")"
  for EXTRA in "$WT"/dist-macos/*.app.tar.gz "$WT"/dist-macos/*.app.tar.gz.sig; do
    [ -f "$EXTRA" ] || continue
    mv -f "$EXTRA" "$OUT/$TAG/"
    echo "[✓] $TAG -> $OUT/$TAG/$(basename "$EXTRA")"
  done
done

echo
echo "Zips listos. Súbelos a su borrador (gh autenticado):"
for TAG in "${TAGS[@]}"; do
  for ZIP in "$OUT/$TAG"/*-macos-arm64.zip; do
    [ -f "$ZIP" ] && echo "  gh release upload $TAG \"$ZIP\" --repo StreamRecorderApp/StreamRecorder"
  done
done
echo
echo "Después se publica la release y se firma el updater con el workflow «Firmar macOS»."
