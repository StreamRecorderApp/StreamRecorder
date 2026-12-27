/* StreamRecorder website prototype — interactions (second pass) */
(function () {
  const root = document.documentElement;
  const store = {
    get() { try { return localStorage.getItem('sr-theme'); } catch (e) { return null; } },
    set(v) { try { localStorage.setItem('sr-theme', v); } catch (e) {} },
  };
  const THEME_COLOR = { dark: '#0e1116', light: '#f7f6f3' };

  function applyTheme(theme) {
    root.dataset.theme = theme;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', THEME_COLOR[theme] || THEME_COLOR.dark);
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      const next = theme === 'dark' ? 'light' : 'dark';
      btn.setAttribute('aria-label', 'Switch to ' + next + ' theme');
      btn.setAttribute('title', 'Switch to ' + next + ' theme');
    });
  }

  const qp = (() => { try { return new URLSearchParams(location.search).get('theme'); } catch (e) { return null; } })();
  applyTheme(qp === 'light' || qp === 'dark' ? qp : (store.get() || 'dark'));

  function initTheme() {
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
        applyTheme(next);
        store.set(next);
      });
    });
  }

  function initNav() {
    const burger = document.querySelector('[data-nav-toggle]');
    const nav = document.querySelector('.nav');
    if (!burger || !nav) return;
    function setOpen(open) {
      nav.classList.toggle('menu-open', open);
      burger.setAttribute('aria-expanded', String(open));
      burger.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    }
    burger.addEventListener('click', () => setOpen(!nav.classList.contains('menu-open')));
    nav.querySelectorAll('.nav-links a').forEach((a) => a.addEventListener('click', () => setOpen(false)));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && nav.classList.contains('menu-open')) setOpen(false); });
    document.addEventListener('click', (e) => { if (nav.classList.contains('menu-open') && !nav.contains(e.target)) setOpen(false); });
  }

  function initSidebar() {
    const toggle = document.querySelector('[data-side-toggle]');
    const side = document.getElementById('docs-side');
    if (!toggle || !side) return;
    function setOpen(open) {
      side.classList.toggle('open', open);
      toggle.setAttribute('aria-expanded', String(open));
    }
    toggle.addEventListener('click', (e) => { e.preventDefault(); setOpen(!side.classList.contains('open')); });
    side.querySelectorAll('a').forEach((a) => a.addEventListener('click', () => setOpen(false)));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setOpen(false); });
  }

  function initCopy() {
    document.querySelectorAll('.prose pre').forEach((pre) => {
      const btn = document.createElement('button');
      btn.className = 'copy-btn';
      btn.type = 'button';
      btn.textContent = 'Copy';
      btn.setAttribute('aria-label', 'Copy code');
      btn.addEventListener('click', async () => {
        const code = pre.querySelector('code');
        try {
          await navigator.clipboard.writeText(code ? code.innerText : pre.innerText);
          btn.textContent = 'Copied';
          setTimeout(() => (btn.textContent = 'Copy'), 1400);
        } catch (e) {
          btn.textContent = 'Failed';
          setTimeout(() => (btn.textContent = 'Copy'), 1400);
        }
      });
      pre.appendChild(btn);
    });
  }

  function initToc() {
    const links = Array.from(document.querySelectorAll('.toc a[href^="#"]'));
    if (!links.length) return;
    const heads = links.map((a) => ({ a, el: document.getElementById(a.getAttribute('href').slice(1)) })).filter((x) => x.el);
    function update() {
      let current = null;
      for (const h of heads) {
        if (h.el.getBoundingClientRect().top <= 120) current = h; else break;
      }
      links.forEach((a) => { a.classList.remove('active'); a.removeAttribute('aria-current'); });
      const sel = current || heads[0];
      if (sel) { sel.a.classList.add('active'); sel.a.setAttribute('aria-current', 'location'); }
    }
    window.addEventListener('scroll', update, { passive: true });
    update();
  }

  /* ---------------- docs search ---------------- */
  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function highlight(text, q) {
    const esc = escapeHtml(text);
    if (!q) return esc;
    const safe = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return esc.replace(new RegExp('(' + safe + ')', 'gi'), '<mark>$1</mark>');
  }

  function initSearch() {
    const overlay = document.getElementById('search-overlay');
    if (!overlay) return;
    const input = overlay.querySelector('input');
    const list = overlay.querySelector('.search-results');
    const live = document.getElementById('search-live');
    const data = window.SR_SEARCH || [];
    const base = document.body.dataset.base || '';
    let items = [];
    let active = 0;
    let previousFocus = null;

    function setOpen(open) {
      overlay.classList.toggle('open', open);
      overlay.setAttribute('aria-hidden', String(!open));
      if (open) {
        previousFocus = document.activeElement;
        input.value = '';
        render('');
        setTimeout(() => input.focus(), 20);
      } else if (previousFocus && typeof previousFocus.focus === 'function') {
        previousFocus.focus();
      }
    }

    function score(entry, tokens) {
      let s = 0;
      const title = entry.title.toLowerCase();
      const heads = (entry.headings || []).join(' ').toLowerCase();
      const text = (entry.text || '').toLowerCase();
      for (const t of tokens) {
        let hit = 0;
        if (title.includes(t)) hit += 12;
        if (heads.includes(t)) hit += 5;
        if (text.includes(t)) hit += 1;
        if (!hit) return 0;
        s += hit;
      }
      return s;
    }

    function render(q) {
      const query = q.trim().toLowerCase();
      if (!query) {
        items = data.slice(0, 8).map((e) => ({ e, snip: (e.text || '').slice(0, 120) }));
      } else {
        const tokens = query.split(/\s+/).filter(Boolean);
        const res = data.map((e) => ({ e, s: score(e, tokens) })).filter((x) => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 12);
        items = res.map(({ e }) => {
          const text = e.text || '';
          const idx = text.toLowerCase().indexOf(tokens[0]);
          const snip = idx >= 0 ? text.slice(Math.max(0, idx - 40), idx + 100) : text.slice(0, 120);
          return { e, snip };
        });
      }
      active = 0;
      if (live) live.textContent = items.length ? items.length + ' result' + (items.length === 1 ? '' : 's') : 'No results';
      if (!items.length) {
        list.innerHTML = '<div class="search-empty">No results for “' + escapeHtml(q) + '”.</div>';
        return;
      }
      list.innerHTML = items.map(({ e, snip }, i) => {
        const title = highlight(e.title, q.trim());
        const crumb = escapeHtml((e.category ? e.category + ' / ' : '') + (e.headings && e.headings[0] ? e.headings[0] : ''));
        const snippet = highlight(snip, q.trim());
        return '<a class="search-result' + (i === active ? ' active' : '') + '" href="' + base + e.url + '"><b>' + title + '</b><span>' + crumb + '</span><small>' + snippet + '</small></a>';
      }).join('');
    }

    function move(delta) {
      if (!items.length) return;
      active = (active + delta + items.length) % items.length;
      list.querySelectorAll('.search-result').forEach((el, i) => el.classList.toggle('active', i === active));
      const el = list.querySelectorAll('.search-result')[active];
      if (el) el.scrollIntoView({ block: 'nearest' });
    }

    document.querySelectorAll('[data-search-open]').forEach((b) => b.addEventListener('click', (e) => { e.preventDefault(); setOpen(true); }));
    input.addEventListener('input', () => render(input.value));
    overlay.addEventListener('click', (e) => { if (e.target === overlay) setOpen(false); });
    document.addEventListener('keydown', (e) => {
      const isOpen = overlay.classList.contains('open');
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
      if ((e.key === '/' && !typing) || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k')) {
        e.preventDefault(); setOpen(true);
      } else if (e.key === 'Escape' && isOpen) {
        e.preventDefault(); setOpen(false);
      } else if (isOpen) {
        if (e.key === 'ArrowDown') { e.preventDefault(); move(1); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
        else if (e.key === 'Enter' && items[active]) { e.preventDefault(); window.location.href = base + items[active].e.url; }
        else if (e.key === 'Tab') {
          // keep focus inside the dialog
          const focusable = overlay.querySelectorAll('input, a[href], button');
          if (focusable.length) {
            const first = focusable[0];
            const last = focusable[focusable.length - 1];
            if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
            else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
          }
        }
      }
    });
    render('');
  }

  /* ---------------- landing gallery ---------------- */
  function initGallery() {
    const tabs = Array.from(document.querySelectorAll('.shot-tab'));
    if (!tabs.length) return;
    const img = document.getElementById('shot-img');
    const title = document.getElementById('shot-title');
    const desc = document.getElementById('shot-desc');
    const num = document.getElementById('shot-num');
    function select(tab) {
      tabs.forEach((t) => { const on = t === tab; t.classList.toggle('on', on); t.setAttribute('aria-pressed', String(on)); });
      img.src = tab.dataset.img;
      img.alt = tab.dataset.title + ' — StreamRecorder interface preview';
      title.textContent = tab.dataset.title;
      desc.textContent = tab.dataset.desc;
      if (num) num.textContent = tab.dataset.num;
    }
    tabs.forEach((tab, i) => {
      tab.setAttribute('aria-pressed', tab.classList.contains('on') ? 'true' : 'false');
      tab.addEventListener('click', () => select(tab));
      tab.addEventListener('keydown', (e) => {
        let next = null;
        if (e.key === 'ArrowRight') next = tabs[(i + 1) % tabs.length];
        else if (e.key === 'ArrowLeft') next = tabs[(i - 1 + tabs.length) % tabs.length];
        else if (e.key === 'Home') next = tabs[0];
        else if (e.key === 'End') next = tabs[tabs.length - 1];
        if (next) { e.preventDefault(); next.focus(); select(next); }
      });
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    initTheme(); initNav(); initSidebar(); initCopy(); initToc(); initSearch(); initGallery();
  });
})();
