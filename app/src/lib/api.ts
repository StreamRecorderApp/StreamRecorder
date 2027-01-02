// Conexión con el motor (HTTP + eventos en directo).
import { invoke } from "@tauri-apps/api/core";

export type ActiveRec = { name: string; media: string; mb: number; age: number; thumb: string | null; resolution?: string | null };
export type Model = {
  key: string; platform: string; user: string; source: string; state: string;
  paused: boolean; notify: boolean; focus: boolean; priority: number; reason: string | null; thumb: string | null;
  auto_tags?: string[];
  settings?: Record<string, string | boolean>;
  viewers?: number | null;
};
export type RenderItem = {
  name: string; pct: number | null; label: string; elapsed_str: string; duration_str: string; is_working: boolean;
};
export type HistoryItem = {
  name: string; ok: boolean; video_secs: number | null; render_secs: number; finished: string;
  codec: string; size_mb: number | null; p: string | null; parts?: number;
};
export type PendingMergeItem = {
  name: string; user: string; platform: string; remaining: number | null;
};
export type Disk = { drive: string; label: string; free_gb: number | null; level: "ok" | "warn" | "low" };
export type EngineState = {
  recording: { enabled: boolean; paused_until?: number | null; schedule_paused?: string | null; active_count: number; total_models: number; disk_warning: string | null; focus: string[]; limit: number; waiting: number };
  active: ActiveRec[];
  models: Model[];
  render: {
    queue_count: number; items: RenderItem[]; history: HistoryItem[]; pending_merge: number;
    pending_merge_items?: PendingMergeItem[];
    merge_gap_minutes: number; min_recording_seconds: number;
  };
  disks: Disk[];
  log_errors: number;
  viewers_exact?: boolean;
};
export type ModelStats = {
  key: string; user: string; platform: string; count: number; bytes: number; size: string;
  seconds: number; duration: string; avg: string; first: string; last: string; last_epoch: number;
  hours: number[]; weekdays: number[];
};
export type StatsResponse = {
  models: ModelStats[]; total_seconds: number; total_duration: string; total_size: string; total_count: number;
};
export type ProfileMedia = {
  id: string; kind: "photo" | "video"; title: string; source: string;
  origin: "platform" | "online"; host: string; video?: boolean;
};
export type Profile = {
  ok: boolean; msg?: string; cached?: boolean; stale?: boolean; fetched_at?: number;
  display_name?: string | null; real_name?: string | null; birth_date?: string | null;
  about?: string; languages?: string[]; interests?: string[]; interests_label?: string;
  interests_label_key?: string;
  followers?: number | null; age?: number | null; location?: string | null; status_text?: string | null;
  last_broadcast?: string | null; room_url?: string; avatar_url?: string | null;
  avatar_from?: string; links?: string[]; wishlist?: string | null; extra?: { key: string; value: string }[];
  media?: ProfileMedia[];
};
export type PostsSummaryBucket = { total: number; downloaded: number; missing: number };
export type PostsSummary = {
  ok?: boolean; key?: string;
  videos: PostsSummaryBucket; images: PostsSummaryBucket; avatars: PostsSummaryBucket;
};
export type ApiResult = { ok: boolean; msg: string; [k: string]: unknown };

// En desarrollo (navegador) se puede indicar el puerto del motor: ?engine=8095 y el token ?token=...
const devPort = new URLSearchParams(location.search).get("engine");
const devToken = new URLSearchParams(location.search).get("token");
let base = `http://127.0.0.1:${devPort ?? "8085"}`;
let token = devToken ?? "";

export async function loadEngineInfo(): Promise<{ base_url: string; data_dir: string; token?: string; error: string | null }> {
  const info = await invoke<{ base_url: string; data_dir: string; token?: string; error: string | null }>("engine_info");
  if (!devPort) base = info.base_url;
  if (!devToken && info.token) token = info.token;
  return info;
}

export const url = (path: string) => {
  if (path.startsWith("http")) return path;
  const full = base + path;
  if (!token) return full;
  return full + (full.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(token);
};

// Idioma de la interfaz para el motor: se manda en cada petición (X-SR-Lang). Los eventos
// SSE usan el idioma general del motor (POST /api/lang), no uno por conexión.
import { detectLang, normalizeLang } from "./locales";
let lang = detectLang();

/** La app avisa al motor del idioma elegido (al arrancar y al cambiarlo en Ajustes). */
export function syncLang(next: string): void {
  lang = normalizeLang(next);
}

function headers(extra: Record<string, string> = {}): Record<string, string> {
  const h: Record<string, string> = { ...extra, "X-SR-Lang": lang };
  if (token) h["X-SR-Token"] = token;
  return h;
}

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(url(path), { cache: "no-store", headers: headers() });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json() as Promise<T>;
}

export async function post<T = ApiResult>(path: string, body: unknown = {}): Promise<T> {
  const r = await fetch(url(path), {
    method: "POST",
    headers: headers({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json() as Promise<T>;
}

export async function ping(): Promise<boolean> {
  try {
    const r = await fetch(url("/api/ping"), { cache: "no-store" });
    return r.ok;
  } catch {
    return false;
  }
}

/** Suscripción a los eventos del motor, con reconexión automática. Devuelve la función para cerrarla. */
export function subscribe(handlers: {
  onState: (s: EngineState) => void;
  onNotify: (n: { title: string; message: string; target?: string | null }) => void;
  onConnection: (connected: boolean) => void;
}): () => void {
  let es: EventSource | null = null;
  let closed = false;
  let retry: ReturnType<typeof setTimeout> | null = null;

  // Desarrollo/capturas: ?poll consulta el estado en vez de mantener la conexión de eventos abierta
  if (new URLSearchParams(location.search).has("poll")) {
    const tick = async () => {
      try {
        handlers.onState(await get<EngineState>("/api/state"));
        handlers.onConnection(true);
      } catch {
        handlers.onConnection(false);
      }
    };
    tick();
    const t = setInterval(tick, 2000);
    return () => clearInterval(t);
  }

  const open = () => {
    if (closed) return;
    // El estado llega del productor común (idioma general del motor, que la app fija con
    // /api/lang): no se manda idioma por conexión o las conexiones abiertas se quedarían
    // con el anterior al cambiarlo en Ajustes.
    es = new EventSource(url("/api/events"));
    es.addEventListener("state", (ev) => {
      handlers.onConnection(true);
      handlers.onState(JSON.parse((ev as MessageEvent).data));
    });
    es.addEventListener("notify", (ev) => handlers.onNotify(JSON.parse((ev as MessageEvent).data)));
    es.onerror = () => {
      handlers.onConnection(false);
      es?.close();
      if (!closed) retry = setTimeout(open, 2000);
    };
  };
  open();
  return () => {
    closed = true;
    if (retry) clearTimeout(retry);
    es?.close();
  };
}
