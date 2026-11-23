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

export const platformName = (p: string) =>
  ({ chaturbate: "Chaturbate", stripchat: "Stripchat", amateurtv: "AmateurTV", camsoda: "CamSoda" })[p.toLowerCase()] ?? p;
