<script lang="ts">
  import { onMount } from "svelte";
  import { openSheet, toast } from "../store.svelte";
  import { get, type StatsResponse, type ModelStats } from "../api";
  import { hm, since } from "../format";
  import BarChart from "../BarChart.svelte";
  import Icon from "../Icon.svelte";

  let data = $state<StatsResponse | null>(null);
  let loading = $state(true);
  let q = $state("");
  let sort = $state<"seconds" | "count" | "bytes" | "last_epoch" | "user">("seconds");
  let asc = $state(false);

  async function load() {
    loading = true;
    try { data = await get<StatsResponse>("/library/stats"); }
    catch { toast("No se pudieron cargar las estadísticas.", "warn"); }
    loading = false;
  }
  onMount(load);

  const rows = $derived.by(() => {
    if (!data) return [] as ModelStats[];
    const s = q.trim().toLowerCase();
    const list = data.models.filter((m) => !s || m.user.toLowerCase().includes(s));
    const dir = asc ? 1 : -1;
    return [...list].sort((a, b) =>
      sort === "user" ? -dir * a.user.localeCompare(b.user) : dir * ((a[sort] as number) - (b[sort] as number)),
    );
  });
  const maxSec = $derived(Math.max(1, ...(data?.models.map((m) => m.seconds) ?? [1])));
  const allHours = $derived(
    data ? Array.from({ length: 24 }, (_, h) => data!.models.reduce((acc, m) => acc + m.hours[h], 0)) : [],
  );
  const pad = (h: number) => String(h % 24).padStart(2, "0") + ":00";

  function by(col: typeof sort) {
    if (sort === col) asc = !asc;
    else { sort = col; asc = col === "user"; }
  }
  const arrow = (col: typeof sort) => (sort === col ? (asc ? " ▲" : " ▼") : "");
</script>

<header class="head">
  <div>
    <h1>Estadísticas</h1>
    <div class="muted small">Calculadas a partir de los vídeos de la Biblioteca</div>
  </div>
  <div class="row">
    <div class="search"><Icon name="search" size={16} /><input type="search" placeholder="Buscar modelo…" bind:value={q} /></div>
    <button onclick={load} title="Actualizar"><Icon name="refresh" size={16} /></button>
  </div>
</header>

{#if loading && !data}
  <div class="empty">Calculando… (la primera vez mide la duración de todos los vídeos)</div>
{:else if data && !data.models.length}
  <div class="empty card">Todavía no hay vídeos en la Biblioteca.</div>
{:else if data}
  <div class="tiles">
    <div class="tile card"><span class="v">{hm(data.total_seconds)}</span><span class="l">grabadas en total</span></div>
    <div class="tile card"><span class="v">{data.total_count}</span><span class="l">vídeos</span></div>
    <div class="tile card"><span class="v">{data.total_size}</span><span class="l">en disco</span></div>
    <div class="tile card"><span class="v">{data.models.length}</span><span class="l">modelos con vídeos</span></div>
  </div>

  <section class="card chart-card">
    <h2>Tiempo grabado por hora del día (todas las modelos)</h2>
    <BarChart values={allHours} labels={allHours.map((_, i) => String(i))} tickEvery={2} format={hm} tipLabel={(_, i) => `${pad(i)} – ${pad(i + 1)}`} height={110} />
  </section>

  <div class="table card" class:dim={loading}>
    <div class="tr th">
      <button class="c-name" onclick={() => by("user")}>Modelo{arrow("user")}</button>
      <button class="c-time" onclick={() => by("seconds")}>Tiempo grabado{arrow("seconds")}</button>
      <button class="c-num" onclick={() => by("count")}>Vídeos{arrow("count")}</button>
      <button class="c-num" onclick={() => by("bytes")}>Tamaño{arrow("bytes")}</button>
      <button class="c-last" onclick={() => by("last_epoch")}>Última vez{arrow("last_epoch")}</button>
    </div>
    {#each rows as m (m.key)}
      <button class="tr" onclick={() => openSheet(m.key)} title="Ver la ficha de {m.user}">
        <span class="c-name row"><span class="ellipsis uname">{m.user}</span><span class="plat-tag {m.platform.toLowerCase()}">{m.platform}</span></span>
        <span class="c-time"><span class="meter"><span style:width="{(m.seconds / maxSec) * 100}%"></span></span><span class="tv">{hm(m.seconds)}</span></span>
        <span class="c-num">{m.count}</span>
        <span class="c-num">{m.size}</span>
        <span class="c-last muted">{since(m.last_epoch)}</span>
      </button>
    {:else}
      <div class="empty">Ninguna modelo coincide.</div>
    {/each}
  </div>
{/if}

<style>
  .head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
  .small { font-size: .8rem; }
  .search { display: flex; align-items: center; gap: 6px; color: var(--muted); }
  .search input { width: 220px; }
  .tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 14px; }
  .tile { display: flex; flex-direction: column; gap: 2px; padding: 12px 16px; }
  .tile .v { font-size: 1.35rem; font-weight: 700; }
  .tile .l { color: var(--muted); font-size: .8rem; }
  .chart-card { margin-bottom: 14px; }
  .chart-card h2 { font-size: .9rem; color: var(--muted); font-weight: 600; }
  .table { padding: 6px; transition: opacity .15s; }
  .table.dim { opacity: .55; }
  .tr { all: unset; box-sizing: border-box; width: 100%; display: grid; grid-template-columns: minmax(180px, 1.4fr) minmax(200px, 1.6fr) 80px 100px 120px; align-items: center; gap: 12px; padding: 8px 10px; border-radius: 8px; cursor: pointer; }
  .tr:not(.th):hover { background: var(--hover); }
  .th { cursor: default; border-bottom: 1px solid var(--border); border-radius: 0; margin-bottom: 4px; }
  .th button { all: unset; cursor: pointer; font-size: .75rem; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: .05em; }
  .th button:hover { color: var(--text); }
  .th .c-num, .th .c-last { justify-self: end; }
  .uname { font-weight: 600; min-width: 0; }
  .c-name { min-width: 0; }
  .c-time { display: flex; align-items: center; gap: 10px; }
  .meter { flex: 1; height: 8px; background: var(--panel-2); border-radius: 4px; overflow: hidden; }
  .meter span { display: block; height: 100%; background: var(--accent); border-radius: 4px; }
  .tv { width: 84px; text-align: right; font-variant-numeric: tabular-nums; }
  .c-num { text-align: right; font-variant-numeric: tabular-nums; }
  .c-last { text-align: right; }
  @media (max-width: 900px) { .tiles { grid-template-columns: repeat(2, 1fr); } .tr { grid-template-columns: 1fr 1fr 60px 90px; } .c-last { display: none; } }
</style>
