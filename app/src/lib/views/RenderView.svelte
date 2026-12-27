<script lang="ts">
  import { app, openPlayer, parseSession, report } from "../store.svelte";
  import { post } from "../api";
  import { duration, mb } from "../format";
  import { t, tp } from "../i18n.svelte";
  import Icon from "../Icon.svelte";

  const r = $derived(app.engine!.render);
  const now = $derived(r.items.filter((i) => i.is_working));
  const queued = $derived(r.items.filter((i) => !i.is_working));
  const okCount = $derived(r.history.filter((h) => h.ok).length);
  let scanning = $state(false);

  async function scan() {
    scanning = true;
    report(await post("/api/recover-temp"));
    scanning = false;
  }
  const who = (name: string) => parseSession(name);
</script>

<div class="page">
  <div class="ph">
    <h1>{t("render.title")}</h1>
    <span class="sub">
      {r.merge_gap_minutes > 0 ? t("render.mergeGap", { n: r.merge_gap_minutes }) : t("render.noMerge")} ·
      {r.min_recording_seconds > 0 ? t("render.discardShort", { n: r.min_recording_seconds }) : t("render.noDiscard")} · {t("render.worksStopped")}
    </span>
    <div class="r">
      <button onclick={scan} disabled={scanning} title={t("render.recoverHint")}><Icon name="refresh" size={15} />{t("render.recover")}</button>
    </div>
  </div>

  {#if r.pending_merge}
    <div class="banner-box">
      <div class="banner"><Icon name="render" size={16} /><span>{@html tp("render.pendingMerge", r.pending_merge, { gap: r.merge_gap_minutes })}</span></div>
      {#if r.pending_merge_items?.length}
        <div class="banner-list" title={t("render.pendingMergeHint")}>
          {#each r.pending_merge_items as p (p.name)}
            {@const s = who(p.name)}
            <span class="wait-chip">
              <b>{p.user || s.user}</b>{#if p.platform || s.platform}<small>{p.platform || s.platform}</small>{/if}
              {#if p.remaining != null}<em>~{Math.max(1, Math.ceil(p.remaining / 60))} min</em>{/if}
            </span>
          {/each}
        </div>
      {/if}
    </div>
  {/if}

  <h2 class="sec">{t("render.now")} <span class="c">{now.length}</span><span class="line"></span></h2>
  {#if now.length}
    <div class="jobs">
      {#each now as it (it.name)}
        {@const s = who(it.name)}
        <div class="job">
          <div class="row">
            <b class="ellipsis">{s.user}</b>{#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{s.platform}</span>{/if}
            <span class="grow"></span>
            <span class="label">{it.label}</span>
          </div>
          <div class="mono faint ellipsis file" title={it.name}>{it.name}</div>
          <div class="bar">{#if it.pct != null}<i style:width="{it.pct}%"></i>{:else}<span class="indet"></span>{/if}</div>
          <div class="nums num"><span>{#if it.pct != null}<b>{Math.round(it.pct)} %</b>{/if}</span><span>{it.elapsed_str}</span><span class="grow"></span><span>{it.duration_str}</span></div>
        </div>
      {/each}
    </div>
  {:else}
    <div class="none">{t("render.nothingRendering")}</div>
  {/if}

  <h2 class="sec">{t("render.queue")} <span class="c">{queued.length}</span><span class="line"></span></h2>
  {#if queued.length}
    <div class="tbox">
      <table class="t">
        <thead><tr><th>{t("render.colModel")}</th><th>{t("render.colSession")}</th><th>{t("render.colState")}</th><th class="n">{t("render.colDuration")}</th></tr></thead>
        <tbody>
          {#each queued as it (it.name)}
            {@const s = who(it.name)}
            <tr>
              <td><div class="row"><b>{s.user}</b>{#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{s.platform}</span>{/if}</div></td>
              <td class="mono faint ellipsis" title={it.name}>{it.name}</td>
              <td class="muted">{it.label}</td>
              <td class="n">{it.duration_str}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {:else}
    <div class="none">{t("render.queueEmpty")}</div>
  {/if}

  <h2 class="sec">{t("render.finished")} <span class="c">{r.history.length}{r.history.length && okCount < r.history.length ? t("render.withErrors", { n: r.history.length - okCount }) : ""}</span><span class="line"></span></h2>
  {#if r.history.length}
    <div class="tbox">
      <table class="t">
        <thead><tr><th>{t("render.colVideo")}</th><th>{t("render.colResult")}</th><th class="n">{t("render.colDuration")}</th><th class="n">{t("render.colTook")}</th><th class="n">{t("render.colSize")}</th><th class="n">{t("render.colCodec")}</th><th class="n">{t("render.colTime")}</th><th></th></tr></thead>
        <tbody>
          {#each r.history as h, i (h.name + h.finished + i)}
            {@const s = who(h.name)}
            <tr>
              <td><div class="row"><b class="ellipsis" title={h.name}>{s.user}</b>{#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{s.platform}</span>{/if}</div></td>
              <td>
                <div class="res-cell">
                  {#if h.ok}<span class="res ok"><Icon name="check" size={14} />{t("render.ready")}</span>{:else}<span class="res bad"><Icon name="alert" size={14} />{t("render.failed")}</span>{/if}
                  {#if h.ok && h.parts && h.parts > 1}
                    <span class="merged" title={t("render.mergedHint", { n: h.parts })}><Icon name="render" size={12} />{t("render.merged", { n: h.parts })}</span>
                  {/if}
                </div>
              </td>
              <td class="n">{duration(h.video_secs)}</td>
              <td class="n">{duration(h.render_secs)}{h.video_secs && h.render_secs ? ` · ${(h.video_secs / h.render_secs).toFixed(1)}×` : ""}</td>
              <td class="n">{mb(h.size_mb)}</td>
              <td class="n">{h.codec.toUpperCase()}</td>
              <td class="n">{h.finished}</td>
              <td class="n">{#if h.p}<button class="ghost sm" title={t("render.play")} onclick={() => openPlayer([{ p: h.p!, name: h.name, user: s.user, platform: s.platform }], 0)}><Icon name="play" size={13} />{t("render.watch")}</button>{/if}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {:else}
    <div class="none">{t("render.noHistory")}</div>
  {/if}
</div>

<style>
  .banner-box { margin-bottom: 14px; }
  .banner { display: flex; gap: 10px; align-items: center; padding: 9px 14px; border-radius: var(--radius); background: var(--info-bg); border: 1px solid var(--accent-line); color: var(--info-text); font-size: 13.5px; }
  .banner :global(svg) { color: var(--accent); flex-shrink: 0; }
  .banner-list { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; padding-left: 4px; }
  .wait-chip { display: inline-flex; align-items: center; gap: 5px; padding: 3px 8px; border-radius: 999px; background: var(--panel); border: 1px solid var(--border); font-size: 12px; }
  .wait-chip b { font-weight: 600; }
  .wait-chip small { color: var(--muted); font-size: 11.5px; }
  .wait-chip em { color: var(--muted); font-style: normal; font-size: 11px; }
  .res-cell { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .merged { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); font-size: 11.5px; font-weight: 600; white-space: nowrap; }
  .merged :global(svg) { color: var(--accent); }
  .none { color: var(--muted); font-size: 13.5px; padding: 2px; }
  .jobs { display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 14px; }
  .job { padding: 14px 16px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 6px; }
  .job b { font-size: 15px; font-weight: 650; }
  .label { font-size: 12.5px; font-weight: 600; color: var(--accent); white-space: nowrap; }
  .file { font-size: 12px; }
  .bar { margin-top: 4px; }
  .indet { position: absolute; inset: 0; width: 35%; background: var(--accent); border-radius: 9px; animation: slide 1.2s infinite ease-in-out; }
  @keyframes slide { from { left: -35%; } to { left: 100%; } }
  .nums { display: flex; gap: 14px; font-size: 12.5px; color: var(--muted); }
  .nums b { color: var(--text); font-weight: 600; }
  td.ellipsis { max-width: 320px; }
  .res { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; font-size: 13px; }
  .res.ok { color: var(--green); }
  .res.bad { color: var(--danger-text); }
</style>
