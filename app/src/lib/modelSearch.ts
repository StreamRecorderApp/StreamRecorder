// Buscar modelos pegando el enlace de su sala (issue #20).
// Acepta enlaces con o sin https://, con o sin barra final, subdominios de idioma
// (es.stripchat.com, stripchat.com/es/...) y devuelve la plataforma normalizada
// igual que el motor (chaturbate, stripchat, amateurtv, camsoda).

export type ModelLink = { platform: string; user: string };

type HostSpec = { test: (host: string) => boolean; platform: string; localePath?: boolean };

const PLATFORMS: HostSpec[] = [
  { test: (h) => h === "chaturbate.com" || h.endsWith(".chaturbate.com"), platform: "chaturbate" },
  { test: (h) => h === "stripchat.com" || h.endsWith(".stripchat.com"), platform: "stripchat", localePath: true },
  {
    test: (h) => h === "amateur.tv" || h.endsWith(".amateur.tv") || h === "amateurtv.com" || h === "es.amateur",
    platform: "amateurtv",
    localePath: true,
  },
  { test: (h) => h === "camsoda.com" || h.endsWith(".camsoda.com"), platform: "camsoda" },
];

const LINKISH = /^(?:https?:\/\/)?(?:www\.)?(?:[a-z0-9-]+\.)*(?:chaturbate\.com|stripchat\.com|amateur\.tv|amateurtv\.com|camsoda\.com)(?:[/?#]|$)/i;
const LOCALE_SEGMENT = /^[a-z]{2}$/i;
const USER_RE = /^[A-Za-z0-9_.-]{1,64}$/;

export function parseModelLink(input: string): ModelLink | null {
  const raw = String(input ?? "").trim();
  if (!raw || !LINKISH.test(raw)) return null;
  let url: URL;
  try {
    const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : `https://${raw.replace(/^\/\//, "")}`;
    url = new URL(withScheme);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  const host = url.hostname.toLowerCase().replace(/^www\./, "");
  const spec = PLATFORMS.find((p) => p.test(host));
  if (!spec) return null;
  let parts: string[];
  try {
    parts = url.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  } catch {
    return null;
  }
  if (spec.localePath && parts.length > 1 && LOCALE_SEGMENT.test(parts[0])) parts = parts.slice(1);
  const user = parts[0] ?? "";
  if (!USER_RE.test(user)) return null;
  return { platform: spec.platform, user };
}

/** True si el modelo pertenece exactamente a la plataforma y usuario del enlace pegado. */
export function modelMatchesLink(model: { platform: string; user: string }, link: ModelLink): boolean {
  return model.platform.toLowerCase() === link.platform
    && model.user.trim().toLowerCase() === link.user.toLowerCase();
}
