<script lang="ts">
  import { onMount } from "svelte";
  import { confirmDialog, openPlayer, toast, type PlayItem } from "../store.svelte";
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
    q: "",
    sort: saved.sort ?? "date_desc",
    platform: saved.platform ?? "",
    dur: saved.dur ?? "",
    size: saved.size ?? "",
    date: saved.date ?? "",
  });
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

  async function action(it: LibItem, a: "play" | "folder" | "delete") {
    if (a === "delete" && !(await confirmDialog("¿Borrar este vídeo?", it.name, { ok: "Borrar", danger: true }))) return;
    const res = await post("/library/action", { p: it.p, action: a });
    if (!res.ok) toast(res.msg || "No se pudo.", "warn");
    else if (a === "delete") { toast("Vídeo borrado."); load(); }
  }

  onMount(load);
</script>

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
      <article class="item card">
        <button class="thumb" onclick={() => openPlayer(items, i, load)} title="Reproducir">
          <img loading="lazy" src={url(`/library/thumb?p=${encodeURIComponent(it.p)}`)} alt="" />
          <span class="play"><Icon name="play" size={30} /></span>
          <span class="dur">{it.duration}</span>
        </button>
        <div class="info">
          <div class="row name-row">
            <span class="ellipsis name" title={it.name}>{it.user}</span>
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
  .thumb { all: unset; cursor: pointer; aspect-ratio: 16/9; background: #07090d; position: relative; display: block; }
  .thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .play { position: absolute; inset: 0; display: grid; place-items: center; color: #fff; opacity: 0; transition: opacity .15s; background: rgba(0,0,0,.25); }
  .thumb:hover .play { opacity: 1; }
  .dur { position: absolute; right: 6px; bottom: 6px; font-size: .72rem; font-weight: 700; background: rgba(0,0,0,.75); padding: 2px 6px; border-radius: 5px; }
  .info { padding: 9px 12px 2px; min-width: 0; }
  .name-row { gap: 8px; margin-bottom: 2px; }
  .name { font-weight: 650; min-width: 0; }
  .acts { display: flex; justify-content: flex-end; padding: 2px 6px 6px; }
  .more { display: flex; justify-content: center; margin-top: 16px; }
</style>
