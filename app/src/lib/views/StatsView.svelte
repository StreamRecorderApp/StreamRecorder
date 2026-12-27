<script lang="ts">
  import { onMount } from "svelte";
  import { openSheet, toast } from "../store.svelte";
  import { get, type StatsResponse, type ModelStats } from "../api";
  import { hm, since } from "../format";
  import BarChart from "../BarChart.svelte";
  import { t } from "../i18n.svelte";
  import Icon from "../Icon.svelte";
  import { modelMatchesLink, parseModelLink } from "../modelSearch";

  let data = $state<StatsResponse | null>(null);
  let loading = $state(true);
  let q = $state("");
  let sort = $state<"seconds" | "count" | "bytes" | "last_epoch" | "user">("seconds");
  let asc = $state(false);

  async function load() {
    loading = true;
    try { data = await get<StatsResponse>("/library/stats"); }
    catch { toast(t("stats.loadError"), "warn"); }
    loading = false;
  }
  onMount(load);

  const rows = $derived.by(() => {
    if (!data) return [] as ModelStats[];
    const link = parseModelLink(q);
    const s = q.trim().toLowerCase();
    const list = data.models.filter((m) => link
      ? modelMatchesLink(m, link)
      : (!s || m.user.toLowerCase().includes(s)));
    const dir = asc ? 1 : -1;
    return [...list].sort((a, b) =>
      sort === "user" ? -dir * a.user.localeCompare(b.user) : dir * ((a[sort] as number) - (b[sort] as number)),
    );
  });
  const top = $derived(data ? [...data.models].sort((a, b) => b.seconds - a.seconds).slice(0, 8) : []);
  const maxSec = $derived(Math.max(1, ...(data?.models.map((m) => m.seconds) ?? [1])));
  const allHours = $derived(data ? Array.from({ length: 24 }, (_, h) => data!.models.reduce((acc, m) => acc + m.hours[h], 0)) : []);
  const allDays = $derived(data ? Array.from({ length: 7 }, (_, d) => data!.models.reduce((acc, m) => acc + (m.weekdays[d] ?? 0), 0)) : []);
  const DAYS = $derived(t("stats.weekdays").split(","));
  const pad = (h: number) => String(h % 24).padStart(2, "0") + ":00";

  function by(col: typeof sort) {
    if (sort === col) asc = !asc;
    else { sort = col; asc = col === "user"; }
  }
  const arrow = (col: typeof sort) => (sort === col ? (asc ? " ▲" : " ▼") : "");
</script>

<div class="page">
  <div class="ph">
    <h1>{t("stats.title")}</h1>
    <span class="sub">{t("stats.sub")}</span>
    <div class="r"><button class="ghost" onclick={load} title={t("stats.refresh")}><Icon name="refresh" size={16} /></button></div>
  </div>

  {#if loading && !data}
    <div class="empty">{t("stats.loading")}</div>
  {:else if data && !data.models.length}
    <div class="empty">{t("stats.noVideos")}</div>
  {:else if data}
    <div class="facts">
      <div><small>{t("stats.totalTime")}</small><b>{hm(data.total_seconds)}</b></div>
      <div><small>{t("stats.videos")}</small><b>{data.total_count}</b></div>
      <div><small>{t("stats.onDisk")}</small><b>{data.total_size}</b></div>
      <div><small>{t("stats.modelsWithVideos")}</small><b>{data.models.length}</b></div>
    </div>

    <div class="charts">
      <section class="chart">
        <h3>{t("stats.byHour")}</h3>
        <div class="cs">{t("stats.byHourHint")}</div>
        <BarChart values={allHours} labels={allHours.map((_, i) => String(i))} tickEvery={2} format={hm} tipLabel={(_, i) => `${pad(i)} – ${pad(i + 1)}`} height={150} />
      </section>
      <section class="chart">
        <h3>{t("stats.topModels")}</h3>
        <div class="cs">{t("stats.topHint", { n: top.length })}</div>
        <div class="rank">
          {#each top as m (m.key)}
            <button class="rk" onclick={() => openSheet(m.key)} title={t("player.profileTitle", { user: m.user })}>
              <span class="ellipsis">{m.user}</span>
              <span class="bt"><span style:width="{(m.seconds / maxSec) * 100}%"></span></span>
              <span class="v num">{hm(m.seconds)}</span>
            </button>
          {/each}
        </div>
      </section>
      <section class="chart wide">
        <h3>{t("stats.byWeekday")}</h3>
        <div class="cs">{t("stats.byWeekdayHint")}</div>
        <BarChart values={allDays} labels={t("stats.weekdayShort").split(",")} format={hm} tipLabel={(_, i) => DAYS[i]} height={90} />
      </section>
    </div>

    <div class="ph tablehead">
      <h2>{t("stats.allModels")}</h2>
      <div class="r"><label class="search"><Icon name="search" size={15} /><input type="search" placeholder={t("stats.searchPlaceholder")} bind:value={q} /></label></div>
    </div>
    <div class="table" class:dim={loading}>
      <div class="tr th">
        <button class="c-name" onclick={() => by("user")}>{t("stats.colModel")}{arrow("user")}</button>
        <button class="c-time" onclick={() => by("seconds")}>{t("stats.colTime")}{arrow("seconds")}</button>
        <button class="c-num" onclick={() => by("count")}>{t("stats.colVideos")}{arrow("count")}</button>
        <button class="c-num" onclick={() => by("bytes")}>{t("stats.colSize")}{arrow("bytes")}</button>
        <button class="c-last" onclick={() => by("last_epoch")}>{t("stats.colLast")}{arrow("last_epoch")}</button>
      </div>
      {#each rows as m (m.key)}
        <button class="tr" onclick={() => openSheet(m.key)} title={t("player.profileTitle", { user: m.user })}>
          <span class="c-name row"><span class="ellipsis uname">{m.user}</span><span class="plat-tag {m.platform.toLowerCase()}">{m.platform}</span></span>
          <span class="c-time"><span class="meter"><span style:width="{(m.seconds / maxSec) * 100}%"></span></span><span class="tv num">{hm(m.seconds)}</span></span>
          <span class="c-num num">{m.count}</span>
          <span class="c-num num">{m.size}</span>
          <span class="c-last muted">{since(m.last_epoch)}</span>
        </button>
      {:else}
        <div class="empty">{t("stats.noMatch")}</div>
      {/each}
    </div>
  {/if}
</div>

<style>
  .facts { display: flex; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); margin-bottom: 16px; }
  .facts div { flex: 1; padding: 12px 16px; border-left: 1px solid var(--line); min-width: 0; }
  .facts div:first-child { border-left: 0; }
  .facts small { color: var(--faint); font-size: 12.5px; display: block; }
  .facts b { font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .charts { display: grid; grid-template-columns: 1.4fr 1fr; gap: 14px; }
  .chart { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px 12px; min-width: 0; }
  .chart.wide { grid-column: 1 / -1; }
  .chart h3 { margin: 0; font-size: 14px; font-weight: 600; }
  .chart .cs { color: var(--faint); font-size: 12.5px; margin-bottom: 12px; }
  .rank { display: flex; flex-direction: column; gap: 4px; }
  .rk { display: grid; grid-template-columns: 110px 1fr 76px; gap: 10px; align-items: center; padding: 3px 4px; background: transparent; border: 0; font-weight: 400; font-size: 13px; text-align: left; justify-items: stretch; }
  .rk:hover { background: var(--panel-2); }
  .bt { height: 12px; display: block; }
  .bt span { display: block; height: 100%; background: var(--accent); opacity: .85; border-radius: 0 3px 3px 0; }
  .rk:hover .bt span { opacity: 1; }
  .v { text-align: right; color: var(--muted); }
  .tablehead { margin: 26px 0 10px; }
  .tablehead h2 { margin: 0; }
  .table { padding: 6px; transition: opacity .15s; background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); }
  .table.dim { opacity: .55; }
  .tr { all: unset; box-sizing: border-box; width: 100%; display: grid; grid-template-columns: minmax(180px, 1.4fr) minmax(200px, 1.6fr) 80px 100px 120px; align-items: center; gap: 12px; padding: 8px 10px; border-radius: 8px; cursor: pointer; }
  .tr:not(.th):hover { background: var(--hover); }
  .tr:focus-visible { outline: 2px solid var(--accent); }
  .th { cursor: default; border-bottom: 1px solid var(--border); border-radius: 0; margin-bottom: 4px; }
  .th button { all: unset; cursor: pointer; font-size: 12px; color: var(--faint); font-weight: 600; }
  .th button:hover { color: var(--text); }
  .th .c-num, .th .c-last { justify-self: end; }
  .uname { font-weight: 600; }
  .c-name { min-width: 0; }
  .c-time { display: flex; align-items: center; gap: 10px; }
  .meter { flex: 1; height: 8px; background: var(--panel-2); border-radius: 4px; overflow: hidden; }
  .meter span { display: block; height: 100%; background: var(--accent); border-radius: 4px; opacity: .85; }
  .tv { width: 84px; text-align: right; }
  .c-num { text-align: right; }
  .c-last { text-align: right; }
  @media (max-width: 1000px) { .charts { grid-template-columns: 1fr; } .tr { grid-template-columns: 1fr 1fr 60px 90px; } .c-last { display: none; } }
</style>
