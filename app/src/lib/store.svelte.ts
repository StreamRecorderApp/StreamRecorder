// Estado global reactivo de la app (Svelte 5).
import type { EngineState } from "./api";
import { t } from "./i18n.svelte";

export type Toast = { id: number; kind: "ok" | "warn" | "error"; text: string; target?: string | null };
export type Confirm = { title: string; text: string; danger?: boolean; ok: string; resolve: (v: boolean) => void };
export type PlayItem = {
  p: string; name: string; user?: string; platform?: string; date?: string; duration?: string; size?: string;
  fav?: boolean; tags?: string[];
};

export type Section =
  | "overview" | "live" | "viewer" | "models" | "library" | "render"
  | "activity" | "schedule" | "stats" | "system" | "settings" | "model";
const SECTIONS: Section[] = ["overview", "live", "viewer", "models", "library", "render", "activity", "schedule", "stats", "system", "settings"];
const fromHash = (): Section => {
  const h = location.hash.slice(1);
  // nombres antiguos (por si quedaron guardados)
  const old: Record<string, Section> = { rec: "live", log: "system", rendering: "render", resumen: "overview" };
  return (SECTIONS as string[]).includes(h) ? (h as Section) : old[h] ?? "overview";
};

export const app = $state({
  engine: null as EngineState | null,
  connected: false,
  engineError: null as string | null,
  dataDir: "",
  section: fromHash(),
  /** Apartado desde el que se abrió la ficha (para «Volver») */
  back: "live" as Section,
  toasts: [] as Toast[],
  confirm: null as Confirm | null,
  /** Ficha de modelo abierta ('plataforma::usuario') */
  model: null as string | null,
  /** Búsqueda que la Biblioteca aplica al abrirse */
  libraryQuery: null as string | null,
  /** Reproductor de la Biblioteca (ocupa la zona principal) */
  player: null as { list: PlayItem[]; idx: number; onChange?: () => void } | null,
  /** Directo que Directo debe abrir en el visor al mostrarse (nombre de la sesión) */
  watchRequest: null as string | null,
  /** Directo: abrir el formulario de añadir modelo al mostrarse */
  addRequest: false,
  /** Hay un menú o panel encima: los vídeos (ventanas de mpv) se esconden mientras tanto */
  popup: false,
  palette: false,
});

export function go(section: Section) {
  if (app.player) app.player = null;
  app.section = section;
  if (section !== "model") location.hash = section;
}

export function openSheet(key: string) {
  if (app.section !== "model") app.back = app.section;
  app.player = null;
  const [plat, user] = key.split("::");
  // El nombre de la sesión puede venir saneado (sin guiones bajos iniciales...):
  // se abre la ficha de la modelo real si está en la lista.
  const canon = app.engine?.models.find((m) => sameUser(m.user, user ?? "") && samePlatform(m.platform, plat ?? ""));
  app.model = (canon?.key ?? key).toLowerCase();
  app.section = "model";
}

/** Abre la Biblioteca filtrada por una modelo. */
export function showModelVideos(user: string) {
  app.libraryQuery = user;
  go("library");
}

export function openPlayer(list: PlayItem[], idx: number, onChange?: () => void) {
  app.player = { list, idx, onChange };
}

/** Abre un directo en el visor de Directo. */
export function watchLive(name: string) {
  app.watchRequest = name;
  go("viewer");
}

let toastId = 0;
const MAX_TOASTS = 5;
export function toast(text: string, kind: Toast["kind"] = "ok", ms = 4500, target: string | null = null) {
  const id = ++toastId;
  app.toasts.push({ id, kind, text, target });
  if (app.toasts.length > MAX_TOASTS) app.toasts = app.toasts.slice(-MAX_TOASTS);
  setTimeout(() => {
    app.toasts = app.toasts.filter((t) => t.id !== id);
  }, ms);
}

/** Diálogo de confirmación propio (en vez del confirm() del navegador). */
export function confirmDialog(title: string, text: string, opts: { ok?: string; danger?: boolean } = {}): Promise<boolean> {
  return new Promise((resolve) => {
    app.confirm = { title, text, ok: opts.ok ?? t("common.accept"), danger: opts.danger, resolve };
  });
}

/** Muestra el resultado de una acción de la API como aviso. */
export function report(res: { ok: boolean; msg: string }) {
  if (res.msg) toast(res.msg, res.ok ? "ok" : "warn");
}

/** Algo tapa la zona de los vídeos (mpv es una ventana nativa: el HTML no puede ir encima). */
export const covered = () => !!app.confirm || app.popup || app.palette;

/** "usuario-Plataforma-fecha" -> { user, platform } */
export const parseSession = (name: string) => {
  const m = name.match(/^(.+)-(Chaturbate|Stripchat|AmateurTV|CamSoda)-\d{4}-/i);
  if (!m) return { user: name, platform: "" };
  const raw = { user: m[1], platform: m[2] };
  // El nombre de la sesión va saneado para el disco (sin `_` inicial, por ejemplo).
  // Si la modelo está en la lista, se muestra su usuario exacto en la interfaz.
  const canon = app.engine?.models.find(
    (x) => sameUser(x.user, raw.user) && samePlatform(x.platform, raw.platform),
  );
  return canon ? { user: canon.user, platform: canon.platform } : raw;
};

/** Normaliza un usuario igual que `safe_component` del motor (para nombres de sesión). */
export const normUser = (value: string) => {
  const clean = (value ?? "").trim().replace(/[^A-Za-z0-9_.-]+/g, "_").replace(/^[._-]+/, "");
  return clean.slice(0, 64).replace(/[. ]+$/, "").toLowerCase();
};

/** Compara usuarios teniendo en cuenta que la sesión guarda el nombre saneado. */
export const sameUser = (a: string, b: string) => normUser(a) === normUser(b);

/** Normaliza una plataforma para comparar claves de sesión/modelo. */
export const normPlatform = (value: string) => (value ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");

/** Plataformas equivalentes aunque la sesión use el nombre visible ("AmateurTV"). */
export const samePlatform = (a: string, b: string) => normPlatform(a) === normPlatform(b);

/** Clave canónica para relacionar una modelo con su grabación activa. */
export const modelKey = (platform: string, user: string) => `${normPlatform(platform)}::${normUser(user)}`;
