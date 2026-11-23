// Estado global reactivo de la app (Svelte 5).
import type { EngineState } from "./api";

export type Toast = { id: number; kind: "ok" | "warn" | "error"; text: string };
export type Confirm = { title: string; text: string; danger?: boolean; ok: string; resolve: (v: boolean) => void };
export type PlayItem = { p: string; name: string; user?: string; platform?: string; date?: string; duration?: string; size?: string };

export const app = $state({
  engine: null as EngineState | null,
  connected: false,
  engineError: null as string | null,
  dataDir: "",
  section: (["rec", "render", "library", "log", "settings"].includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : "rec") as "rec" | "render" | "library" | "log" | "settings",
  toasts: [] as Toast[],
  confirm: null as Confirm | null,
  player: null as { list: PlayItem[]; idx: number; onChange?: () => void } | null,
});

export function openPlayer(list: PlayItem[], idx: number, onChange?: () => void) {
  app.player = { list, idx, onChange };
}

let toastId = 0;
export function toast(text: string, kind: Toast["kind"] = "ok", ms = 4500) {
  const id = ++toastId;
  app.toasts.push({ id, kind, text });
  setTimeout(() => {
    app.toasts = app.toasts.filter((t) => t.id !== id);
  }, ms);
}

/** Diálogo de confirmación propio (en vez del confirm() del navegador). */
export function confirmDialog(title: string, text: string, opts: { ok?: string; danger?: boolean } = {}): Promise<boolean> {
  return new Promise((resolve) => {
    app.confirm = { title, text, ok: opts.ok ?? "Aceptar", danger: opts.danger, resolve };
  });
}

/** Muestra el resultado de una acción de la API como aviso. */
export function report(res: { ok: boolean; msg: string }) {
  if (res.msg) toast(res.msg, res.ok ? "ok" : "warn");
}
