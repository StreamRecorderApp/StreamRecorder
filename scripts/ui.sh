# Helpers de salida para los scripts de test/build de macOS.
# Uso: source scripts/ui.sh; UI_PREFIX="Test"; ui_step "nombre" "log" comando args...
# shellcheck shell=bash

UI_PREFIX="${UI_PREFIX:-Paso}"
UI_STEP=0
UI_SPIN=("⠋" "⠙" "⠹" "⠸" "⠼" "⠴" "⠦" "⠧" "⠇" "⠏")
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then UI_COLOR=1; else UI_COLOR=0; fi

ui_step() {
  local name="$1" log="$2"
  shift 2
  UI_STEP=$((UI_STEP + 1))
  local label="$UI_PREFIX $UI_STEP - $name"
  local code=0 pid i=0 frame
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
