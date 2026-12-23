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

echo "== 0/5: comprobaciones"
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

# ------------------------------------------------------------------ clave del actualizador
EXPECTED_PUB=$(python3 -c 'import json;print(json.load(open("app/src-tauri/tauri.conf.json"))["plugins"]["updater"]["pubkey"])')
UNSIGNED=0
KEY_USED=""
KEY_ENCRYPTED=0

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

# La firma lleva dentro el id de la clave: tiene que ser la misma que la pública de la app.
sig_matches_app() {  # $1 = archivo .sig
  python3 - "$EXPECTED_PUB" "$1" <<'PY'
import base64, sys

def raw_lines(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if len(lines) >= 2 and lines[0].lower().startswith("untrusted comment"):
        return lines
    # Archivo minisign entero cifrado en base64 (formato de Tauri)
    inner = base64.b64decode(text.strip(), validate=True).decode("utf-8", "replace")
    return [l.strip() for l in inner.splitlines() if l.strip()]

pub_lines = raw_lines(base64.b64decode(sys.argv[1]).decode("utf-8", "replace"))
sig_lines = raw_lines(open(sys.argv[2], encoding="utf-8").read())
try:
    pub = base64.b64decode(pub_lines[1], validate=True)
    sig = base64.b64decode(sig_lines[1], validate=True)
except Exception as exc:
    print(f"no se pudo leer la firma: {exc}")
    raise SystemExit(1)
if pub[2:10] != sig[2:10]:
    print("la firma es de otra clave distinta a la de la app")
    raise SystemExit(1)
PY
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
echo "== 1/6: dependencias de la app"
(cd app && npm ci)

if [ "$UNSIGNED" = "0" ]; then
  tries=0
  while ! signer_check; do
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
  if [ "$UNSIGNED" = "0" ]; then echo "   clave del actualizador verificada (firma de prueba)"; fi
fi

echo "== 2/6: dependencias de Python"
python3 -m venv .venv-mac
# shellcheck disable=SC1091
source .venv-mac/bin/activate
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements.txt pyinstaller

echo "== 3/6: motor (PyInstaller)"
python -m PyInstaller --noconfirm --distpath dist StreamRecorderEngine.spec
[ -f "dist/StreamRecorderEngine" ] || fail "PyInstaller no generó dist/StreamRecorderEngine."

echo "== 4/6: motor junto a la app"
mkdir -p app/src-tauri/binaries
cp "dist/StreamRecorderEngine" "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"

echo "== 5/6: app (Tauri)"
cd app
BUNDLES="app"
[ "$WITH_DMG" = "1" ] && BUNDLES="app,dmg"
if [ "$UNSIGNED" = "0" ]; then
  npm run tauri build -- --bundles "$BUNDLES" --config src-tauri/tauri.ci.conf.json
else
  npm run tauri build -- --bundles "$BUNDLES"
fi
cd "$ROOT"

echo "== 6/6: empaquetado y comprobación"
APP="app/src-tauri/target/release/bundle/macos/StreamRecorder.app"
[ -d "$APP" ] || fail "No se generó $APP"

# Nada de versiones anteriores en dist-macos (se subiría al release equivocado).
mkdir -p "$OUT"
rm -f "$OUT"/StreamRecorder-*.zip "$OUT"/*.app.tar.gz "$OUT"/*.app.tar.gz.sig "$OUT"/*.dmg

ZIP="$OUT/StreamRecorder-${VERSION}-macos-arm64.zip"
ditto -c -k --keepParent "$APP" "$ZIP"
[ -s "$ZIP" ] || fail "El zip salió vacío."
cp app/src-tauri/target/release/bundle/macos/*.app.tar.gz "$OUT"/ 2>/dev/null || true
cp app/src-tauri/target/release/bundle/macos/*.app.tar.gz.sig "$OUT"/ 2>/dev/null || true
cp app/src-tauri/target/release/bundle/dmg/*.dmg "$OUT"/ 2>/dev/null || true

if [ "$UNSIGNED" = "0" ]; then
  SIG=$(ls "$OUT"/*.app.tar.gz.sig 2>/dev/null | head -n 1 || true)
  TARBALL=$(ls "$OUT"/*.app.tar.gz 2>/dev/null | head -n 1 || true)
  if [ -z "$SIG" ] || [ -z "$TARBALL" ]; then
    warn "Se pidió firmar pero no se generó el .app.tar.gz con su .sig: macOS no podrá actualizarse solo."
  else
    # La firma lleva dentro el id de la clave: tiene que ser la misma que la pública de la app.
    if python3 - "$EXPECTED_PUB" "$SIG" <<'PY'
import base64, sys

def raw_lines(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if len(lines) >= 2 and lines[0].lower().startswith("untrusted comment"):
        return lines
    # Archivo minisign entero cifrado en base64 (formato de Tauri)
    inner = base64.b64decode(text.strip(), validate=True).decode("utf-8", "replace")
    return [l.strip() for l in inner.splitlines() if l.strip()]

pub_lines = raw_lines(base64.b64decode(sys.argv[1]).decode("utf-8", "replace"))
sig_lines = raw_lines(open(sys.argv[2], encoding="utf-8").read())
try:
    pub = base64.b64decode(pub_lines[1], validate=True)
    sig = base64.b64decode(sig_lines[1], validate=True)
except Exception as exc:
    print(f"no se pudo leer la firma: {exc}")
    raise SystemExit(1)
if pub[2:10] != sig[2:10]:
    print("la firma es de otra clave distinta a la de la app")
    raise SystemExit(1)
PY
    then
      echo "   firma del actualizador: verificada (misma clave que la app)"
    else
      warn "El .sig no corresponde a la clave pública de la app: se aparta para no subirlo por error."
      mv "$SIG" "$OUT/.rechazado-$(basename "$SIG")"
      if [ -n "$TARBALL" ]; then mv "$TARBALL" "$OUT/.rechazado-$(basename "$TARBALL")"; fi
    fi
  fi
fi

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
