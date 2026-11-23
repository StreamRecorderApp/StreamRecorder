<script lang="ts">
  import { onMount } from "svelte";
  import { SvelteSet } from "svelte/reactivity";
  import { app, confirmDialog, openPlayer, openSheet, toast, type PlayItem } from "../store.svelte";
  import { get, post, url } from "../api";
  import Icon from "../Icon.svelte";

  type LibItem = Required<PlayItem> & { dur_s: number | null; bytes: number };

  // ---------- opciones de orden y filtros
  const sorts = [
    { id: "date_desc", label: "Más recientes" },
    { id: "date_asc", label: "Más antiguos" },
    { id: "dur_desc", label: "Más largos" },
    { id: "dur_asc", label: "Más cortos" },
    { id: "size_desc", label: "Más pesados" },
    { id: "size_asc", label: "Más ligeros" },
    { id: "name", label: "Nombre (A-Z)" },
  ];
  const platforms = [
    { id: "", label: "Todas las plataformas" },
    { id: "chaturbate", label: "Chaturbate" },
    { id: "stripchat", label: "Stripchat" },
    { id: "amateurtv", label: "AmateurTV" },
    { id: "camsoda", label: "CamSoda" },
  ];
  // [mín, máx) en segundos
  const durations: { id: string; label: string; range: [number | null, number | null] }[] = [
    { id: "", label: "Cualquier duración", range: [null, null] },
    { id: "lt5", label: "Menos de 5 min", range: [null, 300] },
    { id: "5to30", label: "5 – 30 min", range: [300, 1800] },
    { id: "30to60", label: "30 – 60 min", range: [1800, 3600] },
    { id: "gt60", label: "Más de 1 hora", range: [3600, null] },
  ];
  const MB = 1024 * 1024;
  const sizes: { id: string; label: string; range: [number | null, number | null] }[] = [
    { id: "", label: "Cualquier tamaño", range: [null, null] },
    { id: "lt100", label: "Menos de 100 MB", range: [null, 100 * MB] },
    { id: "100to1g", label: "100 MB – 1 GB", range: [100 * MB, 1024 * MB] },
    { id: "1to5g", label: "1 – 5 GB", range: [1024 * MB, 5 * 1024 * MB] },
    { id: "gt5g", label: "Más de 5 GB", range: [5 * 1024 * MB, null] },
  ];
  const dates: { id: string; label: string; days: number | null }[] = [
    { id: "", label: "Cualquier fecha", days: null },
    { id: "1", label: "Últimas 24 h", days: 1 },
    { id: "7", label: "Últimos 7 días", days: 7 },
    { id: "30", label: "Últimos 30 días", days: 30 },
  ];

  const saved = (() => {
    try { return JSON.parse(localStorage.getItem("sr_lib_filters") ?? "{}"); } catch { return {}; }
  })();
  let f = $state({
    q: app.libraryQuery ?? "",
    sort: saved.sort ?? "date_desc",
    platform: saved.platform ?? "",
    dur: saved.dur ?? "",
    size: saved.size ?? "",
    date: saved.date ?? "",
  });
  app.libraryQuery = null;
  const activeFilters = $derived([f.platform, f.dur, f.size, f.date].filter(Boolean).length + (f.q.trim() ? 1 : 0));

  let items = $state<LibItem[]>([]);
  let total = $state(0);
  let totalSize = $state("");
  let matched = $state(0);
  let matchedSize = $state("");
  let limit = $state(60);
  let loading = $state(true);
  let timer: ReturnType<typeof setTimeout> | null = null;

  function query(): string {
    const p = new URLSearchParams({ limit: String(limit), sort: f.sort });
    if (f.q.trim()) p.set("q", f.q.trim());
    if (f.platform) p.set("platform", f.platform);
    const d = durations.find((x) => x.id === f.dur)?.range ?? [null, null];
    if (d[0] != null) p.set("dur_min", String(d[0]));
    if (d[1] != null) p.set("dur_max", String(d[1]));
    const s = sizes.find((x) => x.id === f.size)?.range ?? [null, null];
    if (s[0] != null) p.set("size_min", String(s[0]));
    if (s[1] != null) p.set("size_max", String(s[1]));
    const days = dates.find((x) => x.id === f.date)?.days;
    if (days) p.set("since", String(Math.floor(Date.now() / 1000 - days * 86400)));
    return p.toString();
  }

  async function load() {
    loading = true;
    try {
      const d = await get<{ items: LibItem[]; total: number; total_size: string; matched: number; matched_size: string }>(
        `/library/list?${query()}`,
      );
      items = d.items;
      for (const p of [...selected]) if (!d.items.some((it) => it.p === p)) selected.delete(p);
      total = d.total;
      totalSize = d.total_size;
      matched = d.matched;
      matchedSize = d.matched_size;
    } catch {
      toast("No se pudo cargar la biblioteca.", "warn");
    }
    loading = false;
  }

  function changed() {
    const { q, ...keep } = f;
    try { localStorage.setItem("sr_lib_filters", JSON.stringify(keep)); } catch {}
    limit = 60;
    load();
  }

  function onQuery() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(changed, 300);
  }

  function clearFilters() {
    f.q = ""; f.platform = ""; f.dur = ""; f.size = ""; f.date = "";
    changed();
  }

  // ---------- selección múltiple
  const selected = new SvelteSet<string>();
  let lastClicked = -1;
  const selecting = $derived(selected.size > 0);
  const selItems = $derived(items.filter((it) => selected.has(it.p)));
  const selBytes = $derived(selItems.reduce((a, it) => a + it.bytes, 0));
  const fmtBytes = (n: number) => (n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GB` : `${Math.round(n / 1024 ** 2)} MB`);

  function toggleSel(i: number, shift = false) {
    const it = items[i];
    if (shift && lastClicked >= 0) {
      const [a, b] = [Math.min(lastClicked, i), Math.max(lastClicked, i)];
      const on = !selected.has(it.p);
      for (let k = a; k <= b; k++) {
        if (on) selected.add(items[k].p);
        else selected.delete(items[k].p);
      }
    } else if (selected.has(it.p)) selected.delete(it.p);
    else selected.add(it.p);
    lastClicked = i;
  }
  function selectAll() { items.forEach((it) => selected.add(it.p)); }
  function clearSel() { selected.clear(); lastClicked = -1; }

  async function deleteSelected() {
    const list = selItems;
    if (!list.length) return;
    const ok = await confirmDialog(
      `¿Borrar ${list.length} vídeo${list.length === 1 ? "" : "s"}?`,
      `Se liberarán ${fmtBytes(selBytes)}. No se puede deshacer.`,
      { ok: "Borrar", danger: true },
    );
    if (!ok) return;
    let done = 0;
    let failed = 0;
    for (const it of list) {
      const res = await post("/library/action", { p: it.p, action: "delete" }).catch(() => ({ ok: false, msg: "" }));
      if (res.ok) { done++; selected.delete(it.p); } else failed++;
    }
    toast(
      failed ? `Borrados ${done}; ${failed} no se pudieron (pendientes de unir o en uso).` : `Borrados ${done} vídeos.`,
      failed ? "warn" : "ok",
    );
    load();
  }

  function onThumb(e: MouseEvent, i: number) {
    if (selecting || e.ctrlKey || e.shiftKey) toggleSel(i, e.shiftKey);
    else openPlayer(items, i, load);
  }

  // ---------- vista previa al pasar el ratón (tira de 10 fotogramas)
  const FRAMES = 10;
  let pv = $state<{ p: string; idx: number; ready: boolean } | null>(null);
  const pvLoaded = new Set<string>();
  const pvFailed = new Set<string>();
  let pvTimer: ReturnType<typeof setTimeout> | null = null;
  const pvUrl = (p: string) => url(`/library/preview?p=${encodeURIComponent(p)}`);

  function pvEnter(it: LibItem) {
    if (pvTimer) clearTimeout(pvTimer);
    if (pvFailed.has(it.p)) { pv = null; return; }
    pv = { p: it.p, idx: -1, ready: pvLoaded.has(it.p) };
    if (pv.ready) return;
    pvTimer = setTimeout(() => {
      const img = new Image();
      img.onload = () => { pvLoaded.add(it.p); if (pv?.p === it.p) pv.ready = true; };
      img.onerror = () => pvFailed.add(it.p);
      img.src = pvUrl(it.p);
    }, 350);
  }
  function pvMove(e: MouseEvent, it: LibItem) {
    if (pv?.p !== it.p) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    pv.idx = Math.min(FRAMES - 1, Math.max(0, Math.floor(((e.clientX - r.left) / r.width) * FRAMES)));
  }
  function pvLeave() {
    if (pvTimer) clearTimeout(pvTimer);
    pv = null;
  }

  async function action(it: LibItem, a: "play" | "folder" | "delete") {
    if (a === "delete" && !(await confirmDialog("¿Borrar este vídeo?", it.name, { ok: "Borrar", danger: true }))) return;
    const res = await post("/library/action", { p: it.p, action: a });
    if (!res.ok) toast(res.msg || "No se pudo.", "warn");
    else if (a === "delete") { toast("Vídeo borrado."); load(); }
  }

  onMount(load);

  function onKey(e: KeyboardEvent) {
    if (e.key === "Escape" && selecting && !app.player && !app.confirm && !app.sheet) clearSel();
  }
</script>

<svelte:window onkeydown={onKey} />

<header class="head">
  <div>
    <h1>Biblioteca</h1>
    <div class="muted small">
      {#if activeFilters}{matched} de {total} vídeos · {matchedSize}{:else}{total} vídeos · {totalSize}{/if}
    </div>
  </div>
  <div class="row">
    <div class="search"><Icon name="search" size={16} /><input type="search" placeholder="Buscar modelo…" bind:value={f.q} oninput={onQuery} /></div>
    <button onclick={load} title="Actualizar"><Icon name="refresh" size={16} /></button>
  </div>
</header>

{#if selecting}
  <div class="selbar card">
    <Icon name="check" size={16} />
    <b>{selected.size} seleccionado{selected.size === 1 ? "" : "s"}</b>
    <span class="muted">· {fmtBytes(selBytes)}</span>
    <span class="grow"></span>
    {#if selected.size < items.length}<button class="ghost" onclick={selectAll}>Seleccionar los {items.length} visibles</button>{/if}
    <button onclick={() => openPlayer(selItems, 0, load)}><Icon name="play" size={14} />Reproducir</button>
    <button class="danger" onclick={deleteSelected}><Icon name="trash" size={14} />Borrar</button>
    <button class="ghost" title="Quitar selección (Esc)" onclick={clearSel}><Icon name="close" size={16} /></button>
  </div>
{/if}

<div class="toolbar card">
  <label><span>Ordenar</span>
    <select bind:value={f.sort} onchange={changed}>{#each sorts as o}<option value={o.id}>{o.label}</option>{/each}</select>
  </label>
  <label><span>Plataforma</span>
    <select bind:value={f.platform} onchange={changed} class:on={f.platform}>{#each platforms as o}<option value={o.id}>{o.label}</option>{/each}</select>
  </label>
  <label><span>Duración</span>
    <select bind:value={f.dur} onchange={changed} class:on={f.dur}>{#each durations as o}<option value={o.id}>{o.label}</option>{/each}</select>
  </label>
  <label><span>Tamaño</span>
    <select bind:value={f.size} onchange={changed} class:on={f.size}>{#each sizes as o}<option value={o.id}>{o.label}</option>{/each}</select>
  </label>
  <label><span>Fecha</span>
    <select bind:value={f.date} onchange={changed} class:on={f.date}>{#each dates as o}<option value={o.id}>{o.label}</option>{/each}</select>
  </label>
  {#if activeFilters}
    <button class="ghost clear" onclick={clearFilters}><Icon name="close" size={14} />Quitar filtros ({activeFilters})</button>
  {/if}
</div>

{#if loading && !items.length}
  <div class="empty">Cargando…</div>
{:else if !items.length}
  <div class="empty card">
    No hay vídeos{activeFilters ? " con estos filtros" : ""}.
    {#if activeFilters}<button class="ghost" onclick={clearFilters}>Quitar filtros</button>{/if}
  </div>
{:else}
  <div class="grid" class:dim={loading}>
    {#each items as it, i (it.p)}
      {@const sel = selected.has(it.p)}
      <article class="item card" class:sel class:selecting>
        <div class="thumb-wrap">
          <button class="thumb" onclick={(e) => onThumb(e, i)} title={selecting ? "Seleccionar" : "Reproducir (Ctrl+clic: seleccionar)"}
            onmouseenter={() => pvEnter(it)} onmousemove={(e) => pvMove(e, it)} onmouseleave={pvLeave}>
            <img loading="lazy" src={url(`/library/thumb?p=${encodeURIComponent(it.p)}`)} alt="" />
            {#if pv?.p === it.p && pv.ready && pv.idx >= 0}
              <span class="strip" style:background-image="url('{pvUrl(it.p)}')" style:background-position="{(pv.idx * 100) / (FRAMES - 1)}% 0"></span>
              <span class="scrub"><span style:width="{((pv.idx + 1) / FRAMES) * 100}%"></span></span>
            {:else if !selecting}
              <span class="play"><Icon name="play" size={30} /></span>
            {/if}
            <span class="dur">{it.duration}</span>
          </button>
          <button class="check" class:on={sel} title={sel ? "Quitar de la selección" : "Seleccionar (Mayús: rango)"} onclick={(e) => toggleSel(i, e.shiftKey)}>
            {#if sel}<Icon name="check" size={14} />{/if}
          </button>
        </div>
        <div class="info">
          <div class="row name-row">
            <button class="link ellipsis name" title="Ver la ficha de {it.user}" onclick={() => openSheet(`${it.platform.toLowerCase()}::${it.user.toLowerCase()}`)}>{it.user}</button>
            <span class="plat-tag {it.platform.toLowerCase()}">{it.platform}</span>
          </div>
          <div class="muted small ellipsis">{it.date} · {it.size}</div>
        </div>
        <div class="acts">
          <button class="ghost" title="Mostrar en la carpeta" onclick={() => action(it, "folder")}><Icon name="folder" size={16} /></button>
          <button class="ghost" title="Abrir en el reproductor de Windows" onclick={() => action(it, "play")}><Icon name="external" size={16} /></button>
          <button class="ghost danger-hover" title="Borrar" onclick={() => action(it, "delete")}><Icon name="trash" size={16} /></button>
        </div>
      </article>
    {/each}
  </div>
  {#if items.length < matched}
    <div class="more"><button onclick={() => { limit += 60; load(); }}>Mostrar más ({matched - items.length} restantes)</button></div>
  {/if}
{/if}

<style>
  .head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
  .small { font-size: .8rem; }
  .search { display: flex; align-items: center; gap: 6px; color: var(--muted); }
  .search input { width: 230px; }
  .toolbar { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px 14px; padding: 10px 14px; margin-bottom: 16px; }
  .toolbar label { display: flex; flex-direction: column; gap: 4px; font-size: .75rem; color: var(--muted); }
  .toolbar select { min-width: 170px; }
  .toolbar select.on { border-color: var(--accent); color: #bfdbfe; }
  .clear { margin-left: auto; color: #93c5fd; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 14px; transition: opacity .15s; }
  .grid.dim { opacity: .55; }
  .item { padding: 0; overflow: hidden; display: flex; flex-direction: column; }
  .thumb-wrap { position: relative; }
  .thumb { all: unset; cursor: pointer; aspect-ratio: 16/9; background: #07090d; position: relative; display: block; width: 100%; }
  .strip { position: absolute; inset: 0; background-size: 1000% 100%; background-repeat: no-repeat; background-color: #07090d; }
  .scrub { position: absolute; left: 0; right: 0; bottom: 0; height: 3px; background: rgba(255,255,255,.15); }
  .scrub span { display: block; height: 100%; background: var(--red); }
  .check { position: absolute; top: 8px; left: 8px; width: 24px; height: 24px; padding: 0; border-radius: 6px; background: rgba(0,0,0,.55); border: 2px solid rgba(255,255,255,.75); color: #fff; opacity: 0; transition: opacity .12s; }
  .item:hover .check, .item.selecting .check { opacity: 1; }
  .check.on { background: var(--accent); border-color: var(--accent); opacity: 1; }
  .check:hover { background: rgba(0,0,0,.75); }
  .check.on:hover { background: var(--accent-2); }
  .item.sel { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .selbar { position: sticky; top: -22px; z-index: 20; display: flex; align-items: center; gap: 10px; padding: 9px 12px; margin-bottom: 12px; border-color: var(--accent); background: #13223b; }
  .thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .play { position: absolute; inset: 0; display: grid; place-items: center; color: #fff; opacity: 0; transition: opacity .15s; background: rgba(0,0,0,.25); }
  .thumb:hover .play { opacity: 1; }
  .dur { z-index: 1; position: absolute; right: 6px; bottom: 6px; font-size: .72rem; font-weight: 700; background: rgba(0,0,0,.75); padding: 2px 6px; border-radius: 5px; }
  .info { padding: 9px 12px 2px; min-width: 0; }
  .name-row { gap: 8px; margin-bottom: 2px; }
  .name { font-weight: 650; min-width: 0; }
  .acts { display: flex; justify-content: flex-end; padding: 2px 6px 6px; }
  .more { display: flex; justify-content: center; margin-top: 16px; }
</style>
