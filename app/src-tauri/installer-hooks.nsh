; Hooks del instalador NSIS de Windows (Tauri los inserta en su plantilla).
; Se ejecuta antes de extraer los archivos.

!macro NSIS_HOOK_PREINSTALL
  ; Al actualizar desde la app, el motor (sidecar) puede seguir en marcha y bloquear
  ; StreamRecorderEngine.exe. Se pide un cierre ordenado y, si no responde, se fuerza.
  nsExec::Exec 'powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Method POST http://127.0.0.1:8085/api/shutdown -TimeoutSec 2 | Out-Null } catch {}; Start-Sleep -Seconds 3"'
  Pop $0
  nsExec::Exec '"$SYSDIR\taskkill.exe" /F /T /IM StreamRecorderEngine.exe'
  Pop $0
!macroend
