// Preferencias visuales de la interfaz: tema, posición de las pestañas y esquina de avisos.
// Se guardan en el navegador (localStorage) porque son solo de esta ventana.

export type Theme = "oled" | "dark" | "light";
export type NavLayout = "vertical" | "horizontal";
export type Corner = "tl" | "tr" | "bl" | "br";

const KEYS = {
  theme: "sr_theme",
  nav: "sr_nav",
  corner: "sr_notify_corner",
} as const;

function read<T extends string>(key: string, fallback: T, allowed: readonly T[]): T {
  try {
    const v = localStorage.getItem(key);
    if (v && (allowed as readonly string[]).includes(v)) return v as T;
  } catch {
    /* sin almacenamiento */
  }
  return fallback;
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* sin almacenamiento */
  }
}

export const ui = $state({
  theme: read<Theme>(KEYS.theme, "dark", ["oled", "dark", "light"]),
  nav: read<NavLayout>(KEYS.nav, "vertical", ["vertical", "horizontal"]),
  corner: read<Corner>(KEYS.corner, "br", ["tl", "tr", "bl", "br"]),
  bellOpen: false,
});

function apply(): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = ui.theme;
  root.dataset.nav = ui.nav;
  root.dataset.corner = ui.corner;
}

apply();

export function setTheme(theme: Theme): void {
  ui.theme = theme;
  write(KEYS.theme, theme);
  apply();
}

export function setNav(nav: NavLayout): void {
  ui.nav = nav;
  write(KEYS.nav, nav);
  apply();
}

export function setCorner(corner: Corner): void {
  ui.corner = corner;
  write(KEYS.corner, corner);
  apply();
}
