// Aviso de versión nueva y actualización desde la propia app.
// Usa el plugin updater de Tauri: consulta el último release publicado y, si hay
// una versión nueva firmada, la descarga, la instala y reinicia la app.
import { getVersion } from "@tauri-apps/api/app";
import { invoke } from "@tauri-apps/api/core";
import { relaunch } from "@tauri-apps/plugin-process";
import { check, type Update } from "@tauri-apps/plugin-updater";

type Available = { version: string; notes: string };

export const updates = $state({
  current: "",
  checking: false,
  available: null as Available | null,
  installing: false,
  progress: -1, // % descargado; -1 mientras no se sepa
  error: "",
  checked: false,
  dialog: false, // ¿está abierta la ventana con las notas del parche?
});

let pending: Update | null = null;

export async function loadVersion(): Promise<void> {
  try {
    updates.current = await getVersion();
  } catch {
    /* fuera de Tauri (navegador de desarrollo) no hay versión */
  }
}

/** Busca una versión nueva. Devuelve true si la hay. `interactive` deja el error visible. */
export async function checkUpdates(interactive = true): Promise<boolean> {
  if (updates.checking || updates.installing) return false;
  updates.checking = true;
  updates.error = "";
  try {
    pending = await check();
    updates.available = pending ? { version: pending.version, notes: pending.body ?? "" } : null;
    if (!pending) updates.dialog = false;
    updates.checked = true;
    return pending !== null;
  } catch (e) {
    updates.available = null;
    updates.dialog = false;
    if (interactive) updates.error = e instanceof Error ? e.message : String(e);
    return false;
  } finally {
    updates.checking = false;
  }
}

/** Abre la ventana con las notas del parche (al detectar una versión nueva o al pulsar Actualizar). */
export function openUpdateDialog(): void {
  if (!updates.available) return;
  updates.error = "";
  updates.dialog = true;
}

const DISMISSED_KEY = "sr_update_dismissed";

/** Versión que el usuario descartó (cerró el diálogo sin actualizar). */
export function dismissedUpdateVersion(): string {
  try {
    return localStorage.getItem(DISMISSED_KEY) ?? "";
  } catch {
    return "";
  }
}

/** ¿Debe abrirse el diálogo solo al arrancar? No si el usuario ya descartó esa misma versión. */
export function shouldAutoOpenUpdateDialog(): boolean {
  return !!updates.available && updates.available.version !== dismissedUpdateVersion();
}

/** Cierra la ventana sin actualizar. No se puede cerrar mientras se está instalando. */
export function closeUpdateDialog(): void {
  if (updates.installing) return;
  // Recordar la versión para no volver a abrir el diálogo automáticamente en cada arranque.
  if (updates.available) {
    try {
      localStorage.setItem(DISMISSED_KEY, updates.available.version);
    } catch {
      /* sin almacenamiento */
    }
  }
  updates.dialog = false;
}

/** Descarga e instala la versión encontrada y reinicia la app. */
export async function installUpdate(): Promise<void> {
  if (!pending || updates.installing) return;
  updates.installing = true;
  updates.progress = -1;
  updates.error = "";
  let total = 0;
  let done = 0;
  let stopped = false;
  try {
    await pending.download((event) => {
      if (event.event === "Started") {
        total = event.data.contentLength ?? 0;
        updates.progress = total ? 0 : -1;
      } else if (event.event === "Progress") {
        done += event.data.chunkLength;
        if (total) updates.progress = Math.min(99, Math.round((done / total) * 100));
      } else if (event.event === "Finished") {
        updates.progress = 100;
      }
    });
    // El instalador reemplaza StreamRecorderEngine.exe: hay que cerrar el motor antes
    // o Windows no puede sobrescribirlo mientras sigue en ejecución.
    await invoke("stop_engine");
    stopped = true;
    await pending.install();
    await relaunch();
  } catch (e) {
    updates.error = e instanceof Error ? e.message : String(e);
    updates.installing = false;
    if (stopped) {
      // La instalación no llegó a completarse: se vuelve a levantar el motor.
      invoke("restart_engine").catch(() => {});
    }
  }
}
