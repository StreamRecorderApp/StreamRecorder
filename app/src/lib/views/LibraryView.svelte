<script lang="ts">
  import { onMount } from "svelte";
  import { SvelteSet } from "svelte/reactivity";
  import { app, confirmDialog, openPlayer, openSheet, toast, type PlayItem } from "../store.svelte";
  import { get, post, url } from "../api";
  import Icon from "../Icon.svelte";
  import PlaylistMenu from "../PlaylistMenu.svelte";

  type LibItem = Required<Omit<PlayItem, "live" | "seen">> & { dur_s: number | null; bytes: number; seen?: boolean | null; reasons?: string[] };
  type ContItem = LibItem & { pos: number; left: number };

  // ---------- opciones de orden y filtros
  const sorts = [
    { id: "date_desc", label: "Más recientes" },
    { id: "date_asc", label: "Más antiguos" },
    { id: "dur_desc", label: "Más largos" },
    { id: "dur_asc", label: "Más cortos" },
    { id: "size_desc", label: "Más pesados" },
    { id: "size_asc", label: "Más ligeros" },
    { id: "name", label: "Nombre (A-Z)" },
    { id: "model", label: "Por modelo (A-Z)" },
    { id: "random", label: "Aleatorio" },
  ];
  const seens = [
    { id: "", label: "Vistos y sin ver" },
    { id: "0", label: "Sin ver" },
    { id: "1", label: "Ya vistos" },
  ];
  let seed = $state(String(Math.floor(Math.random() * 1e9)));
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
    fav: saved.fav ?? false,
    seen: saved.seen ?? "",
  });
  app.libraryQuery = null;
  const activeFilters = $derived([f.platform, f.dur, f.size, f.date, f.fav, f.seen].filter(Boolean).length + (f.q.trim() ? 1 : 0));

  // ---------- modo: toda la biblioteca, una lista de reproducción o la revisión de vídeos basura
  let mode = $state<"all" | "list" | "junk">("all");
  type PL = { name: string; count: number };
  let lists = $state<PL[]>([]);
  let listName = $state("");
  let showLists = $state(false);

  async function loadLists() {
    try { lists = (await get<{ lists: PL[] }>("/library/playlists")).lists; } catch { lists = []; }
  }
  async function openList(name: string) {
    mode = "list";
    listName = name;
    showLists = false;
    selected.clear();
    loading = true;
    try {
      const d = await get<{ lists: (PL & { items?: LibItem[] })[] }>(`/library/playlists?name=${encodeURIComponent(name)}`);
      lists = d.lists.map(({ name, count }) => ({ name, count }));
      items = d.lists.find((l) => l.name === name)?.items ?? [];
    } catch { toast("No se pudo cargar la lista.", "warn"); }
    loading = false;
  }
  async function listAction(body: Record<string, unknown>, reload = true) {
    const res = await post("/library/playlist", { name: listName, ...body }).catch(() => ({ ok: false, msg: "No se pudo contactar con el motor." }));
    if (res.msg) toast(res.msg, res.ok ? "ok" : "warn");
    if (res.ok && reload) await openList(listName);
    return res.ok;
  }
  async function moveInList(i: number, delta: number) {
    const [it] = items.splice(i, 1);
    items.splice(Math.max(0, Math.min(items.length, i + delta)), 0, it);
    await listAction({ action: "move", index: i, delta }, false);
  }
  let renaming = $state<string | null>(null);
  async function renameList(e: SubmitEvent) {
    e.preventDefault();
    const n = renaming?.trim();
    renaming = null;
    if (!n || n === listName) return;
    if (await listAction({ action: "rename", new_name: n }, false)) { listName = n; openList(n); }
  }
  async function deleteList() {
    if (!(await confirmDialog(`¿Borrar la lista «${listName}»?`, "Solo se borra la lista; los vídeos no se tocan.", { ok: "Borrar lista", danger: true }))) return;
    if (await listAction({ action: "delete" }, false)) backToAll();
  }
  function backToAll() {
    mode = "all";
    listName = "";
    selected.clear();
    load();
  }

  // ---------- vídeos basura
  let junk = $state<{ running: boolean; done: number; total: number } | null>(null);
  let junkPoll: ReturnType<typeof setInterval> | null = null;
  async function junkFetch(startScan = false) {
    type J = { running: boolean; done: number; total: number; found: LibItem[]; finished_at: number | null };
    const d = startScan ? await post<J>("/library/junk", {}) : await get<J>("/library/junk");
    junk = { running: d.running, done: d.done, total: d.total };
    if (!d.running) {
      if (junkPoll) clearInterval(junkPoll);
      junkPoll = null;
      items = d.found;
      loading = false;
    }
  }
  async function openJunk() {
    mode = "junk";
    showLists = false;
    selected.clear();
    items = [];
    loading = true;
    await junkFetch(true).catch(() => toast("No se pudo empezar la revisión.", "warn"));
    if (junk?.running && !junkPoll) junkPoll = setInterval(() => junkFetch().catch(() => {}), 1000);
  }
  $effect(() => () => { if (junkPoll) clearInterval(junkPoll); });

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
    if (f.fav) p.set("fav", "1");
    if (f.seen) p.set("seen", f.seen);
    if (f.sort === "random") p.set("seed", seed);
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
    if (mode === "list") return openList(listName);
    if (mode === "junk") return junkFetch().catch(() => {});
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
    loadContinue();
  }

  // ---------- seguir viendo: vídeos que dejaste a medias (el reproductor guarda dónde te quedaste)
  let cont = $state<ContItem[]>([]);
  async function loadContinue() {
    const seen: [string, number][] = [];
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) ?? "";
        if (k.startsWith("sr_seen:")) seen.push([k.slice(8), Number(localStorage.getItem(k)) || 0]);
      }
    } catch { return; }
    seen.sort((a, b) => b[1] - a[1]);
    const ps = seen.slice(0, 12).map(([p]) => p);
    if (!ps.length) { cont = []; return; }
    try {
      const qs = ps.map((p) => "p=" + encodeURIComponent(p)).join("&");
      const d = await get<{ items: LibItem[] }>(`/library/items?${qs}`);
      cont = d.items.map((it) => {
        const pos = Number(localStorage.getItem("sr_pos:" + it.p)) || 0;
        const dur = it.dur_s || Number(localStorage.getItem("sr_dur:" + it.p)) || 0;
        return { ...it, pos, left: Math.max(0, dur - pos) };
      }).filter((it) => it.pos > 0);
    } catch { /* sin motor: se deja como estaba */ }
  }
  function forgetCont(it: ContItem) {
    try { for (const k of ["sr_pos:", "sr_dur:", "sr_seen:"]) localStorage.removeItem(k + it.p); } catch {}
    cont = cont.filter((c) => c.p !== it.p);
  }
  const mins = (s: number) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : `${Math.max(1, Math.round(s / 60))} min`);

  // ---------- favoritos
  async function toggleFav(it: LibItem) {
    const on = !it.fav;
    const res = await post<{ ok: boolean; msg?: string }>("/library/favorite", { p: it.p, on }).catch(() => ({ ok: false, msg: "" }));
    if (!res.ok) { toast(res.msg || "No se pudo cambiar el favorito.", "warn"); return; }
    it.fav = on;
    for (const c of cont) if (c.p === it.p) c.fav = on;
    if (f.fav && !on) load();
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
    f.q = ""; f.platform = ""; f.dur = ""; f.size = ""; f.date = ""; f.fav = false; f.seen = "";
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

  onMount(() => { load(); loadLists(); migrateSeen(); });

  // Los vídeos que ya se vieron antes de existir el filtro «Sin ver» se pasan al motor una vez
  function migrateSeen() {
    try {
      if (localStorage.getItem("sr_seen_migrated")) return;
      const ps: string[] = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) ?? "";
        if (k.startsWith("sr_seen:")) ps.push(k.slice(8));
      }
      const done = () => { try { localStorage.setItem("sr_seen_migrated", "1"); } catch {} };
      if (!ps.length) { done(); return; }
      post("/library/watched", { ps, on: true }).then((r) => r.ok && done()).catch(() => {});
    } catch {}
  }

  async function markSeen(on: boolean) {
    const ps = selItems.map((it) => it.p);
    const res = await post("/library/watched", { ps, on }).catch(() => ({ ok: false }));
    if (!res.ok) { toast("No se pudo cambiar.", "warn"); return; }
    for (const it of selItems) it.seen = on;
    toast(on ? `Marcados ${ps.length} como vistos.` : `Marcados ${ps.length} como sin ver.`);
    if (f.seen) load();
  }

  async function removeFromList() {
    const ps = selItems.map((it) => it.p);
    if (await listAction({ action: "remove", ps })) selected.clear();
  }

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
    {#if mode === "all"}
      <div class="search"><Icon name="search" size={16} /><input type="search" placeholder="Buscar modelo…" bind:value={f.q} oninput={onQuery} /></div>
    {/if}
    <div class="lists-wrap">
      <button class:on={mode === "list" || showLists} onclick={() => { showLists = !showLists; if (showLists) loadLists(); }} title="Listas de reproducción"><Icon name="playlist" size={16} />Listas</button>
      {#if showLists}
        <div class="lists-menu card">
          {#each lists as l (l.name)}
            <button class="li" class:cur={mode === "list" && listName === l.name} onclick={() => openList(l.name)}><Icon name="playlist" size={15} /><span class="ellipsis grow">{l.name}</span><span class="faint small">{l.count}</span></button>
          {:else}
            <div class="faint small pad">Aún no hay listas. Selecciona vídeos y usa «Añadir a lista».</div>
          {/each}
        </div>
      {/if}
    </div>
    <button class:on={mode === "junk"} onclick={openJunk} title="Buscar vídeos cortos, sin sonido, negros o dañados (los favoritos no se tocan)"><Icon name="broom" size={16} />Vídeos basura</button>
    <button onclick={load} title="Actualizar"><Icon name="refresh" size={16} /></button>
  </div>
</header>

{#if mode === "list"}
  <div class="modebar card">
    <Icon name="playlist" />
    {#if renaming != null}
      <form class="row grow" onsubmit={renameList}>
        <!-- svelte-ignore a11y_autofocus -->
        <input class="grow" type="text" maxlength="60" bind:value={renaming} autofocus />
        <button class="primary" type="submit">Guardar</button>
        <button class="ghost" type="button" onclick={() => (renaming = null)}>Cancelar</button>
      </form>
    {:else}
      <div class="grow"><b>{listName}</b> <span class="muted small">· {items.length} vídeo{items.length === 1 ? "" : "s"}</span></div>
      <button class="primary" disabled={!items.length} onclick={() => openPlayer(items, 0, load)}><Icon name="play" size={14} />Reproducir la lista</button>
      <button class="ghost" title="Cambiar el nombre" onclick={() => (renaming = listName)}><Icon name="edit" size={16} /></button>
      <button class="ghost danger-hover" title="Borrar la lista (los vídeos no se tocan)" onclick={deleteList}><Icon name="trash" size={16} /></button>
    {/if}
    <button class="ghost" onclick={backToAll}><Icon name="close" size={14} />Volver a la biblioteca</button>
  </div>
{:else if mode === "junk"}
  <div class="modebar card junkbar">
    <Icon name="broom" />
    <div class="grow">
      {#if junk?.running}
        <b>Revisando la biblioteca…</b> <span class="muted small">{junk.done} de {junk.total || "?"} · los vídeos ya revisados van más rápido la próxima vez</span>
        <div class="prog"><span style:width="{junk.total ? (junk.done / junk.total) * 100 : 0}%"></span></div>
      {:else}
        <b>{items.length ? `${items.length} vídeo${items.length === 1 ? "" : "s"} que parecen inservibles` : "No se ha encontrado ningún vídeo basura"}</b>
        <span class="muted small">· menos de 1 minuto, sin sonido, imagen casi negra o dañados. Los favoritos no se revisan.</span>
      {/if}
    </div>
    {#if !junk?.running && items.length}<button onclick={selectAll}>Seleccionar todos</button>{/if}
    <button class="ghost" onclick={backToAll}><Icon name="close" size={14} />Volver a la biblioteca</button>
  </div>
{/if}

{#if selecting}
  <div class="selbar card">
    <Icon name="check" size={16} />
    <b>{selected.size} seleccionado{selected.size === 1 ? "" : "s"}</b>
    <span class="muted">· {fmtBytes(selBytes)}</span>
    <span class="grow"></span>
    {#if selected.size < items.length}<button class="ghost" onclick={selectAll}>Seleccionar los {items.length} visibles</button>{/if}
    <button onclick={() => openPlayer(selItems, 0, load)}><Icon name="play" size={14} />Reproducir</button>
    {#if mode === "list"}
      <button onclick={removeFromList}><Icon name="close" size={14} />Quitar de la lista</button>
    {:else}
      <PlaylistMenu ps={() => selItems.map((it) => it.p)} label="Añadir a lista" onDone={() => { clearSel(); loadLists(); }} />
    {/if}
    <button class="ghost" title="Marcar como vistos" onclick={() => markSeen(true)}><Icon name="eye" size={16} /></button>
    <button class="danger" onclick={deleteSelected}><Icon name="trash" size={14} />Borrar</button>
    <button class="ghost" title="Quitar selección (Esc)" onclick={clearSel}><Icon name="close" size={16} /></button>
  </div>
{/if}

{#if mode === "all"}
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
  <label><span>Visto</span>
    <select bind:value={f.seen} onchange={changed} class:on={f.seen}>{#each seens as o}<option value={o.id}>{o.label}</option>{/each}</select>
  </label>
  <button class="fav-filter" class:on={f.fav} onclick={() => { f.fav = !f.fav; changed(); }} title="Mostrar solo los favoritos">
    <Icon name={f.fav ? "star-fill" : "star"} size={16} />Favoritos
  </button>
  {#if f.sort === "random"}
    <button class="ghost" onclick={() => { seed = String(Math.floor(Math.random() * 1e9)); changed(); }} title="Otro orden aleatorio"><Icon name="refresh" size={14} />Barajar</button>
  {/if}
  {#if activeFilters}
    <button class="ghost clear" onclick={clearFilters}><Icon name="close" size={14} />Quitar filtros ({activeFilters})</button>
  {/if}
</div>
{/if}

{#if cont.length && !activeFilters && mode === "all"}
  <section class="cont">
    <h2 class="cont-title">Seguir viendo</h2>
    <div class="cont-row">
      {#each cont as c, i (c.p)}
        <article class="citem card">
          <button class="cthumb" onclick={() => openPlayer(cont, i, load)} title="Seguir desde donde lo dejaste">
            <img loading="lazy" src={url(`/library/thumb?p=${encodeURIComponent(c.p)}`)} alt="" />
            <span class="play"><Icon name="play" size={24} /></span>
            <span class="cbar"><span style:width="{c.dur_s ? Math.min(100, (c.pos / c.dur_s) * 100) : 0}%"></span></span>
          </button>
          <button class="cforget ghost" title="Quitar de «Seguir viendo»" onclick={() => forgetCont(c)}><Icon name="close" size={14} /></button>
          <div class="cinfo">
            <div class="row"><span class="ellipsis name">{c.user}</span>{#if c.fav}<span class="cfav"><Icon name="star-fill" size={12} /></span>{/if}</div>
            <div class="muted small">quedan {mins(c.left)}</div>
          </div>
        </article>
      {/each}
    </div>
  </section>
{/if}

{#if loading && !items.length}
  <div class="empty">Cargando…</div>
{:else if !items.length}
  {#if mode === "list"}
    <div class="empty card">Esta lista está vacía. Selecciona vídeos en la biblioteca y usa «Añadir a lista».</div>
  {:else if mode === "junk"}
    {#if !junk?.running}<div class="empty card">Todo en orden: no hay vídeos cortos, sin sonido, negros ni dañados.</div>{/if}
  {:else}
  <div class="empty card">
    No hay vídeos{activeFilters ? " con estos filtros" : ""}.
    {#if activeFilters}<button class="ghost" onclick={clearFilters}>Quitar filtros</button>{/if}
  </div>
  {/if}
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
          <div class="muted small ellipsis">{it.date} · {it.size}{#if it.seen} · <span class="seen" title="Ya lo has visto">visto</span>{/if}</div>
          {#if mode === "junk" && it.reasons?.length}
            <div class="reasons">{#each it.reasons as r}<span>{r}</span>{/each}</div>
          {/if}
        </div>
        <div class="acts">
          <button class="ghost" class:fav-on={it.fav} title={it.fav ? "Quitar de favoritos" : "Añadir a favoritos (no se borra en la limpieza automática)"} onclick={() => toggleFav(it)}><Icon name={it.fav ? "star-fill" : "star"} size={16} /></button>
          {#if mode === "list"}
            <button class="ghost" title="Subir" disabled={i === 0} onclick={() => moveInList(i, -1)}><Icon name="up" size={16} /></button>
            <button class="ghost" title="Bajar" disabled={i === items.length - 1} onclick={() => moveInList(i, 1)}><Icon name="down" size={16} /></button>
          {/if}
          <span class="grow"></span>
          <button class="ghost" title="Mostrar en la carpeta" onclick={() => action(it, "folder")}><Icon name="folder" size={16} /></button>
          <button class="ghost" title="Abrir en el reproductor de Windows" onclick={() => action(it, "play")}><Icon name="external" size={16} /></button>
          <button class="ghost danger-hover" title="Borrar" onclick={() => action(it, "delete")}><Icon name="trash" size={16} /></button>
        </div>
      </article>
    {/each}
  </div>
  {#if mode === "all" && items.length < matched}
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
  .fav-on { color: #fbbf24 !important; }
  .fav-filter { align-self: flex-end; color: var(--muted); }
  .fav-filter.on { color: #fbbf24; border-color: rgba(251, 191, 36, .55); background: rgba(251, 191, 36, .08); }
  .cont { margin-bottom: 18px; }
  .cont-title { font-size: .95rem; margin: 0 0 10px; }
  .cont-row { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(200px, 230px); gap: 12px; overflow-x: auto; padding-bottom: 6px; }
  .citem { padding: 0; overflow: hidden; position: relative; }
  .cthumb { all: unset; cursor: pointer; display: block; position: relative; aspect-ratio: 16/9; width: 100%; background: #07090d; }
  .cthumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .cthumb:hover .play { opacity: 1; }
  .cbar { position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: rgba(255,255,255,.18); }
  .cbar span { display: block; height: 100%; background: var(--red); }
  .cforget { position: absolute; top: 6px; right: 6px; padding: 3px; background: rgba(0,0,0,.6); opacity: 0; }
  .citem:hover .cforget { opacity: 1; }
  .cinfo { padding: 7px 10px 9px; }
  .cinfo .name { font-weight: 650; min-width: 0; }
  .cfav { color: #fbbf24; display: inline-flex; margin-left: 6px; }
  .more { display: flex; justify-content: center; margin-top: 16px; }
  .on { color: #93c5fd; border-color: var(--accent); }
  .lists-wrap { position: relative; }
  .lists-menu { position: absolute; right: 0; top: calc(100% + 6px); z-index: 40; width: 270px; max-height: 360px; overflow: auto; padding: 6px; display: flex; flex-direction: column; gap: 2px; box-shadow: 0 10px 30px rgba(0,0,0,.5); }
  .li { display: flex; align-items: center; gap: 8px; background: transparent; border: 0; text-align: left; padding: 7px 8px; border-radius: 7px; min-width: 0; }
  .li:hover, .li.cur { background: rgba(255,255,255,.06); }
  .pad { padding: 8px; }
  .modebar { display: flex; align-items: center; gap: 10px; padding: 10px 14px; margin-bottom: 14px; border-color: rgba(59,130,246,.45); background: #111c30; }
  .junkbar { border-color: rgba(251,191,36,.4); background: #221b0c; }
  .prog { height: 4px; background: rgba(255,255,255,.1); border-radius: 3px; margin-top: 6px; overflow: hidden; }
  .prog span { display: block; height: 100%; background: #fbbf24; transition: width .3s; }
  .reasons { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
  .reasons span { font-size: .7rem; padding: 1px 6px; border-radius: 5px; background: rgba(251,191,36,.12); color: #fcd34d; border: 1px solid rgba(251,191,36,.35); }
  .seen { color: #86efac; }
</style>
