#!/usr/bin/env bash
# Compila StreamRecorder para macOS (Apple Silicon) sin usar GitHub Actions.
#
# Uso, en el Mac:
#   git clone https://github.com/StreamRecorderApp/StreamRecorder.git
#   cd StreamRecorder
#   bash packaging/macos/build.sh              # tests + .app + .zip
#   bash packaging/macos/build.sh --dmg        # intenta también el .dmg
#   bash packaging/macos/build.sh --unsigned   # sin firma del actualizador, aunque haya clave
#   bash packaging/macos/build.sh --dry-run    # simula tests y compilación sin ejecutar nada
#   bash packaging/macos/build.sh --no-install # falla si falta una versión en vez de instalarla
#
# Antes de compilar pasa TODA la matriz de tests del Mac (Python 3.12-3.15,
# Node 20-26, Rust y sintaxis de scripts). Si un solo test falla, no compila.
# Después comprueba:
#   - sistema, arquitectura, herramientas y versión de Python;
#   - que el código sea de la versión publicada (etiqueta y cambios sin confirmar);
#   - la clave del actualizador: la busca en la variable o en ~/.tauri, descarta la
#     pública, saca la contraseña del llavero/archivo o la pide, y firma un archivo de
#     prueba para comprobar que la clave es la misma que lleva la app;
#   - la firma de código de la app y del zip extraído;
#   - que existan el zip y (si se firmó) el .app.tar.gz con su .sig de esta versión.
#
# El .dmg usa hdiutil, que en macOS nuevos está obsoleto y puede fallar; el .zip
# del .app funciona igual para instalar a mano (se descomprime y se arrastra a
# Aplicaciones). Los instaladores quedan en dist-macos/.
set -euo pipefail

cd "$(dirname "$0")/../.."
ROOT="$(pwd)"
OUT="$ROOT/dist-macos"
TRIPLE="aarch64-apple-darwin"
WITH_DMG=0
FORCE_UNSIGNED=0
DRY_RUN=0
AUTO_INSTALL=1
for arg in "$@"; do
  case "$arg" in
    --dmg) WITH_DMG=1 ;;
    --unsigned) FORCE_UNSIGNED=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --no-install) AUTO_INSTALL=0 ;;
    -h|--help) sed -n '2,26p' "$0"; exit 0 ;;
    *) echo "[!] Argumento desconocido: $arg (se ignora)" >&2 ;;
  esac
done

fail() { echo "[X] $1" >&2; exit 1; }
warn() { echo "[!] $1" >&2; }
have() { command -v "$1" >/dev/null 2>&1; }

# ------------------------------------------------------------------ salida con spinner
UI_PREFIX="Paso"
UI_STEP=0
UI_DRY_RUN="$DRY_RUN"
UI_SPIN=("⠋" "⠙" "⠹" "⠸" "⠼" "⠴" "⠦" "⠧" "⠇" "⠏")
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then UI_COLOR=1; else UI_COLOR=0; fi

ui_step() {
  local name="$1" log="$2"
  shift 2
  UI_STEP=$((UI_STEP + 1))
  local label="$UI_PREFIX $UI_STEP - $name"
  local code=0 pid i=0 frame

  if [ "$UI_DRY_RUN" = "1" ]; then
    if [ "$UI_COLOR" = "1" ]; then
      printf '%s: \033[36m%s\033[0m' "$label" "${UI_SPIN[0]}"
      for frame in "${UI_SPIN[@]}"; do
        printf '\r\033[K%s: \033[36m%s\033[0m' "$label" "$frame"
        sleep 0.14
      done
      printf '\r\033[K%s: \033[32m✓\033[0m\n' "$label"
    else
      printf '%s: ✓ (simulado)\n' "$label"
    fi
    return 0
  fi

  mkdir -p "$(dirname "$log")"
  if [ "$UI_COLOR" = "0" ]; then
    if "$@" >"$log" 2>&1; then code=0; else code=$?; fi
    if [ "$code" -eq 0 ]; then
      printf '%s: ✓\n' "$label"
    else
      printf '%s: ✗\n' "$label"
    fi
  else
    "$@" >"$log" 2>&1 &
    pid=$!
    printf '%s: %s' "$label" "${UI_SPIN[0]}"
    while kill -0 "$pid" 2>/dev/null; do
      frame="${UI_SPIN[$i]}"
      printf '\r\033[K%s: \033[36m%s\033[0m' "$label" "$frame"
      sleep 0.12
      i=$(( (i + 1) % ${#UI_SPIN[@]} ))
    done
    wait "$pid" || code=$?
    printf '\r\033[K%s: ' "$label"
    if [ "$code" -eq 0 ]; then
      printf '\033[32m✓\033[0m\n'
    else
      printf '\033[31m✗\033[0m\n'
    fi
  fi

  if [ "$code" -ne 0 ]; then
    echo "   Falló. Últimas líneas de $log:" >&2
    tail -n 20 "$log" 2>/dev/null | sed 's/^/   /' >&2
  fi
  return "$code"
}

# ------------------------------------------------------------------ comprobaciones
echo "Comprobando entorno..."
[ "$(uname -s)" = "Darwin" ] || fail "Esto hay que ejecutarlo en macOS."
have python3 || fail "Falta Python 3.12+: brew install python"

VERSION=$(python3 -c 'import json;print(json.load(open("app/src-tauri/tauri.conf.json"))["version"])')
TAG=$(git describe --tags --exact-match 2>/dev/null || true)
if [ "$DRY_RUN" != "1" ]; then
  [ "$(uname -m)" = "arm64" ] || fail "El paquete es para Mac Apple Silicon (arm64) y este Mac es $(uname -m)."
  xcode-select -p >/dev/null 2>&1 || fail "Faltan las herramientas de Xcode: xcode-select --install"
  have node    || fail "Falta Node 20+: brew install node"
  node -e 'const v=Number(process.versions.node.split(".")[0]);process.exit(v>=20?0:1)' \
    || fail "Node 20+ es necesario (tienes $(node -v 2>&1)): brew install node"
  have cargo   || fail "Falta Rust: curl https://sh.rustup.rs -sSf | sh"
  python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' \
    || fail "Python 3.12+ es necesario (tienes $(python3 -V 2>&1))."
  have ffmpeg  || fail "Falta ffmpeg: brew install ffmpeg"
  have ffprobe || fail "Falta ffprobe: brew install ffmpeg"
  have curl || fail "Falta curl para descargar Node si hiciera falta."
  have tar || fail "Falta tar."
  if [ "$AUTO_INSTALL" = "1" ] && ! have brew; then
    fail "Falta Homebrew para instalar las versiones de Python que falten (o usa --no-install)."
  fi
  if [ -n "$TAG" ] && [ "$TAG" != "$VERSION" ]; then
    warn "Estás en la etiqueta $TAG pero la versión del proyecto es $VERSION."
  elif [ -z "$TAG" ]; then
    warn "No estás en una etiqueta exacta (HEAD $(git rev-parse --short HEAD)); lo compilado puede no ser lo publicado."
  fi
  if [ -n "$(git status --porcelain)" ]; then
    warn "Hay cambios sin confirmar: lo compilado puede no coincidir con la versión publicada."
  fi
fi
echo "   versión $VERSION"

# ------------------------------------------------------------------ matriz de tests del Mac
PYTHON_VERSIONS=("3.12" "3.13" "3.14" "3.15")
NODE_VERSIONS=("20" "22" "24" "26")
TEST_LOG_DIR="$ROOT/build/test-logs"
BUILD_LOG="$ROOT/build/build-logs"
mkdir -p "$TEST_LOG_DIR"
export HOMEBREW_NO_AUTO_UPDATE="${HOMEBREW_NO_AUTO_UPDATE:-1}"
TOTAL_TESTS=0
FAILED_TESTS=0

find_python() {
  local v="$1" cand got
  for cand in \
    "/opt/homebrew/opt/python@$v/bin/python$v" \
    "/opt/homebrew/bin/python$v" \
    "/usr/local/opt/python@$v/bin/python$v" \
    "/usr/local/bin/python$v" \
    "$(command -v "python$v" 2>/dev/null || true)"; do
    [ -n "$cand" ] && [ -x "$cand" ] || continue
    got=$("$cand" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
    if [ "$got" = "$v" ]; then printf '%s\n' "$cand"; return 0; fi
  done
  return 1
}

find_node_dir() {
  local v="$1" cand got prefix
  prefix="$(brew --prefix "node@$v" 2>/dev/null || true)"
  for cand in \
    "$ROOT/build/toolchains/node-$v/bin" \
    "${prefix:+$prefix/bin}" \
    "/opt/homebrew/opt/node@$v/bin" \
    "/usr/local/opt/node@$v/bin"; do
    [ -n "$cand" ] && [ -x "$cand/node" ] || continue
    got=$("$cand/node" -p 'process.versions.node.split(".")[0]' 2>/dev/null || true)
    if [ "$got" = "$v" ]; then printf '%s\n' "$cand"; return 0; fi
  done
  if have node; then
    got=$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || true)
    if [ "$got" = "$v" ]; then
      dirname "$(command -v node)"
      return 0
    fi
  fi
  return 1
}

install_node_official() {
  local v="$1" arch="$2" base sums fname sha tmpdir src dir
  dir="$ROOT/build/toolchains/node-$v"
  base="https://nodejs.org/dist/latest-v$v.x"
  echo "Descargando Node $v oficial para darwin-$arch..."
  sums="$(curl -fsSL "$base/SHASUMS256.txt")" || return 1
  fname="$(printf '%s\n' "$sums" | awk -v a="$arch" '$2 ~ ("^node-v[0-9.]+-darwin-" a "\\.tar\\.gz$") {print $2; exit}')"
  [ -n "$fname" ] || { echo "No se encontró tarball de Node $v para darwin-$arch."; return 1; }
  sha="$(printf '%s\n' "$sums" | awk -v f="$fname" '$2 == f {print $1; exit}')"
  [ -n "$sha" ] || return 1
  tmpdir="$(mktemp -d "${TMPDIR:-/tmp}/sr-node-$v.XXXXXX")" || return 1
  curl -fsSL "$base/$fname" -o "$tmpdir/$fname" || { rm -rf "$tmpdir"; return 1; }
  if ! printf '%s  %s\n' "$sha" "$tmpdir/$fname" | shasum -a 256 -c - >/dev/null; then
    echo "SHA-256 incorrecto para $fname"
    rm -rf "$tmpdir"
    return 1
  fi
  tar -xzf "$tmpdir/$fname" -C "$tmpdir" || { rm -rf "$tmpdir"; return 1; }
  src="$(find "$tmpdir" -maxdepth 1 -type d -name "node-v*-darwin-$arch" | head -n 1)"
  [ -n "$src" ] || { rm -rf "$tmpdir"; return 1; }
  rm -rf "$dir"
  mkdir -p "$dir"
  cp -R "$src/." "$dir/"
  rm -rf "$tmpdir"
}

test_python_version() {
  local v="$1" py got venv
  if ! py="$(find_python "$v")"; then
    if [ "$AUTO_INSTALL" != "1" ]; then
      echo "Python $v no instalado (--no-install)."
      return 1
    fi
    echo "Instalando python@$v con Homebrew..."
    brew install "python@$v" || return 1
    py="$(find_python "$v")" || { echo "Python $v sigue sin encontrarse tras instalarlo."; return 1; }
  fi
  echo "intérprete: $py ($("$py" --version 2>&1))"
  venv="$ROOT/build/test-venvs/python-$v"
  if [ -d "$venv" ]; then
    got=$("$venv/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
    if [ "$got" != "$v" ]; then rm -rf "$venv"; fi
  fi
  if [ ! -x "$venv/bin/python" ]; then
    "$py" -m venv "$venv" || return 1
  fi
  "$venv/bin/python" -m pip install -q --upgrade pip || return 1
  "$venv/bin/python" -m pip install -q -r requirements-dev.txt || return 1
  "$venv/bin/python" -m compileall -q main.py engine.py web_panel.py api.py record_url.py core platforms scripts tests || return 1
  "$venv/bin/python" -m pytest -q
}

test_node_version() {
  local v="$1" ndir arch
  if ! ndir="$(find_node_dir "$v")"; then
    if [ "$AUTO_INSTALL" != "1" ]; then
      echo "Node $v no instalado (--no-install)."
      return 1
    fi
    arch="$(uname -m)"
    [ "$arch" = "x86_64" ] && arch="x64"
    install_node_official "$v" "$arch" || return 1
    ndir="$(find_node_dir "$v")" || { echo "Node $v sigue sin encontrarse tras instalarlo."; return 1; }
  fi
  echo "node: $ndir/node ($("$ndir/node" -v))"
  (cd app && PATH="$ndir:$PATH" npm ci --no-audit --no-fund) || return 1
  (cd app && PATH="$ndir:$PATH" npm run check) || return 1
  (cd app && PATH="$ndir:$PATH" npm run build)
}

test_rust() {
  # cargo check exige que exista el sidecar configurado; en un worktree limpio todavía
  # no se ha compilado el motor, así que se usa un placeholder si falta.
  mkdir -p app/src-tauri/binaries
  if [ ! -f "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE" ]; then
    : > "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"
    chmod +x "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"
  fi
  cargo check --locked --manifest-path app/src-tauri/Cargo.toml
}

test_scripts() {
  local f
  for f in packaging/macos/*.sh scripts/*.sh; do
    [ -f "$f" ] || continue
    bash -n "$f" || return 1
  done
}

run_test() {
  TOTAL_TESTS=$((TOTAL_TESTS + 1))
  if ! ui_step "$1" "$2" "${@:3}"; then
    FAILED_TESTS=$((FAILED_TESTS + 1))
  fi
}

UI_PREFIX="Test"
for v in "${PYTHON_VERSIONS[@]}"; do
  run_test "Python $v · tests" "$TEST_LOG_DIR/python-$v.log" test_python_version "$v"
done
for v in "${NODE_VERSIONS[@]}"; do
  run_test "Node $v · check + build" "$TEST_LOG_DIR/node-$v.log" test_node_version "$v"
done
run_test "Rust · cargo check" "$TEST_LOG_DIR/rust.log" test_rust
run_test "Scripts · sintaxis bash" "$TEST_LOG_DIR/scripts.log" test_scripts
echo
if [ "$FAILED_TESTS" -ne 0 ]; then
  echo "[X] $FAILED_TESTS de $TOTAL_TESTS tests fallaron. Logs en build/test-logs/." >&2
  echo "[X] No se compila ni se publica." >&2
  exit 1
fi
if [ "$DRY_RUN" = "1" ]; then
  echo "[dry-run] $TOTAL_TESTS/$TOTAL_TESTS pasos simulados; no se ha ejecutado ningún test real."
else
  echo "[OK] $TOTAL_TESTS/$TOTAL_TESTS tests correctos (Python ${PYTHON_VERSIONS[*]} · Node ${NODE_VERSIONS[*]} · Rust)"
fi

# ------------------------------------------------------------------ firma de la app (Developer ID)
SIGN_IDENTITY="${APPLE_SIGNING_IDENTITY:-}"
if [ "$DRY_RUN" != "1" ] && [ -z "$SIGN_IDENTITY" ] && have security; then
  SIGN_IDENTITY=$(security find-identity -v -p codesigning 2>/dev/null |
    sed -n 's/.*"\(Developer ID Application: .*\)"/\1/p' | head -n 1 || true)
fi
if [ -z "$SIGN_IDENTITY" ]; then
  SIGN_IDENTITY="-"
  echo "   firma de la app: ad-hoc (sin certificado Developer ID; Gatekeeper avisará al distribuirla)"
else
  echo "   firma de la app: $SIGN_IDENTITY"
  if [ -z "${APPLE_ID:-}" ] && [ -z "${APPLE_API_KEY:-}" ] && [ -z "${APPLE_KEYCHAIN_PROFILE:-}" ]; then
    warn "Sin credenciales de notarización (APPLE_ID/APPLE_PASSWORD/APPLE_TEAM_ID o APPLE_API_KEY): la app quedará firmada pero no notarizada."
  fi
fi

if [ "$DRY_RUN" = "1" ]; then
  UI_PREFIX="Paso"
  UI_STEP=0
  UI_DRY_RUN=1
  ui_step "Dependencias de la app" "$BUILD_LOG/npm-ci.log" true
  ui_step "Verificar clave del actualizador" "$BUILD_LOG/signer.log" true
  ui_step "Dependencias de Python" "$BUILD_LOG/python-deps.log" true
  ui_step "Motor (PyInstaller)" "$BUILD_LOG/engine.log" true
  ui_step "Compilar app (Tauri)" "$BUILD_LOG/tauri.log" true
  ui_step "Empaquetar y verificar firma" "$BUILD_LOG/package.log" true
  echo "[dry-run] Simulación terminada: no se ha compilado ni modificado nada."
  exit 0
fi

# ------------------------------------------------------------------ clave del actualizador
UNSIGNED=0
KEY_USED=""
KEY_ENCRYPTED=0
TAURI_CONFIG=""
cleanup_tauri_config() {
  if [ -n "$TAURI_CONFIG" ]; then
    rm -f "$TAURI_CONFIG"
  fi
  return 0
}
trap cleanup_tauri_config EXIT

# Tipo de clave: "ok", "encrypted", "public" o "bad".
key_kind() {
  printf '%s' "$1" | python3 -c '
import base64, sys

def parse(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if len(lines) < 2:
        return None
    comment, blob = lines[0].lower(), lines[1]
    if "public key" in comment:
        return "public"
    if "secret key" not in comment:
        return None
    try:
        raw = base64.b64decode(blob, validate=True)
    except Exception:
        return None
    if len(raw) < 40:
        return None
    return "encrypted" if "encrypted" in comment else "ok"

text = sys.stdin.read().strip()
kind = parse(text)
if kind is None:
    # Tauri también acepta el archivo minisign entero cifrado en base64 (una sola línea).
    try:
        kind = parse(base64.b64decode(text, validate=True).decode("utf-8", "replace"))
    except Exception:
        kind = None
print(kind or "bad")
'
}

find_password() {
  [ -n "${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}" ] && return 0
  # Archivo junto a la clave (opcional): ~/.tauri/streamrecorder.key.password
  if [ -f "$HOME/.tauri/streamrecorder.key.password" ]; then
    TAURI_SIGNING_PRIVATE_KEY_PASSWORD=$(cat "$HOME/.tauri/streamrecorder.key.password")
    export TAURI_SIGNING_PRIVATE_KEY_PASSWORD
    return 0
  fi
  # Llavero de macOS, si se guardó una vez:
  #   security add-generic-password -s streamrecorder-updater -w
  if have security; then
    local pw
    pw=$(security find-generic-password -s streamrecorder-updater -w 2>/dev/null || true)
    if [ -n "$pw" ]; then
      TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$pw"
      export TAURI_SIGNING_PRIVATE_KEY_PASSWORD
      return 0
    fi
  fi
  return 1
}

ask_password() {
  [ -t 0 ] || return 1
  local pw
  printf "   Contraseña de la clave del actualizador: " >&2
  stty -echo 2>/dev/null || true
  IFS= read -r pw || true
  stty echo 2>/dev/null || true
  printf "\n" >&2
  [ -n "$pw" ] || return 1
  TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$pw"
  export TAURI_SIGNING_PRIVATE_KEY_PASSWORD
}

try_key() {  # $1 = texto de la clave, $2 = de dónde salió
  local kind
  kind=$(key_kind "$1")
  case "$kind" in
    ok)
      export TAURI_SIGNING_PRIVATE_KEY="$1"
      echo "   firma del actualizador: sí ($2)"
      KEY_USED="$2"
      return 0
      ;;
    encrypted)
      KEY_ENCRYPTED=1
      if find_password || ask_password; then
        export TAURI_SIGNING_PRIVATE_KEY="$1"
        echo "   firma del actualizador: sí, con contraseña ($2)"
        KEY_USED="$2"
        return 0
      fi
      warn "$2 tiene la clave cifrada y no hay contraseña (llavero, archivo o teclado)."
      return 1
      ;;
    public)
      warn "$2 contiene la clave PÚBLICA, no la privada."
      return 1
      ;;
    *)
      warn "$2 no parece una clave privada minisign válida."
      return 1
      ;;
  esac
}

if [ "$FORCE_UNSIGNED" = "1" ]; then
  UNSIGNED=1
  unset TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD
  echo "   firma del actualizador: desactivada a mano (--unsigned)"
else
  KEY_TEXT=""
  KEY_ORIGIN=""
  if [ -n "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
    if [ -f "${TAURI_SIGNING_PRIVATE_KEY}" ]; then
      KEY_TEXT=$(cat "${TAURI_SIGNING_PRIVATE_KEY}")
      KEY_ORIGIN="el archivo ${TAURI_SIGNING_PRIVATE_KEY}"
    else
      KEY_TEXT="${TAURI_SIGNING_PRIVATE_KEY}"
      KEY_ORIGIN="la variable TAURI_SIGNING_PRIVATE_KEY"
    fi
  fi
  if [ -n "$KEY_TEXT" ] && ! try_key "$KEY_TEXT" "$KEY_ORIGIN"; then
    KEY_TEXT=""
  fi
  # Si la indicada no vale, se prueba la clave habitual de ~/.tauri. No se cogen
  # otras claves del llavero: podrían ser de otro programa y firmar con la equivocada.
  if [ -z "$KEY_TEXT" ]; then
    for candidate in "$HOME"/.tauri/streamrecorder*.key; do
      [ -f "$candidate" ] || continue
      FALLBACK=$(cat "$candidate")
      if try_key "$FALLBACK" "$candidate"; then
        KEY_TEXT="$FALLBACK"
        break
      fi
    done
  fi
  if [ -z "$KEY_TEXT" ]; then
    warn "Sin clave del actualizador: se compila sin firma (el zip vale para instalar a mano, no para actualizarse solo)."
    UNSIGNED=1
    unset TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD
  fi
fi

# La firma lleva dentro el id de la clave y la versión: comprueba ambas cosas.
sig_matches_app() {  # $1 = archivo .sig
  python3 "$ROOT/scripts/verify_tauri_signature.py" \
    --config "$ROOT/app/src-tauri/tauri.conf.json" \
    --signature "$1" --version "$VERSION" >/dev/null
}

# Firma un archivo de prueba: comprueba clave y contraseña antes de la compilación larga.
signer_check() {
  local tmp
  tmp=$(mktemp "${TMPDIR:-/tmp}/sr-sign.XXXXXX")
  printf 'StreamRecorder' > "$tmp"
  local err
  if ! err=$(cd app && npm run tauri -- signer sign --app-version "$VERSION" "$tmp" 2>&1) || [ ! -f "$tmp.sig" ]; then
    printf '%s\n' "$err" | tail -n 2 | sed 's/^/   /' >&2
    rm -f "$tmp" "$tmp.sig"
    return 1
  fi
  local ok=1
  if sig_matches_app "$tmp.sig"; then ok=0; fi
  rm -f "$tmp" "$tmp.sig"
  return $ok
}

# ------------------------------------------------------------------ compilación
_npm_ci_app() { (cd "$ROOT/app" && npm ci); }

_prepare_python_build() {
  python3 -m venv .venv-mac || return 1
  .venv-mac/bin/python -m pip install -q --upgrade pip || return 1
  .venv-mac/bin/python -m pip install -q -r requirements.txt pyinstaller
}

_build_engine() {
  .venv-mac/bin/python -m PyInstaller --noconfirm --distpath dist StreamRecorderEngine.spec || return 1
  local engine="dist/StreamRecorderEngine"
  [ -f "$engine" ] || engine="dist/StreamRecorderEngine.app/Contents/MacOS/StreamRecorderEngine"
  [ -f "$engine" ] || { echo "PyInstaller no generó dist/StreamRecorderEngine."; return 1; }
  mkdir -p app/src-tauri/binaries
  # cp sobre un placeholder existente conserva sus permisos (644): forzar +x siempre.
  cp "$engine" "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE" || return 1
  chmod +x "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE" || return 1
}

_prepare_tauri_config() {
  mkdir -p "$ROOT/build"
  TAURI_CONFIG="$ROOT/build/tauri-config-$$.json"
  python3 - "$TAURI_CONFIG" "$SIGN_IDENTITY" "$([ "$UNSIGNED" = "0" ] && echo 1 || echo 0)" <<'PY'
import json, sys
out, identity, signed = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
cfg = {"bundle": {"macOS": {
    "signingIdentity": identity,
    "hardenedRuntime": identity != "-",
}}}
if signed:
    cfg["bundle"]["createUpdaterArtifacts"] = True
with open(out, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh)
PY
  rm -f app/src-tauri/target/release/bundle/macos/*.app.tar.gz \
        app/src-tauri/target/release/bundle/macos/*.app.tar.gz.sig 2>/dev/null || true
}

_build_app() {
  BUNDLES="app"
  [ "$WITH_DMG" = "1" ] && BUNDLES="app,dmg"
  (cd "$ROOT/app" && npm run tauri build -- --bundles "$BUNDLES" --config "$TAURI_CONFIG")
}

_package_and_verify() {
  local app="app/src-tauri/target/release/bundle/macos/StreamRecorder.app"
  local verify_dir tarball sig
  [ -d "$app" ] || { echo "No se generó $app"; return 1; }
  [ -x "$app/Contents/MacOS/streamrecorder" ] ||
    { echo "El ejecutable de la app no tiene permiso de ejecución."; return 1; }
  [ -x "$app/Contents/MacOS/StreamRecorderEngine" ] ||
    { echo "El motor StreamRecorderEngine no tiene permiso de ejecución."; return 1; }

  codesign --verify --deep --strict --verbose=2 "$app" ||
    { echo "La firma de código de la app no es válida."; return 1; }
  if [ "$SIGN_IDENTITY" = "-" ]; then
    warn "App firmada ad-hoc: Gatekeeper la rechazará al descargarla de Internet (falta certificado Developer ID)."
  elif ! spctl -a -vvv -t exec "$app" 2>&1; then
    warn "Gatekeeper rechaza la app firmada: revisa que esté notarizada (APPLE_ID/APPLE_PASSWORD/APPLE_TEAM_ID o APPLE_API_KEY)."
  fi

  # Nada de versiones anteriores en dist-macos (se subiría al release equivocado).
  mkdir -p "$OUT"
  rm -f "$OUT"/StreamRecorder-*.zip "$OUT"/*.app.tar.gz "$OUT"/*.app.tar.gz.sig "$OUT"/*.dmg

  local zip="$OUT/StreamRecorder-${VERSION}-macos-arm64.zip"
  # --norsrc evita ficheros AppleDouble (._*) dentro del .app: al descomprimirlo
  # con unzip invalidaban la firma de código. ditto los restaura como xattrs.
  ditto -c -k --norsrc --keepParent "$app" "$zip"
  [ -s "$zip" ] || { echo "El zip salió vacío."; return 1; }
  python3 - "$zip" <<'PY'
import stat, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as zf:
    bad = [n for n in zf.namelist() if n.startswith("__MACOSX/") or n.rsplit("/", 1)[-1].startswith("._")]
    if bad:
        raise SystemExit(f"El zip contiene AppleDouble: {bad[:5]}")
    for info in zf.infolist():
        if "/Contents/MacOS/" in info.filename and not info.filename.endswith("/"):
            mode = info.external_attr >> 16
            if not stat.S_IMODE(mode) & 0o111:
                raise SystemExit(f"El binario {info.filename} no tiene permiso de ejecución en el zip")
    corrupt = zf.testzip()
    if corrupt:
        raise SystemExit(f"Entrada corrupta en el zip: {corrupt}")
PY
  # Comprobar que el zip extraído conserva la firma y los permisos de ejecución.
  verify_dir=$(mktemp -d "${TMPDIR:-/tmp}/sr-zipcheck.XXXXXX")
  ditto -x -k "$zip" "$verify_dir"
  if ! codesign --verify --deep --strict --verbose=2 "$verify_dir/StreamRecorder.app"; then
    rm -rf "$verify_dir"
    echo "El zip extraído pierde la firma de código."
    return 1
  fi
  if [ ! -x "$verify_dir/StreamRecorder.app/Contents/MacOS/StreamRecorderEngine" ]; then
    rm -rf "$verify_dir"
    echo "El zip extraído pierde el permiso de ejecución del motor."
    return 1
  fi
  rm -rf "$verify_dir"
  cp app/src-tauri/target/release/bundle/dmg/*.dmg "$OUT"/ 2>/dev/null || true

  if [ "$UNSIGNED" = "0" ]; then
    tarball=$(ls app/src-tauri/target/release/bundle/macos/*.app.tar.gz 2>/dev/null | head -n 1 || true)
    sig=$(ls app/src-tauri/target/release/bundle/macos/*.app.tar.gz.sig 2>/dev/null | head -n 1 || true)
    [ -n "$tarball" ] && [ -n "$sig" ] ||
      { echo "Se pidió firmar pero Tauri no generó el .app.tar.gz con su .sig."; return 1; }
    python3 "$ROOT/packaging/macos/verify_updater_archive.py" "$tarball" ||
      { echo "Un binario no tiene permiso de ejecución en el .app.tar.gz."; return 1; }
    cp "$tarball" "$sig" "$OUT"/
    python3 "$ROOT/scripts/verify_tauri_signature.py" \
      --config "$ROOT/app/src-tauri/tauri.conf.json" \
      --signature "$OUT/$(basename "$sig")" --version "$VERSION" ||
      { echo "La firma del updater no corresponde a la app o no lleva la versión $VERSION."; return 1; }
  else
    # Un build sin clave no puede arrastrar un .app.tar.gz/.sig antiguo de otra versión.
    rm -f "$OUT"/*.app.tar.gz "$OUT"/*.app.tar.gz.sig
  fi
}

UI_PREFIX="Paso"
UI_STEP=0
UI_DRY_RUN=0

ui_step "Dependencias de la app" "$BUILD_LOG/npm-ci.log" _npm_ci_app ||
  fail "No se pudieron instalar las dependencias de la app."

if [ "$UNSIGNED" = "0" ]; then
  tries=0
  while true; do
    if ui_step "Verificar clave del actualizador" "$BUILD_LOG/signer.log" signer_check; then
      break
    fi
    tries=$((tries + 1))
    if [ "$KEY_ENCRYPTED" != "1" ] || [ "$tries" -ge 3 ] || [ ! -t 0 ]; then
      warn "La clave no firma con la de la app: se compila sin firma (el zip sigue valiendo para instalar a mano)."
      warn "Revisa que la clave privada sea la pareja de la pública de la app (no la .pub de otro programa)."
      UNSIGNED=1
      unset TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD
      break
    fi
    warn "La clave o la contraseña no son las de la app. Otra oportunidad:"
    unset TAURI_SIGNING_PRIVATE_KEY_PASSWORD
    ask_password || { UNSIGNED=1; unset TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD; break; }
  done
fi

ui_step "Dependencias de Python" "$BUILD_LOG/python-deps.log" _prepare_python_build ||
  fail "No se pudieron preparar las dependencias de Python."
ui_step "Motor (PyInstaller)" "$BUILD_LOG/engine.log" _build_engine ||
  fail "Falló la compilación del motor."
_prepare_tauri_config
ui_step "Compilar app (Tauri)" "$BUILD_LOG/tauri.log" _build_app ||
  fail "Falló la compilación de la app."
ui_step "Empaquetar y verificar firma" "$BUILD_LOG/package.log" _package_and_verify ||
  fail "Falló el empaquetado o la verificación de firma."

echo
echo "Listo. En $OUT:"
ls -lh "$OUT"
echo
if [ "$UNSIGNED" = "0" ] && [ -n "$KEY_USED" ]; then
  echo "Firmado con: $KEY_USED"
fi
shasum -a 256 "$OUT"/*.zip 2>/dev/null || true
echo
echo "Súbelo al release en borrador de $VERSION:"
echo "  gh release upload $VERSION dist-macos/* --repo StreamRecorderApp/StreamRecorder --clobber"
