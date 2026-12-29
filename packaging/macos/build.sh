#!/usr/bin/env bash
# Compila StreamRecorder para macOS (Apple Silicon) sin usar GitHub Actions.
#
# Uso, en el Mac:
#   git clone https://github.com/StreamRecorderApp/StreamRecorder.git
#   cd StreamRecorder
#   bash packaging/macos/build.sh            # .app + .zip (sin .dmg)
#   bash packaging/macos/build.sh --dmg      # intenta también el .dmg
#   bash packaging/macos/build.sh --unsigned # sin firma del actualizador, aunque haya clave
#
# Antes de compilar comprueba todo lo que puede salir mal y lo arregla si puede:
#   - sistema, arquitectura, herramientas y versión de Python;
#   - que el código sea de la versión publicada (etiqueta y cambios sin confirmar);
#   - la clave del actualizador: la busca en la variable o en ~/.tauri, descarta la
#     pública, saca la contraseña del llavero/archivo o la pide, y firma un archivo de
#     prueba para comprobar que la clave es la misma que lleva la app;
#   - al terminar, que existan el zip y (si se firmó) el .app.tar.gz con su .sig.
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
for arg in "$@"; do
  case "$arg" in
    --dmg) WITH_DMG=1 ;;
    --unsigned) FORCE_UNSIGNED=1 ;;
    -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
    *) echo "[!] Argumento desconocido: $arg (se ignora)" >&2 ;;
  esac
done

fail() { echo "[X] $1" >&2; exit 1; }
warn() { echo "[!] $1" >&2; }
have() { command -v "$1" >/dev/null 2>&1; }
[ -f "$ROOT/scripts/ui.sh" ] || fail "Falta scripts/ui.sh"
UI_PREFIX="Paso"
# shellcheck disable=SC1091
source "$ROOT/scripts/ui.sh"
BUILD_LOG="$ROOT/build/build-logs"
mkdir -p "$BUILD_LOG"

echo "Comprobando entorno..."
[ "$(uname -s)" = "Darwin" ] || fail "Esto hay que ejecutarlo en macOS."
[ "$(uname -m)" = "arm64" ] || fail "El paquete es para Mac Apple Silicon (arm64) y este Mac es $(uname -m)."

xcode-select -p >/dev/null 2>&1 || fail "Faltan las herramientas de Xcode: xcode-select --install"
have node    || fail "Falta Node 20+: brew install node"
node -e 'const v=Number(process.versions.node.split(".")[0]);process.exit(v>=20?0:1)' \
  || fail "Node 20+ es necesario (tienes $(node -v 2>&1)): brew install node"
have cargo   || fail "Falta Rust: curl https://sh.rustup.rs -sSf | sh"
have python3 || fail "Falta Python 3.12+: brew install python"
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' \
  || fail "Python 3.12+ es necesario (tienes $(python3 -V 2>&1))."

VERSION=$(python3 -c 'import json;print(json.load(open("app/src-tauri/tauri.conf.json"))["version"])')
TAG=$(git describe --tags --exact-match 2>/dev/null || true)
if [ -n "$TAG" ] && [ "$TAG" != "$VERSION" ]; then
  warn "Estás en la etiqueta $TAG pero la versión del proyecto es $VERSION."
elif [ -z "$TAG" ]; then
  warn "No estás en una etiqueta exacta (HEAD $(git rev-parse --short HEAD)); lo compilado puede no ser lo publicado."
fi
if [ -n "$(git status --porcelain)" ]; then
  warn "Hay cambios sin confirmar: lo compilado puede no coincidir con la versión publicada."
fi
echo "   versión $VERSION"

# Ningún build de Mac sale sin pasar toda la matriz de tests (Python, Node y Rust).
[ -f scripts/macos_test_matrix.sh ] ||
  fail "Falta scripts/macos_test_matrix.sh: no se compila sin pasar los tests."
bash scripts/macos_test_matrix.sh || fail "Los tests del Mac fallaron: no se compila ni se publica."

# ------------------------------------------------------------------ firma de la app (Developer ID)
SIGN_IDENTITY="${APPLE_SIGNING_IDENTITY:-}"
if [ -z "$SIGN_IDENTITY" ] && have security; then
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

# ------------------------------------------------------------------ clave del actualizador
UNSIGNED=0
KEY_USED=""
KEY_ENCRYPTED=0
TAURI_CONFIG=""
cleanup_tauri_config() {
  [ -n "$TAURI_CONFIG" ] && rm -f "$TAURI_CONFIG"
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
  cp "$engine" "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"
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
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as zf:
    bad = [n for n in zf.namelist() if n.startswith("__MACOSX/") or n.rsplit("/", 1)[-1].startswith("._")]
    if bad:
        raise SystemExit(f"El zip contiene AppleDouble: {bad[:5]}")
    corrupt = zf.testzip()
    if corrupt:
        raise SystemExit(f"Entrada corrupta en el zip: {corrupt}")
PY
  # Comprobar que el zip extraído conserva la firma de código.
  verify_dir=$(mktemp -d "${TMPDIR:-/tmp}/sr-zipcheck.XXXXXX")
  ditto -x -k "$zip" "$verify_dir"
  if ! codesign --verify --deep --strict --verbose=2 "$verify_dir/StreamRecorder.app"; then
    rm -rf "$verify_dir"
    echo "El zip extraído pierde la firma de código."
    return 1
  fi
  rm -rf "$verify_dir"
  cp app/src-tauri/target/release/bundle/dmg/*.dmg "$OUT"/ 2>/dev/null || true

  if [ "$UNSIGNED" = "0" ]; then
    tarball=$(ls app/src-tauri/target/release/bundle/macos/*.app.tar.gz 2>/dev/null | head -n 1 || true)
    sig=$(ls app/src-tauri/target/release/bundle/macos/*.app.tar.gz.sig 2>/dev/null | head -n 1 || true)
    [ -n "$tarball" ] && [ -n "$sig" ] ||
      { echo "Se pidió firmar pero Tauri no generó el .app.tar.gz con su .sig."; return 1; }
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
