import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { marked } from 'marked';

const __dirname = path.dirname(new URL(import.meta.url).pathname);
const ROOT = path.resolve(__dirname, '../..');
const SRC_DOCS = path.join(ROOT, 'website/docs');
const OUT = path.join(__dirname, 'docs');
const require = createRequire(import.meta.url);
const sidebars = require(path.join(ROOT, 'website/sidebars.js'));

const CAT_ICON = { 'Getting started': '🚀', 'Using StreamRecorder': '🎛️', 'Platform guides': '🌐', 'Reference': '📚', 'Development': '🛠️' };
const CALLOUT_LABEL = { note: 'Note', tip: 'Tip', warning: 'Warning', info: 'Info', caution: 'Caution', danger: 'Danger' };

const ICONS = {
  menu: '<svg class="ic" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  searchSmall: '<svg class="ic" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg>',
  moon: '<svg class="ic" viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>',
  sun: '<svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  github: '<svg class="ic" viewBox="0 0 24 24"><path d="M9 19c-4.3 1.4-4.3-2.5-6-3m12 6v-3.9c0-1.1.1-1.5-.5-2.1 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 2.8 5.4 3.1 5.4 3.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 9.5c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2.1V22"/></svg>',
};

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function parseFrontmatter(raw) {
  const m = raw.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
  if (!m) return { meta: {}, body: raw };
  const meta = {};
  for (const line of m[1].split(/\r?\n/)) {
    const mm = line.match(/^(\w+):\s*(.*)$/);
    if (mm) meta[mm[1]] = mm[2].replace(/^['"]|['"]$/g, '').trim();
  }
  return { meta, body: raw.slice(m[0].length) };
}
function slugify(text) {
  return text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}
function decodeEntities(s) {
  return s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&nbsp;/g, ' ');
}
function stripHtml(html) {
  return decodeEntities(html.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
}
function footerHtml(rootPrefix, pagePrefix) {
  const repo = 'https://github.com/StreamRecorderApp/StreamRecorder';
  return `<footer class="site-footer">
  <div class="footer-inner">
    <div class="footer-col">
      <div class="footer-brand"><img src="${rootPrefix}img/icon.png" alt="" width="24" height="24">StreamRecorder</div>
      <p>Open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda. Watches, records and renders to a local library. GPL-3.0, no account, no cloud.</p>
    </div>
    <div class="footer-col">
      <h4>Documentation</h4>
      <a href="${pagePrefix}intro.html">Overview</a>
      <a href="${pagePrefix}install.html">Install</a>
      <a href="${pagePrefix}quickstart.html">Quick start</a>
      <a href="${pagePrefix}recording.html">Recording</a>
      <a href="${pagePrefix}live-viewer.html">Live viewer</a>
      <a href="${pagePrefix}configuration.html">Configuration</a>
    </div>
    <div class="footer-col">
      <h4>Platform guides</h4>
      <a href="${pagePrefix}platforms/chaturbate.html">Chaturbate</a>
      <a href="${pagePrefix}platforms/stripchat.html">Stripchat</a>
      <a href="${pagePrefix}platforms/amateurtv.html">AmateurTV</a>
      <a href="${pagePrefix}platforms/camsoda.html">CamSoda</a>
      <a href="${pagePrefix}server.html">Server / Docker</a>
    </div>
    <div class="footer-col">
      <h4>Project</h4>
      <a href="${rootPrefix}index.html">Home</a>
      <a href="${repo}" target="_blank" rel="noopener">GitHub</a>
      <a href="${repo}/releases" target="_blank" rel="noopener">Releases</a>
      <a href="${repo}/blob/main/CHANGELOG.md" target="_blank" rel="noopener">Changelog</a>
      <a href="${repo}/issues" target="_blank" rel="noopener">Issues</a>
    </div>
  </div>
  <div class="footer-bottom"><span>© ${new Date().getFullYear()} StreamRecorder · GPL-3.0</span><span>Website prototype — built with Docusaurus in production</span></div>
</footer>`;
}

// ---- sidebar & preload metadata ----
const sidebar = sidebars.docs;
const allSlugs = [];
const docMeta = {};
for (const cat of sidebar) {
  for (const item of cat.items) {
    allSlugs.push(item);
    let title = item, desc = '';
    const f = path.join(SRC_DOCS, item + '.md');
    if (fs.existsSync(f)) {
      const fm = parseFrontmatter(fs.readFileSync(f, 'utf8')).meta;
      title = fm.title || item; desc = fm.description || '';
    }
    docMeta[item] = { category: cat.label, categoryCollapsed: !!cat.collapsed, title, desc };
  }
}
const slugSet = new Set(allSlugs);
const LINK_ALIASES = {
  'record-chaturbate': 'platforms/chaturbate', 'record-stripchat': 'platforms/stripchat',
  'record-amateurtv': 'platforms/amateurtv', 'record-camsoda': 'platforms/camsoda',
};
function rewriteHref(href, prefix) {
  if (!href) return href;
  if (href.startsWith('/docs')) {
    let rest = href.slice(5).replace(/^\/+/, '');
    let hash = '';
    const hi = rest.indexOf('#');
    if (hi >= 0) { hash = rest.slice(hi); rest = rest.slice(0, hi); }
    rest = rest.replace(/\/+$/, '');
    if (!rest) rest = 'intro';
    if (!slugSet.has(rest)) rest = LINK_ALIASES[rest] || 'intro';
    return prefix + rest + '.html' + hash;
  }
  if (href.startsWith('/record-live-streams')) return prefix + '../index.html#screens';
  if (href.startsWith('/blog')) return prefix + '../index.html';
  if (href.startsWith('/')) return prefix + '../index.html';
  return href;
}

fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(path.join(__dirname, 'assets/js'), { recursive: true });
const searchIndex = [];

for (const slug of allSlugs) {
  const srcFile = path.join(SRC_DOCS, slug + '.md');
  if (!fs.existsSync(srcFile)) { console.warn('missing doc', srcFile); continue; }
  const raw = fs.readFileSync(srcFile, 'utf8');
  const { meta, body: rawBody } = parseFrontmatter(raw);
  let body = rawBody.replace(/^\s*#\s+.*\r?\n/, '');

  const pagePrefix = slug.includes('/') ? '../' : '';
  const rootPrefix = pagePrefix + '../';

  const callouts = [];
  body = body.replace(/^:::(note|tip|warning|info|caution|danger)(?:\[(.*?)\])?\s*\r?\n([\s\S]*?)^:::\s*$/gm, (m, kind, custom, inner) => {
    const idx = callouts.length;
    callouts.push({ kind, title: custom || CALLOUT_LABEL[kind] || 'Note', html: marked.parse(inner.trim()) });
    return '\n\n@@CALLOUT' + idx + '@@\n\n';
  });

  let html = marked.parse(body, { gfm: true, breaks: false });

  const toc = [];
  const usedIds = new Set();
  html = html.replace(/<h([23])>([\s\S]*?)<\/h\1>/g, (m, lvl, inner) => {
    const text = decodeEntities(inner.replace(/<[^>]+>/g, '')).trim();
    let id = slugify(text) || 'section';
    if (usedIds.has(id)) { let n = 2; while (usedIds.has(id + '-' + n)) n++; id = id + '-' + n; }
    usedIds.add(id);
    toc.push({ level: Number(lvl), text, id });
    return `<h${lvl} id="${id}">${inner}<a class="anchor" href="#${id}" aria-hidden="true" tabindex="-1">#</a></h${lvl}>`;
  });
  html = html.replace(/<table>[\s\S]*?<\/table>/g, (m) => '<div class="table-wrap">' + m + '</div>');
  html = html.replace(/href="([^"]+)"/g, (m, href) => `href="${rewriteHref(href, pagePrefix)}"`);
  html = html.replace(/<a href="https?:\/\/(?!github\.com\/StreamRecorderApp|streamrecorderapp)[^"]*"/g, (m) => m.replace('<a ', '<a target="_blank" rel="noopener" '));
  html = html.replace(/@@CALLOUT(\d+)@@/g, (m, i) => {
    const c = callouts[Number(i)];
    return `<div class="callout ${c.kind}"><div class="callout-title">${c.title}</div>${c.html}</div>`;
  });

  const title = meta.title || slug;
  const desc = meta.description || '';
  const metaInfo = docMeta[slug];
  const idx = allSlugs.indexOf(slug);
  const prev = idx > 0 ? allSlugs[idx - 1] : null;
  const next = idx < allSlugs.length - 1 ? allSlugs[idx + 1] : null;

  searchIndex.push({
    title, url: slug + '.html', category: metaInfo.category,
    headings: toc.map((t) => t.text), text: stripHtml(html).slice(0, 6000),
  });

  const sidebarHtml = sidebar.map((c) => {
    const hasActive = c.items.includes(slug);
    const open = hasActive || !c.collapsed;
    const items = c.items.map((it) => `<li><a href="${pagePrefix}${it}.html" class="${it === slug ? 'active' : ''}"${it === slug ? ' aria-current="page"' : ''}>${escapeHtml(docMeta[it].title)}</a></li>`).join('');
    return `<details${open ? ' open' : ''}><summary>${CAT_ICON[c.label] || ''} ${escapeHtml(c.label)}</summary><ul>${items}</ul></details>`;
  }).join('');

  const tocHtml = toc.map((t) => `<li class="toc-h${t.level}"><a href="#${t.id}">${escapeHtml(t.text)}</a></li>`).join('');
  const prevnext = (prev || next) ? `<nav class="prevnext">
    ${prev ? `<a href="${pagePrefix}${prev}.html" class="prev"><span>← Previous</span>${escapeHtml(docMeta[prev].title)}</a>` : ''}
    ${next ? `<a href="${pagePrefix}${next}.html" class="next"><span>Next →</span>${escapeHtml(docMeta[next].title)}</a>` : ''}
  </nav>` : '';

  const page = `<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escapeHtml(title)} · StreamRecorder Docs</title>
<meta name="description" content="${escapeHtml(desc)}">
<meta name="theme-color" content="#0e1116">
<link rel="icon" href="${rootPrefix}img/icon.png">
<link rel="stylesheet" href="${rootPrefix}assets/css/site.css">
<script>document.documentElement.dataset.theme=localStorage.getItem('sr-theme')||'dark';</script>
</head>
<body data-base="${pagePrefix}">
<a class="skip" href="#main">Skip to content</a>
<header class="nav">
  <div class="nav-inner">
    <a class="brand" href="${rootPrefix}index.html"><img src="${rootPrefix}img/icon.png" alt="" width="26" height="26">StreamRecorder</a>
    <button class="nav-burger" data-nav-toggle type="button" aria-label="Open menu" aria-expanded="false" aria-controls="nav-links">${ICONS.menu}</button>
    <nav class="nav-links" id="nav-links" aria-label="Main">
      <a href="${rootPrefix}index.html">Home</a>
      <a href="${pagePrefix}intro.html" class="${slug === 'intro' ? 'active' : ''}">Overview</a>
      <a href="${pagePrefix}install.html" class="${slug === 'install' ? 'active' : ''}">Install</a>
      <a href="${pagePrefix}quickstart.html" class="${slug === 'quickstart' ? 'active' : ''}">Quick start</a>
      <a href="${pagePrefix}configuration.html" class="${slug === 'configuration' ? 'active' : ''}">Configuration</a>
      <a href="${pagePrefix}troubleshooting.html" class="${slug === 'troubleshooting' ? 'active' : ''}">Troubleshooting</a>
      <a href="https://github.com/StreamRecorderApp/StreamRecorder/releases" target="_blank" rel="noopener">Releases</a>
    </nav>
    <div class="nav-grow"></div>
    <div class="nav-actions">
      <button class="search-btn" data-search-open type="button" title="Search docs (Ctrl K)" aria-haspopup="dialog" aria-label="Search documentation">${ICONS.searchSmall}<span>Search docs</span><kbd>/</kbd></button>
      <button class="icon-btn" data-theme-toggle type="button" title="Switch theme" aria-label="Switch to light theme"><span class="theme-moon">${ICONS.moon}</span><span class="theme-sun">${ICONS.sun}</span></button>
      <a class="icon-btn" href="https://github.com/StreamRecorderApp/StreamRecorder" target="_blank" rel="noopener" title="GitHub" aria-label="StreamRecorder on GitHub">${ICONS.github}</a>
    </div>
  </div>
</header>
<div class="docs-shell">
  <aside class="docs-side" id="docs-side">
    <nav class="side-nav" aria-label="Documentation">${sidebarHtml}</nav>
  </aside>
  <div class="docs-main">
    <div class="docs-crumb"><button class="side-toggle" data-side-toggle type="button" aria-expanded="false" aria-controls="docs-side">☰ Menu</button><a href="${pagePrefix}intro.html">Docs</a> / ${escapeHtml(metaInfo.category)} / ${escapeHtml(title)}</div>
    <article class="prose" id="main">
      <h1 class="doc-title">${escapeHtml(title)}</h1>
      ${desc ? `<p class="doc-desc">${escapeHtml(desc)}</p>` : ''}
      ${slug === 'intro' ? `<figure class="doc-figure"><img src="${rootPrefix}img/shot-command-deck.jpg" width="1600" height="1000" alt="StreamRecorder interface preview — Command Deck concept" fetchpriority="high"><figcaption>Interface preview from the redesign concepts. Screenshots will be updated when the new interface ships.</figcaption></figure>` : ''}
      ${html}
    </article>
    ${prevnext}
    <div class="edit-link">Found an error? <a href="https://github.com/StreamRecorderApp/StreamRecorder/edit/main/website/docs/${slug}.md" target="_blank" rel="noopener">Edit this page on GitHub</a></div>
  </div>
  <aside class="toc" aria-label="On this page">
    <div class="toc-title">On this page</div>
    <ul>${tocHtml}</ul>
  </aside>
</div>
${footerHtml(rootPrefix, pagePrefix)}
<div class="search-overlay" id="search-overlay" role="dialog" aria-modal="true" aria-labelledby="search-title" aria-hidden="true">
  <div class="search-dialog">
    <h2 class="sr-only" id="search-title">Search documentation</h2>
    <div class="search-top">${ICONS.searchSmall}<input type="search" name="q" placeholder="Search the wiki…" aria-label="Search documentation" autocomplete="off" spellcheck="false"><kbd>Esc</kbd></div>
    <div class="search-results"></div>
    <div class="sr-only" id="search-live" aria-live="polite"></div>
    <div class="search-foot"><span><kbd>↑</kbd><kbd>↓</kbd> navigate</span><span><kbd>↵</kbd> open</span><span><kbd>/</kbd> or <kbd>Ctrl K</kbd> search</span></div>
  </div>
</div>
<script src="${rootPrefix}assets/js/search-index.js"></script>
<script src="${rootPrefix}assets/js/site.js"></script>
</body>
</html>
`;
  const outFile = path.join(OUT, slug + '.html');
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, page);
}

fs.writeFileSync(path.join(OUT, 'index.html'), `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=intro.html"><link rel="canonical" href="intro.html"><title>StreamRecorder Docs</title></head><body><a href="intro.html">StreamRecorder Docs</a></body></html>`);
fs.writeFileSync(path.join(__dirname, 'assets/js/search-index.js'), 'window.SR_SEARCH = ' + JSON.stringify(searchIndex) + ';\n');
console.log('Generated', searchIndex.length, 'docs pages');
