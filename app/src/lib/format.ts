import { i18n, t, tp } from "./i18n.svelte";
import { localeTag } from "./locales";

export function duration(sec: number | null | undefined): string {
  if (sec == null || !isFinite(sec) || sec < 0) return "--:--";
  const s = Math.round(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(r).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function age(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  return s < 120 ? `${s}s` : `${Math.floor(s / 60)}m`;
}

export function ageLevel(sec: number): "ok" | "warn" | "bad" {
  return sec > 45 ? "bad" : sec > 20 ? "warn" : "ok";
}

export function gb(v: number | null): string {
  if (v == null) return "?";
  return v >= 1024 ? `${(v / 1024).toFixed(2)} TB` : `${Math.round(v)} GB`;
}

export function mb(v: number | null): string {
  if (v == null) return "-";
  return v >= 1024 ? `${(v / 1024).toFixed(2)} GB` : `${Math.round(v)} MB`;
}

/** Espectadores: 2.3K por defecto, 2,286 si se piden exactos. */
export function formatViewers(n: number | null | undefined, exact = false): string {
  if (n == null || !isFinite(n) || n < 0) return "—";
  const v = Math.round(n);
  if (exact) return v.toLocaleString(localeTag(i18n.lang));
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (v >= 1000) return `${(v / 1000).toFixed(1).replace(/\.0$/, "")}K`;
  return String(v);
}

export const platformName = (p: string) =>
  ({ chaturbate: "Chaturbate", stripchat: "Stripchat", amateurtv: "AmateurTV", camsoda: "CamSoda" })[p.toLowerCase()] ?? p;

/** Orden fijo de plataformas: Chaturbate, Stripchat, AmateurTV, CamSoda; el resto alfabético. */
export const PLATFORM_ORDER = ["Chaturbate", "Stripchat", "AmateurTV", "CamSoda"];
export function platformRank(name: string): number {
  const i = PLATFORM_ORDER.indexOf(platformName(name || ""));
  return i < 0 ? PLATFORM_ORDER.length : i;
}
export const comparePlatforms = (a: string, b: string) =>
  platformRank(a) - platformRank(b) || platformName(a).localeCompare(platformName(b), localeTag(i18n.lang), { sensitivity: "base" });

/** Segundos -> "2 h 15 min", "35 min", "0 min" */
export function hm(sec: number): string {
  const m = Math.round(sec / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h} h ${m % 60} min` : `${h} h`;
}

/** Hace cuánto (epoch en segundos) en palabras */
export function since(epoch: number): string {
  const d = (Date.now() / 1000 - epoch) / 86400;
  if (d < 1) return t("time.today");
  if (d < 2) return t("time.yesterday");
  if (d < 30) return t("time.daysAgo", { n: Math.floor(d) });
  return tp("time.monthsAgo", Math.floor(d / 30));
}
