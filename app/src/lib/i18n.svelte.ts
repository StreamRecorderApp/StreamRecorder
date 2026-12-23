// Idioma de la interfaz: castellano o inglés.
// Por defecto, el del sistema: castellano si el SO está en español; si no, inglés.
import { en } from "./locales/en";
import { es } from "./locales/es";
import { post, syncLang } from "./api";
import { invoke } from "@tauri-apps/api/core";

export type Lang = "es" | "en";
export const LANGS: { id: Lang; label: string }[] = [
  { id: "es", label: "Castellano" },
  { id: "en", label: "English" },
];

function detect(): Lang {
  let stored: string | null = null;
  try {
    stored = localStorage.getItem("sr_lang");
  } catch {
    /* sin almacenamiento */
  }
  if (stored === "es" || stored === "en") return stored;
  return (navigator.language || "").toLowerCase().startsWith("es") ? "es" : "en";
}

export const i18n = $state({ lang: detect() });
try {
  document.documentElement.lang = i18n.lang;
} catch {
  /* fuera del navegador */
}

export function setLang(lang: Lang): void {
  i18n.lang = lang;
  try {
    localStorage.setItem("sr_lang", lang);
  } catch {
    /* sin almacenamiento */
  }
  try {
    document.documentElement.lang = lang;
  } catch {
    /* fuera del navegador */
  }
  syncLang(lang);
  // El motor también lo necesita (avisos, motivos de plataforma, panel web)
  post("/api/lang", { lang }).catch(() => {});
  // Y la bandeja del sistema, que dibuja Rust
  invoke("set_language", { lang }).catch(() => {});
}

/** Al arrancar (ya con el motor en marcha): que el motor use el mismo idioma. */
export function initLang(): void {
  syncLang(i18n.lang);
  post("/api/lang", { lang: i18n.lang }).catch(() => {});
  invoke("set_language", { lang: i18n.lang }).catch(() => {});
}

/** Texto traducido. `vars` sustituye los marcadores {nombre} del texto. */
export function t(key: string, vars?: Record<string, string | number>): string {
  const table = i18n.lang === "es" ? es : en;
  let text = table[key] ?? en[key] ?? es[key] ?? key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) text = text.split(`{${name}}`).join(String(value));
  }
  return text;
}

/** Plural: usa key.one o key.other según `n`. */
export function tp(key: string, n: number, vars: Record<string, string | number> = {}): string {
  return t(`${key}.${n === 1 ? "one" : "other"}`, { n, ...vars });
}

// El motor manda el estado en castellano (es su identificador interno): aquí se muestra traducido.
const STATE_KEYS: Record<string, string> = {
  "Grabando": "state.recording",
  "En espera (límite)": "state.waiting",
  "No grabable": "state.unrecordable",
  "Pausado": "state.paused",
  "En pausa": "state.stopped",
  "Fuera del modo solo": "state.outFocus",
  "Vigilando": "state.watching",
};

export function stateLabel(state: string): string {
  const key = STATE_KEYS[state];
  return key ? t(key) : state;
}
