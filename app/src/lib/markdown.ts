// Renderizador Markdown mínimo para las notas de la actualización.
// Solo cubre lo que usan las notas del parche (encabezados, listas, negrita,
// código, enlaces y referencias a issues). Escapa el HTML primero para que las
// notas nunca puedan inyectar etiquetas.

const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

const ISSUE_BASE = "https://github.com/StreamRecorderApp/StreamRecorder/issues/";

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => ESCAPES[ch] ?? ch);
}

function renderInline(raw: string): string {
  let text = escapeHtml(raw);
  const codes: string[] = [];
  // El código se guarda aparte para que la negrita o los enlaces no lo toquen.
  text = text.replace(/`([^`]+)`/g, (_m, code: string) => {
    codes.push(`<code>${code}</code>`);
    return `\u0000${codes.length - 1}\u0000`;
  });
  text = text.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    (_m, label: string, url: string) =>
      `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`,
  );
  text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  // Referencias tipo "(issue #18)" a enlaces clicables al issue.
  text = text.replace(
    /\(issue #(\d+)\)/g,
    (_m, n: string) =>
      `(issue <a class="issue" href="${ISSUE_BASE}${n}" target="_blank" rel="noopener noreferrer">#${n}</a>)`,
  );
  text = text.replace(/\u0000(\d+)\u0000/g, (_m, i: string) => codes[Number(i)] ?? "");
  return text;
}

/** Convierte las notas del parche (Markdown) a HTML seguro. */
export function renderMarkdown(source: string): string {
  const lines = String(source ?? "").replace(/\r\n?/g, "\n").split("\n");
  const html: string[] = [];
  let list: "ul" | "ol" | null = null;
  let items: string[] = [];
  let para: string[] = [];
  let fence: string[] | null = null;

  const flushPara = () => {
    if (para.length) {
      html.push(`<p>${renderInline(para.join(" "))}</p>`);
      para = [];
    }
  };
  const flushList = () => {
    if (list) {
      html.push(`<${list}>${items.map((it) => `<li>${renderInline(it)}</li>`).join("")}</${list}>`);
      list = null;
      items = [];
    }
  };

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (fence !== null) {
      if (trimmed.startsWith("```")) {
        html.push(`<pre><code>${escapeHtml(fence.join("\n"))}</code></pre>`);
        fence = null;
      } else {
        fence.push(rawLine);
      }
      continue;
    }
    if (trimmed.startsWith("```")) {
      flushPara();
      flushList();
      fence = [];
      continue;
    }
    const heading = trimmed.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      flushPara();
      flushList();
      const level = Math.min(4, Math.max(2, heading[1].length));
      html.push(`<h${level}>${renderInline(heading[2].trim())}</h${level}>`);
      continue;
    }
    if (!trimmed) {
      flushPara();
      flushList();
      continue;
    }
    const bullet = rawLine.match(/^\s*[-*+]\s+(.*)$/);
    if (bullet) {
      flushPara();
      if (list !== "ul") {
        flushList();
        list = "ul";
      }
      items.push(bullet[1].trim());
      continue;
    }
    const numbered = rawLine.match(/^\s*\d+[.)]\s+(.*)$/);
    if (numbered) {
      flushPara();
      if (list !== "ol") {
        flushList();
        list = "ol";
      }
      items.push(numbered[1].trim());
      continue;
    }
    // Línea de continuación de un elemento de lista (las notas suelen venir partidas).
    if (list) {
      items[items.length - 1] += " " + trimmed;
      continue;
    }
    para.push(trimmed);
  }
  if (fence !== null) html.push(`<pre><code>${escapeHtml(fence.join("\n"))}</code></pre>`);
  flushPara();
  flushList();
  return html.join("\n");
}

// Marcas de idioma en las notas: `<!-- lang:es -->` o una cabecera `## English`, `## Español`...
import { LANGS, DEFAULT_LANG } from "./locales";

const COMMENT_MARK = /^<!--\s*lang:([a-z]{2}(?:-[a-z0-9]+)?)\s*-->$/i;
const HEADING_MARK = /^#{2,3}\s+(.+?)\s*$/;
const HEADING_ALIASES: Record<string, string> = {
  english: "en", español: "es", espanol: "es", spanish: "es",
};

function langOfHeading(heading: string): string | null {
  const label = heading.trim().toLowerCase();
  if (HEADING_ALIASES[label]) return HEADING_ALIASES[label];
  const hit = LANGS.find((l) => l.id.toLowerCase() === label || l.label.toLowerCase() === label);
  return hit ? hit.id : null;
}

/** Elige la sección de notas del idioma indicado; si no viene marcada, devuelve el texto tal cual. */
export function pickLocalizedNotes(raw: string, lang: string): string {
  if (!raw) return "";
  const lines = raw.replace(/\r\n?/g, "\n").split("\n");
  const hasCommentMark = lines.some((line) => COMMENT_MARK.test(line.trim()));
  let marked = false;
  let current: string | null = null;
  const sections: Record<string, string[]> = {};
  for (const line of lines) {
    const trimmed = line.trim();
    const comment = hasCommentMark ? trimmed.match(COMMENT_MARK) : null;
    const heading = !hasCommentMark ? trimmed.match(HEADING_MARK) : null;
    const code = comment ? comment[1].toLowerCase() : heading ? langOfHeading(heading[1]) : null;
    if (code) {
      marked = true;
      current = code;
      if (!(current in sections)) sections[current] = [];
      continue;
    }
    if (current) sections[current].push(line);
  }
  if (!marked) return raw.trim();
  const want = lang.toLowerCase().split("-", 1)[0];
  const chosen = sections[want] ?? sections[DEFAULT_LANG] ?? sections.en
    ?? Object.values(sections)[0] ?? [];
  return chosen.join("\n").trim();
}
