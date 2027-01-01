<script lang="ts">
  import { onMount } from "svelte";
  import { app, openPlayer, parseSession, toast } from "../store.svelte";
  import { get } from "../api";
  import { t } from "../i18n.svelte";
  import Icon from "../Icon.svelte";

  type Line = { t: string; level: "info" | "warn" | "error"; text: string };
  type LogPayload = { lines: Line[]; errors?: number; warnings?: number };

  const e = $derived(app.engine!);
  let lines = $state<Line[]>([]);
  let totalErr = $state(0);
  let totalWarn = $state(0);
  let level = $state<"all" | "info" | "warn" | "error">("all");
  let q = $state("");
  let loading = $state(true);
  let lastLoad = $state<Date | null>(null);

  async function load() {
    try {
      const res = await get<LogPayload>("/api/log?limit=10000");
      lines = res.lines;
      totalErr = res.errors ?? 0;
      totalWarn = res.warnings ?? 0;
      lastLoad = new Date();
    } catch {
      if (!lines.length) toast(t("activity.loadError"), "warn");
    }
    loading = false;
  }
  onMount(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  });

  const shown = $derived.by(() => {
    const s = q.trim().toLowerCase();
    return lines.filter((l) => {
      if (level !== "all" && l.level !== level) return false;
      if (s && !l.text.toLowerCase().includes(s)) return false;
      return true;
    });
  });
  const MAX_RENDERED = 1500;
  const visible = $derived(shown.slice(0, MAX_RENDERED));

  const okRenders = $derived(e.render.history.filter((h) => h.ok).length);
  const badRenders = $derived(e.render.history.length - okRenders);
  const lvIcon = { info: "log", warn: "alert", error: "close" };
  const lvText = (lv: Line["level"]) => t(`activity.${lv}`);
</script>

<div class="page">
  <div class="ph">
    <h1>{t("activity.title")}</h1>
    <span class="sub">{t("activity.sub")}</span>
    <div class="r"><button onclick={load}><Icon name="refresh" size={15} />{t("activity.refresh")}</button></div>
  </div>

  <div class="sum">
    <section class="scard">
      <small>{t("overview.recordingNow")}</small>
      <b class="num">{e.recording.active_count}</b>
      <span class="faint small">{t("activity.session")}</span>
    </section>
    <section class="scard">
      <small>{t("activity.renders")}</small>
      <b class="num">{okRenders}<span class="of">/{e.render.history.length}</span></b>
      <span class="faint small">{badRenders ? t("render.withErrors", { n: badRenders }).replace(/^[·\s]+/, "") : t("render.ready")}</span>
    </section>
    <section class="scard">
      <small>{t("activity.warn")}</small>
      <b class="num amber">{totalWarn}</b>
      <span class="faint small">{t("activity.session")}</span>
    </section>
    <section class="scard">
      <small>{t("activity.error")}</small>
      <b class="num {totalErr ? 'red' : ''}">{totalErr}</b>
      <span class="faint small">{t("activity.session")}</span>
    </section>
  </div>

  <div class="grid">
    <section class="panel">
      <div class="phead">
        <h2>{t("activity.events")} <span class="c num">{shown.length}</span></h2>
        <div class="segs">
          <div class="seg">
            <button class:on={level === "all"} onclick={() => (level = "all")}>{t("activity.all")}</button>
            <button class:on={level === "info"} onclick={() => (level = "info")}>{t("activity.info")}</button>
            <button class:on={level === "warn"} onclick={() => (level = "warn")}>{t("activity.warn")}</button>
            <button class:on={level === "error"} onclick={() => (level = "error")}>{t("activity.error")}</button>
          </div>
        </div>
        <label class="search"><Icon name="search" size={14} /><input type="search" placeholder={t("activity.searchPlaceholder")} bind:value={q} /></label>
      </div>
      <div class="feed">
        {#if loading && !lines.length}
          <div class="empty">{t("set.loading")}</div>
        {:else}
          {#if shown.length > MAX_RENDERED}
            <div class="trunc">{t("activity.logTruncated", { n: MAX_RENDERED, total: shown.length })}</div>
          {/if}
          {#each visible as l, i (i)}
            <article class="ev {l.level}">
              <span class="evic"><Icon name={lvIcon[l.level]} size={13} /></span>
              <div class="evbody">
                <div class="tx">{l.text}</div>
                <div class="meta"><span class="num">{l.t}</span><span class="lvl {l.level}">{lvText(l.level)}</span></div>
              </div>
            </article>
          {:else}
            <div class="empty">{t("activity.empty")}</div>
          {/each}
        {/if}
      </div>
    </section>

    <section class="panel renders">
      <div class="phead">
        <h2>{t("activity.renders")} <span class="c num">{e.render.history.length}</span></h2>
      </div>
      <div class="rlist">
        {#each e.render.history.slice(0, 30) as h, i (h.name + h.finished + i)}
          {@const s = parseSession(h.name)}
          <article class="ritem">
            <span class="ric {h.ok ? 'ok' : 'bad'}"><Icon name={h.ok ? "check" : "alert"} size={13} /></span>
            <div class="grow">
              <div class="ellipsis"><b>{s.user}</b> {#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{s.platform}</span>{/if}</div>
              <small class="faint num">{h.finished} · {h.video_secs != null ? `${Math.round(h.video_secs / 60)} min` : "—"} · {h.size_mb != null ? `${Math.round(h.size_mb)} MB` : "—"}</small>
            </div>
            {#if h.p}<button class="ghost sm" title={t("render.play")} onclick={() => openPlayer([{ p: h.p!, name: h.name, user: s.user, platform: s.platform }], 0)}><Icon name="play" size={13} /></button>{/if}
          </article>
        {:else}
          <div class="empty sm">{t("activity.noRenders")}</div>
        {/each}
      </div>
    </section>
  </div>
</div>

<style>
  .sum { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
  .scard { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 12px; min-width: 0; }
  .scard small { display: block; font-size: 9.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--faint); margin-bottom: 4px; }
  .scard b { display: block; font-size: 20px; font-weight: 650; line-height: 1.1; font-variant-numeric: tabular-nums; }
  .scard b .of { font-size: 12px; font-weight: 500; color: var(--faint); }
  .scard b.amber { color: var(--amber); } .scard b.red { color: var(--danger-text); }
  .scard > span { display: block; margin-top: 3px; font-size: 10.5px; }
  .grid { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(240px, 1fr); gap: 14px; align-items: start; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); min-width: 0; }
  .phead { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 10px 12px; border-bottom: 1px solid var(--line); }
  .phead h2 { margin: 0; font-size: 12px; font-weight: 600; display: flex; gap: 6px; align-items: center; }
  .phead h2 .c { color: var(--faint); font-weight: 500; }
  .segs { margin-left: auto; }
  .segs .seg button { padding: 3px 8px; font-size: 11px; }
  .phead .search { width: 170px; }
  .phead .search input { width: 100%; padding: 4px 0; font-size: 11px; }
  .feed { max-height: calc(100vh - 300px); min-height: 260px; overflow: auto; padding: 4px 0; }
  .trunc { padding: 8px 12px; font-size: 12px; color: var(--muted); }
  .ev { display: flex; gap: 9px; padding: 7px 12px; border-bottom: 1px solid var(--line); }
  .ev:last-child { border-bottom: 0; }
  .evic { width: 22px; height: 22px; border-radius: 6px; display: grid; place-items: center; flex-shrink: 0; background: var(--panel-2); color: var(--faint); margin-top: 1px; }
  .ev.warn .evic { background: var(--warn-bg); color: var(--warn-text); }
  .ev.error .evic { background: var(--danger-bg); color: var(--danger-text); }
  .evbody { min-width: 0; flex: 1; }
  .tx { font-size: 12px; line-height: 1.45; color: var(--text); overflow-wrap: anywhere; white-space: pre-wrap; }
  .ev.error .tx { color: var(--danger-text); }
  .meta { display: flex; gap: 8px; align-items: center; margin-top: 2px; font-size: 10px; color: var(--faint); }
  .lvl { font-weight: 600; }
  .lvl.warn { color: var(--amber); } .lvl.error { color: var(--danger-text); }
  .rlist { padding: 4px 8px; max-height: calc(100vh - 300px); min-height: 160px; overflow: auto; }
  .ritem { display: flex; align-items: center; gap: 8px; padding: 7px 2px; border-bottom: 1px solid var(--line); font-size: 12px; }
  .ritem:last-child { border-bottom: 0; }
  .ritem b { font-weight: 600; }
  .ritem small { display: block; font-size: 10.5px; margin-top: 2px; }
  .ric { width: 22px; height: 22px; border-radius: 6px; display: grid; place-items: center; flex-shrink: 0; }
  .ric.ok { background: var(--success-bg); color: var(--green); }
  .ric.bad { background: var(--danger-bg); color: var(--danger-text); }
  @media (max-width: 1050px) { .sum { grid-template-columns: repeat(2, minmax(0, 1fr)); } .grid { grid-template-columns: 1fr; } }
</style>
