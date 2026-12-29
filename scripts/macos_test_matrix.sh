#!/usr/bin/env bash
# Matriz de tests obligatoria en macOS: todas las versiones soportadas de Python,
# Node y Rust. Si un solo test falla o falta una herramienta, termina con error
# y packaging/macos/build.sh no compila nada (ni betas ni releases).
#
# Uso:
#   bash scripts/macos_test_matrix.sh [--no-install]
#
# Por defecto instala las versiones que falten: Python con Homebrew (python@3.12..3.15)
# y Node con los tarballs oficiales de nodejs.org verificados por SHA-256 (node 20/22/24/26).
# Con --no-install falla si falta alguna.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PYTHON_VERSIONS=("3.12" "3.13" "3.14" "3.15")
NODE_VERSIONS=("20" "22" "24" "26")
AUTO_INSTALL=1
for arg in "$@"; do
  case "$arg" in
    --no-install) AUTO_INSTALL=0 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "[X] Argumento desconocido: $arg" >&2; exit 2 ;;
  esac
done

fail() { echo "[X] $1" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

[ "$(uname -s)" = "Darwin" ] || fail "Este script es solo para macOS."
have python3 || fail "Falta python3."
have cargo || fail "Falta Rust: curl https://sh.rustup.rs -sSf | sh"
have ffmpeg || fail "Falta ffmpeg: brew install ffmpeg"
have ffprobe || fail "Falta ffprobe: brew install ffmpeg"
if [ "$AUTO_INSTALL" = "1" ] && ! have brew; then
  fail "Falta Homebrew para instalar las versiones de Python que falten (o usa --no-install)."
fi
have curl || fail "Falta curl para descargar Node si hiciera falta."
have tar || fail "Falta tar."

export HOMEBREW_NO_AUTO_UPDATE="${HOMEBREW_NO_AUTO_UPDATE:-1}"
UI_PREFIX="Test"
# shellcheck disable=SC1091
source "$ROOT/scripts/ui.sh"
LOG_DIR="$ROOT/build/test-logs"
mkdir -p "$LOG_DIR"
FAILED=0
TOTAL=0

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
  TOTAL=$((TOTAL + 1))
  if ! ui_step "$1" "$2" "${@:3}"; then
    FAILED=$((FAILED + 1))
  fi
}

for v in "${PYTHON_VERSIONS[@]}"; do
  run_test "Python $v · tests" "$LOG_DIR/python-$v.log" test_python_version "$v"
done
for v in "${NODE_VERSIONS[@]}"; do
  run_test "Node $v · check + build" "$LOG_DIR/node-$v.log" test_node_version "$v"
done
run_test "Rust · cargo check" "$LOG_DIR/rust.log" test_rust
run_test "Scripts · sintaxis bash" "$LOG_DIR/scripts.log" test_scripts

echo
if [ "$FAILED" -ne 0 ]; then
  echo "[X] $FAILED de $TOTAL tests fallaron. Logs en build/test-logs/." >&2
  exit 1
fi
echo "[OK] $TOTAL/$TOTAL tests correctos (Python ${PYTHON_VERSIONS[*]} · Node ${NODE_VERSIONS[*]} · Rust)"
