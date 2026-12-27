// Registro de idiomas de la interfaz.
//
// Para añadir un idioma: crea `locales/<código>.ts` con las mismas claves que
// `en.ts`, impórtalo y añádelo a `LANGUAGES` con su etiqueta y etiqueta regional
// (para números/fechas). El selector de Ajustes, la validación y el resto de la
// app se actualizan solos. `en.ts` es el idioma de reserva.
import { en } from "./en";
import { es } from "./es";

const LANGUAGES = {
  es: { label: "Castellano", locale: "es-ES", messages: es },
  en: { label: "English", locale: "en-GB", messages: en },
} satisfies Record<string, { label: string; locale: string; messages: Record<string, string> }>;

export type Lang = keyof typeof LANGUAGES;
export const DEFAULT_LANG: Lang = "en";
export const LANGS = (Object.keys(LANGUAGES) as Lang[]).map((id) => ({ id, label: LANGUAGES[id].label }));

export function isLang(value: unknown): value is Lang {
  return typeof value === "string" && Object.prototype.hasOwnProperty.call(LANGUAGES, value);
}

export function normalizeLang(value: unknown): Lang {
  const code = String(value ?? "").trim().toLowerCase().replace("_", "-");
  if (isLang(code)) return code;
  const base = code.split("-", 1)[0];
  return isLang(base) ? base : DEFAULT_LANG;
}

export function localeTag(lang: string): string {
  return isLang(lang) ? LANGUAGES[lang].locale : LANGUAGES[DEFAULT_LANG].locale;
}

export function messagesFor(lang: Lang): Record<string, string> {
  return LANGUAGES[lang]?.messages ?? LANGUAGES[DEFAULT_LANG].messages;
}

/** Idioma guardado en este equipo o, si no, el del sistema (si tiene traducción). */
export function detectLang(): Lang {
  let stored: string | null = null;
  try {
    stored = localStorage.getItem("sr_lang");
  } catch {
    /* sin almacenamiento */
  }
  if (isLang(stored)) return stored;
  const nav = (typeof navigator === "undefined" ? "" : navigator.language || "").toLowerCase().replace("_", "-");
  const base = nav.split("-", 1)[0];
  if (isLang(nav)) return nav;
  if (isLang(base)) return base;
  return DEFAULT_LANG;
}
