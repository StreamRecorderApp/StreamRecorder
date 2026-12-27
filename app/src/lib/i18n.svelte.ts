// Idioma de la interfaz: los idiomas disponibles viven en ./locales.
// Por defecto, el del sistema si está soportado; si no, inglés.
import { post, syncLang } from "./api";
import { invoke } from "@tauri-apps/api/core";
import {
  DEFAULT_LANG, LANGS, detectLang, messagesFor, normalizeLang, type Lang,
} from "./locales";

export type { Lang };
export { LANGS };

export const i18n = $state({ lang: detectLang() });
try {
  document.documentElement.lang = i18n.lang;
} catch {
  /* fuera del navegador */
}

function trayLabels(): string[] {
  return [t("tray.open"), t("tray.toggle"), t("tray.quit")];
}

export function setLang(lang: Lang): void {
  i18n.lang = normalizeLang(lang);
  try {
    localStorage.setItem("sr_lang", i18n.lang);
  } catch {
    /* sin almacenamiento */
  }
  try {
    document.documentElement.lang = i18n.lang;
  } catch {
    /* fuera del navegador */
  }
  syncLang(i18n.lang);
  // El motor también lo necesita (avisos, motivos de plataforma, panel web)
  post("/api/lang", { lang: i18n.lang }).catch(() => {});
  // Y la bandeja del sistema, que dibuja Rust (le pasamos los textos ya traducidos)
  invoke("set_language", { lang: i18n.lang, labels: trayLabels() }).catch(() => {});
}

/** Al arrancar (ya con el motor en marcha): que el motor use el mismo idioma. */
export function initLang(): void {
  syncLang(i18n.lang);
  post("/api/lang", { lang: i18n.lang }).catch(() => {});
  invoke("set_language", { lang: i18n.lang, labels: trayLabels() }).catch(() => {});
}

/** Texto traducido. `vars` sustituye los marcadores {nombre} del texto. */
export function t(key: string, vars?: Record<string, string | number>): string {
  const table = messagesFor(i18n.lang);
  const fallback = messagesFor(DEFAULT_LANG);
  let text = table[key] ?? fallback[key] ?? key;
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
