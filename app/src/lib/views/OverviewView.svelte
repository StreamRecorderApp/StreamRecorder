<script lang="ts">
  import { onMount } from "svelte";
  import { app, go, openPlayer, openSheet, parseSession, watchLive } from "../store.svelte";
  import { get, url, type StatsResponse } from "../api";
  import { age, ageLevel, gb, hm, mb, platformName } from "../format";
  import { t } from "../i18n.svelte";
  import Icon from "../Icon.svelte";

  const e = $derived(app.engine!);
  const ONLINE = ["En espera (límite)", "No grabable"];
  const working = $derived(e.render.items.find((i) => i.is_working) ?? null);
  const queued = $derived(e.render.items.filter((i) => !i.is_working));
  const onlineCount = $derived(e.models.filter((m) => m.state === "Grabando" || ONLINE.includes(m.state)).length);
  const pausedCount = $derived(e.models.filter((m) => m.paused).length);
  const freeGb = $derived(e.disks.reduce((a, d) => a + (d.free_gb ?? 0), 0));
  const recent = $derived(e.render.history.slice(0, 5));

  let stats = $state<StatsResponse | null>(null);
  onMount(() => {
    get<StatsResponse>("/library/stats").then((d) => (stats = d)).catch(() => {});
  });

  const who = (name: string) => parseSession(name);
  const mbStr = (v: number) => (v >= 1024 ? `${(v / 1024).toFixed(2)} GB` : `${v.toFixed(0)} MB`);

  function addModel() {
    app.addRequest = true;
    go("live");
  }
</script>

<div class="page">
  <div class="ph">
    <h1>{t("overview.title")}</h1>
    <span class="sub">{t("overview.sub")}</span>
    <div class="r">
      <button onclick={() => go("viewer")}><Icon name="eye" size={15} />{t("overview.openViewer")}</button>
      <button class="primary" onclick={addModel}><Icon name="plus" size={15} />{t("live.addModel")}</button>
    </div>
  </div>

  <div class="ovcards">
    <section class="ovcard">
      <small>{t("overview.recordingNow")}</small>
      <b class="big num">{e.recording.active_count}<span class="of">/{e.recording.total_models}</span></b>
      <div class="subline">
        <span class="pill" class:live={e.recording.active_count > 0}>{e.recording.enabled ? t("overview.watchingOn") : t("overview.watchingOff")}</span>
        {#if e.recording.waiting}<span class="faint">{t("overview.waiting", { n: e.recording.waiting })}</span>{/if}
        {#if e.recording.limit}<span class="faint">{t("live.recordingCountLimit", { n: e.recording.active_count, limit: e.recording.limit })}</span>{/if}
      </div>
    </section>

    <section class="ovcard">
      <small>{t("overview.rendering")}</small>
      {#if working}
        <b class="big num">{working.pct != null ? `${Math.round(working.pct)} %` : "…"}</b>
        <div class="bar"><i style:width="{working.pct ?? 35}%"></i></div>
        <div class="subline faint ellipsis">{working.label} · {working.elapsed_str}</div>
      {:else}
        <b class="big muted">{t("overview.idle")}</b>
        <div class="subline faint">{e.render.queue_count ? t("overview.queueCount", { n: e.render.queue_count }) : t("overview.noQueue")}</div>
      {/if}
    </section>

    <section class="ovcard">
      <small>{t("overview.models")}</small>
      <b class="big num">{e.models.length}</b>
      <div class="subline faint">{t("overview.modelsSub", { online: onlineCount, paused: pausedCount })}</div>
    </section>

    <section class="ovcard">
      <small>{t("overview.disk")}</small>
      <b class="big num">{e.disks.length ? gb(freeGb) : "—"}</b>
      <div class="subline faint">{t("overview.diskSub", { n: e.disks.length })}</div>
    </section>
  </div>

  {#if e.recording.disk_warning}
    <div class="warnbanner"><Icon name="alert" size={15} />{e.recording.disk_warning}</div>
  {/if}

  <div class="ovcols">
    <div>
      <h2 class="sec">{t("overview.liveNow")} <span class="c">{e.active.length}</span><span class="line"></span>
        {#if e.active.length}<button class="ghost sm" onclick={() => go("viewer")}>{t("overview.openViewer")}<Icon name="chevron" size={13} /></button>{/if}
      </h2>
      {#if e.active.length}
        <div class="livegrid">
          {#each e.active as r (r.name)}
            {@const s = who(r.name)}
            <article class="lcard">
              <button class="lthumb" onclick={() => watchLive(r.name)} title={t("live.watchLiveTitle")}>
                {#if r.thumb}<img src={url(r.thumb)} alt="" />{:else}<span class="nothumb">{t("live.noThumb")}</span>{/if}
                <span class="lt">{t("live.liveBadge")}</span>
                <span class="lhov"><Icon name="eye" size={16} /></span>
              </button>
              <div class="linfo">
                <div class="row">
                  <button class="link ellipsis nm" onclick={() => s.platform && openSheet(`${s.platform}::${s.user}`)}>{s.user}</button>
                  {#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{platformName(s.platform)}</span>{/if}
                  <span class="grow"></span>
                  <span class="age num {ageLevel(r.age)}">{age(r.age)}</span>
                </div>
                <div class="lmeta num">{r.media} · {mbStr(r.mb)}</div>
              </div>
            </article>
          {/each}
        </div>
      {:else}
        <div class="emptybox">{e.recording.enabled ? t("overview.noLive") : t("live.watchStoppedHint")}</div>
      {/if}

      <h2 class="sec">{t("overview.queueTitle")} <span class="c">{e.render.items.length}</span><span class="line"></span>
        <button class="ghost sm" onclick={() => go("render")}>{t("nav.render")}<Icon name="chevron" size={13} /></button>
      </h2>
      {#if e.render.items.length}
        <div class="qlist">
          {#each e.render.items as it (it.name)}
            {@const s = who(it.name)}
            <div class="qrow">
              <Icon name="render" size={15} />
              <b class="ellipsis">{s.user}</b>
              {#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{platformName(s.platform)}</span>{/if}
              <span class="grow"></span>
              <span class="muted small ellipsis">{it.label}</span>
              <span class="num small faint">{it.pct != null ? `${Math.round(it.pct)} %` : it.elapsed_str}</span>
            </div>
          {/each}
        </div>
      {:else}
        <div class="emptybox">{t("overview.queueEmpty")}</div>
      {/if}
    </div>

    <div>
      <h2 class="sec">{t("overview.library")}<span class="line"></span>
        <button class="ghost sm" onclick={() => go("library")}>{t("overview.openLibrary")}<Icon name="chevron" size={13} /></button>
      </h2>
      <section class="sidecard">
        <div class="librow">
          <span class="libicon"><Icon name="library" size={18} /></span>
          <div>
            <b class="num">{stats ? t("overview.librarySub", { n: stats.total_count, duration: hm(stats.total_seconds) }) : "…"}</b>
            <small>{stats ? stats.total_size : ""}</small>
          </div>
        </div>
      </section>

      <h2 class="sec">{t("system.disks")}</h2>
      <section class="sidecard">
        {#each e.disks as d (d.drive)}
          <div class="diskrow">
            <span class="dl ellipsis"><b>{d.drive}</b> {d.label}</span>
            <span class="num">{gb(d.free_gb)}</span>
            <span class="level {d.level}"></span>
          </div>
        {:else}
          <div class="faint small">{t("system.noDisks")}</div>
        {/each}
      </section>

      <h2 class="sec">{t("overview.recent")}<span class="line"></span>
        <button class="ghost sm" onclick={() => go("activity")}>{t("overview.allActivity")}<Icon name="chevron" size={13} /></button>
      </h2>
      <section class="sidecard">
        {#each recent as h, i (h.name + h.finished + i)}
          {@const s = who(h.name)}
          <div class="rrow">
            <span class="res {h.ok ? 'ok' : 'bad'}"><Icon name={h.ok ? "check" : "alert"} size={13} /></span>
            <div class="grow">
              <div class="ellipsis"><b>{s.user}</b>{#if s.platform}<span class="faint small plat">{platformName(s.platform)}</span>{/if}</div>
              <small class="faint num">{h.finished} · {h.p ? mb(h.size_mb) : "—"}</small>
            </div>
            {#if h.p}<button class="ghost sm" title={t("render.play")} onclick={() => openPlayer([{ p: h.p!, name: h.name, user: s.user, platform: s.platform }], 0)}><Icon name="play" size={13} /></button>{/if}
          </div>
        {:else}
          <div class="faint small">{t("overview.noRecent")}</div>
        {/each}
      </section>
    </div>
  </div>
</div>

<style>
  .ovcards { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }
  .ovcard { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 14px; min-width: 0; }
  .ovcard small { display: block; font-size: 10px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--faint); margin-bottom: 6px; }
  .ovcard .big { display: block; font-size: 24px; font-weight: 650; letter-spacing: -.03em; line-height: 1.05; font-variant-numeric: tabular-nums; }
  .ovcard .big .of { font-size: 13px; font-weight: 500; color: var(--faint); margin-left: 2px; }
  .ovcard .bar { margin: 7px 0 6px; }
  .subline { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 7px; font-size: 11px; color: var(--muted); min-width: 0; }
  .ovcard .pill { font-size: 10px; padding: 0 6px; }
  .warnbanner { display: flex; align-items: center; gap: 8px; padding: 8px 12px; margin-bottom: 14px; border-radius: var(--radius); background: var(--warn-bg); border: 1px solid var(--warn-line); color: var(--warn-text); font-size: 12.5px; }
  .ovcols { display: grid; grid-template-columns: minmax(0, 1.45fr) minmax(280px, 1fr); gap: 22px; align-items: start; }
  .ovcols .sec { margin-top: 0; }
  .ovcols .sec .ghost { padding: 2px 4px; font-size: 11px; font-weight: 600; color: var(--muted); gap: 2px; }
  .livegrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px; margin-bottom: 20px; }
  .lcard { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }
  .lthumb { all: unset; display: block; position: relative; aspect-ratio: 16/9; width: 100%; background: var(--thumb-bg); cursor: pointer; }
  .lthumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .nothumb { position: absolute; inset: 0; display: grid; place-items: center; color: #8b95a3; font-size: 11.5px; }
  .lt { position: absolute; top: 7px; left: 7px; display: flex; align-items: center; gap: 5px; font-size: 9.5px; font-weight: 700; letter-spacing: .05em; padding: 1px 6px; border-radius: 4px; background: rgba(0, 0, 0, .62); color: #fff; }
  .lt::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: var(--live); }
  .lhov { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(0, 0, 0, .35); color: #fff; opacity: 0; transition: opacity .15s; }
  .lthumb:hover .lhov, .lthumb:focus-visible .lhov { opacity: 1; }
  .linfo { padding: 7px 9px 8px; }
  .linfo .nm { font-weight: 600; font-size: 12.5px; }
  .lmeta { color: var(--faint); font-size: 11px; margin-top: 2px; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: var(--danger-text); font-weight: 600; }
  .emptybox { border: 1px dashed var(--border); border-radius: var(--radius); padding: 16px; color: var(--muted); font-size: 12.5px; margin-bottom: 20px; }
  .qlist { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 4px 8px; margin-bottom: 20px; }
  .qrow { display: flex; align-items: center; gap: 8px; padding: 7px 4px; border-bottom: 1px solid var(--line); font-size: 12.5px; min-width: 0; }
  .qrow:last-child { border-bottom: 0; }
  .qrow b { font-weight: 600; }
  .sidecard { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 12px; margin-bottom: 18px; }
  .librow { display: flex; align-items: center; gap: 10px; }
  .libicon { width: 34px; height: 34px; border-radius: 8px; background: var(--accent-soft); color: var(--accent); display: grid; place-items: center; flex-shrink: 0; }
  .librow b { display: block; font-weight: 600; font-size: 12.5px; }
  .librow small { color: var(--faint); font-size: 11.5px; }
  .diskrow { display: flex; align-items: center; gap: 8px; padding: 5px 0; font-size: 12px; }
  .diskrow .dl { flex: 1; color: var(--muted); }
  .diskrow .dl b { color: var(--text); }
  .level { width: 6px; height: 6px; border-radius: 50%; background: var(--green); flex-shrink: 0; }
  .level.warn { background: var(--amber); } .level.low { background: var(--red); }
  .rrow { display: flex; align-items: center; gap: 8px; padding: 6px 0; border-bottom: 1px solid var(--line); font-size: 12px; }
  .rrow:last-child { border-bottom: 0; }
  .rrow small { display: block; font-size: 10.5px; }
  .rrow .plat { margin-left: 4px; }
  .res { width: 22px; height: 22px; border-radius: 6px; display: grid; place-items: center; flex-shrink: 0; }
  .res.ok { background: var(--success-bg); color: var(--green); }
  .res.bad { background: var(--danger-bg); color: var(--danger-text); }
  @media (max-width: 1100px) { .ovcards { grid-template-columns: repeat(2, minmax(0, 1fr)); } .ovcols { grid-template-columns: 1fr; } }
</style>
