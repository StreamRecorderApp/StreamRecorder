<script lang="ts">
  import { onMount } from "svelte";
  import { get, post } from "../api";
  import { toast } from "../store.svelte";
  import { t } from "../i18n.svelte";
  import Icon from "../Icon.svelte";

  type S = Record<string, unknown>;
  let raw = $state<S | null>(null);
  let enabled = $state(false);
  let from = $state("00:00");
  let to = $state("08:00");
  let saving = $state(false);
  let loadError = $state(false);
  let now = $state(new Date());

  function hhmm(v: string): number | null {
    const m = String(v || "").match(/^(\d{1,2}):(\d{2})$/);
    if (!m) return null;
    const h = Number(m[1]), mi = Number(m[2]);
    if (h > 23 || mi > 59) return null;
    return h * 60 + mi;
  }
  const valid = $derived(hhmm(from) !== null && hhmm(to) !== null);
  const startM = $derived(hhmm(from) ?? 0);
  const endM = $derived(hhmm(to) ?? 0);
  const same = $derived(valid && startM === endM);
  const allDay = $derived(same);
  const nowM = $derived(now.getHours() * 60 + now.getMinutes());
  const inAt = (minute: number) => !valid || allDay || (startM < endM ? minute >= startM && minute < endM : minute >= startM || minute < endM);
  const nowInside = $derived(inAt(nowM));
  const dirty = $derived(
    !!raw && (enabled !== !!raw.record_schedule_enabled || from !== String(raw.record_schedule_from ?? "00:00") || to !== String(raw.record_schedule_to ?? "08:00")),
  );
  const blocked = $derived(enabled && same);
  const hours = Array.from({ length: 24 }, (_, h) => h);
  const fmtTime = (m: number) => `${String(Math.floor((m % 1440) / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  const nextChange = $derived.by(() => {
    if (!enabled || !valid || allDay) return null;
    const cs = startM > nowM ? startM : startM + 1440;
    const ce = endM > nowM ? endM : endM + 1440;
    return fmtTime(Math.min(cs, ce));
  });

  async function load() {
    try {
      const d = await get<{ settings: S }>("/api/settings");
      raw = d.settings;
      enabled = !!d.settings.record_schedule_enabled;
      from = String(d.settings.record_schedule_from ?? "00:00");
      to = String(d.settings.record_schedule_to ?? "08:00");
      loadError = false;
    } catch {
      loadError = true;
    }
  }
  async function save(ev?: SubmitEvent) {
    ev?.preventDefault();
    if (!raw || saving || blocked) return;
    saving = true;
    const res = await post<{ ok: boolean; msg: string }>("/api/settings", {
      ...raw,
      record_schedule_enabled: enabled,
      record_schedule_from: from,
      record_schedule_to: to,
    }).catch(() => ({ ok: false, msg: t("schedule.saveError") }));
    saving = false;
    if (res.ok) {
      await load();
      toast(t("schedule.saved"));
    } else {
      toast(res.msg || t("schedule.saveError"), "warn");
    }
  }

  onMount(() => {
    load();
    const timer = setInterval(() => (now = new Date()), 30_000);
    return () => clearInterval(timer);
  });
</script>

<div class="page">
  <div class="ph">
    <h1>{t("schedule.title")}</h1>
    <span class="sub">{t("schedule.sub")}</span>
    <div class="r">
      {#if raw}<span class="pill" class:live={enabled}>{enabled ? t("schedule.badgeOn") : t("schedule.badgeOff")}</span>{/if}
      <button class="primary" type="submit" form="schedule-form" disabled={!dirty || saving || blocked}><Icon name="check" size={15} />{saving ? t("set.saving") : t("set.save")}</button>
    </div>
  </div>

  {#if loadError}
    <div class="card emptybox">{t("schedule.loadError")} <button class="sm" onclick={load}>{t("shell.retry")}</button></div>
  {:else if !raw}
    <div class="empty">{t("set.loading")}</div>
  {:else}
    <div class="sum">
      <section class="scard">
        <small>{t("schedule.status")}</small>
        <div class="statusline">
          <span class="dot" class:on={enabled && nowInside} class:off={enabled && !nowInside} class:idle={!enabled}></span>
          <b>{!enabled ? t("schedule.badgeOff") : nowInside ? t("schedule.badgeOn") : t("schedule.outWindow")}</b>
        </div>
        <p>{!enabled ? t("schedule.disabled") : valid && nowInside ? t("schedule.inWindow") : t("schedule.outWindow")}</p>
      </section>
      <section class="scard">
        <small>{t("set.scheduleWindow")}</small>
        <b class="big num">{from} – {to}</b>
        <p>{valid ? (allDay ? t("schedule.everyDay") + " · 24 h" : t("schedule.everyDay")) : "—"}</p>
      </section>
      <section class="scard">
        <small>{t("schedule.nextChangeLabel")}</small>
        <b class="big num">{nextChange ?? "—"}</b>
        <p>{nextChange ? t("schedule.nextChange", { time: nextChange }) : !enabled ? t("schedule.badgeOff") : t("schedule.nextChangeNone")}</p>
      </section>
    </div>

    <form id="schedule-form" class="sched" onsubmit={save}>
      <div class="rowhead">
        <div class="grow">
          <b>{t("set.schedule")}</b>
          <small>{t("set.scheduleWindowHint")}</small>
        </div>
        <button type="button" class="sw" class:on={enabled} role="switch" aria-checked={enabled} aria-label={t("schedule.use")} onclick={() => (enabled = !enabled)}></button>
      </div>

      <div class="row2">
        <label>
          <span>{t("schedule.from")}</span>
          <input type="time" bind:value={from} required />
        </label>
        <span class="dash">–</span>
        <label>
          <span>{t("schedule.to")}</span>
          <input type="time" bind:value={to} required />
        </label>
        <span class="grow"></span>
        <span class="daytag"><Icon name="calendar" size={13} />{t("schedule.everyDay")}</span>
      </div>
      {#if blocked}<p class="samewarn"><Icon name="alert" size={14} />{t("schedule.sameTime")}</p>{/if}

      <div class="tlwrap" class:off={!enabled}>
        <div class="tlhead">
          <b>{t("schedule.timeline")}</b>
          <span class="faint small num">{from} – {to}</span>
        </div>
        <div class="timeline" role="img" aria-label={`${from} – ${to}`}>
          {#each hours as h (h)}
            <span class="tcell" class:on={inAt(h * 60) || inAt(h * 60 + 30) || inAt(h * 60 + 59)} class:cur={h === now.getHours()} title={String(h).padStart(2, "0") + ":00"}>
              {#if h % 3 === 0}<i>{String(h).padStart(2, "0")}</i>{/if}
            </span>
          {/each}
        </div>
        <div class="tllegend"><span><i class="lg on"></i>{t("schedule.inWindow")}</span><span><i class="lg"></i>{t("schedule.outWindow")}</span></div>
      </div>

      {#if dirty}
        <div class="actions">
          <span class="muted small grow">{t("set.unsaved")}</span>
          <button type="button" class="ghost" onclick={load}>{t("set.discard")}</button>
          <button class="primary" type="submit" disabled={saving || blocked}><Icon name="check" size={15} />{saving ? t("set.saving") : t("set.save")}</button>
        </div>
      {/if}
    </form>
  {/if}
</div>

<style>
  .emptybox { display: flex; align-items: center; gap: 8px; justify-content: space-between; }
  .sum { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
  .scard { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 11px 13px; min-width: 0; }
  .scard small { display: block; font-size: 9.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--faint); margin-bottom: 5px; }
  .scard b { display: block; font-size: 15px; font-weight: 650; line-height: 1.25; }
  .scard b.big { font-size: 19px; font-variant-numeric: tabular-nums; }
  .scard p { margin: 5px 0 0; font-size: 11px; color: var(--muted); line-height: 1.4; }
  .statusline { display: flex; align-items: center; gap: 7px; }
  .statusline b { font-size: 14px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
  .dot.on { background: var(--green); box-shadow: 0 0 0 3px rgba(61, 220, 151, .16); }
  .dot.off { background: var(--red); }
  .dot.idle { background: var(--faint); }
  .sched { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px; }
  .rowhead { display: flex; align-items: center; gap: 14px; padding-bottom: 12px; border-bottom: 1px solid var(--line); }
  .rowhead b { display: block; font-weight: 600; font-size: 13px; }
  .rowhead small { display: block; color: var(--faint); font-size: 11.5px; margin-top: 2px; line-height: 1.45; max-width: 70ch; }
  .row2 { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; padding: 14px 0; border-bottom: 1px solid var(--line); }
  .row2 label { display: flex; flex-direction: column; gap: 4px; font-size: 11px; color: var(--faint); font-weight: 600; }
  .row2 input[type="time"] { font-size: 15px; font-variant-numeric: tabular-nums; padding: 7px 10px; color: var(--text); }
  .row2 .dash { color: var(--faint); padding-bottom: 8px; font-size: 16px; }
  .daytag { display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; color: var(--muted); border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; background: var(--panel-2); }
  .tlwrap { padding-top: 14px; }
  .tlhead { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 8px; }
  .tlhead b { font-size: 12px; font-weight: 600; }
  .timeline { display: grid; grid-template-columns: repeat(24, minmax(0, 1fr)); gap: 2px; }
  .tcell { position: relative; height: 34px; border-radius: 4px; background: var(--panel-2); border: 1px solid var(--line); display: flex; align-items: flex-end; justify-content: center; }
  .tcell.on { background: var(--accent-soft); border-color: var(--accent-line); }
  .tcell.cur { box-shadow: inset 0 0 0 1px var(--accent); }
  .tcell.cur::before { content: ""; position: absolute; top: 4px; left: 50%; width: 2px; height: 10px; margin-left: -1px; border-radius: 2px; background: var(--accent); }
  .tcell i { font-style: normal; font-size: 8.5px; color: var(--faint); padding-bottom: 2px; font-variant-numeric: tabular-nums; }
  .tcell.on i { color: var(--accent); font-weight: 600; }
  .tllegend { display: flex; gap: 16px; margin-top: 8px; font-size: 10.5px; color: var(--faint); }
  .tllegend span { display: inline-flex; align-items: center; gap: 5px; }
  .lg { width: 10px; height: 10px; border-radius: 3px; background: var(--panel-2); border: 1px solid var(--line); display: inline-block; }
  .lg.on { background: var(--accent-soft); border-color: var(--accent-line); }
  .samewarn { display: flex; align-items: center; gap: 7px; margin: 10px 0 0; padding: 7px 10px; border-radius: 7px; background: var(--warn-bg); border: 1px solid var(--warn-line); color: var(--warn-text); font-size: 11.5px; line-height: 1.4; }
  .tlwrap.off .timeline { opacity: .55; }
  .actions { display: flex; align-items: center; gap: 8px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line); }
  @media (max-width: 900px) { .sum { grid-template-columns: 1fr; } }
</style>
