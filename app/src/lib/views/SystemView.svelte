<script lang="ts">
  import { onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { writeText as copyToClipboard } from "@tauri-apps/plugin-clipboard-manager";
  import { app, confirmDialog, toast } from "../store.svelte";
  import { get, ping, post } from "../api";
  import { gb } from "../format";
  import { checkUpdates, loadVersion, openUpdateDialog, updates } from "../updates.svelte";
  import { i18n, t } from "../i18n.svelte";
  import { pickLocalizedNotes, renderMarkdown } from "../markdown";
  import Icon from "../Icon.svelte";

  type Line = { t: string; level: "info" | "warn" | "error"; text: string };
  type LogPayload = { lines: Line[]; errors?: number; warnings?: number };
  let lines = $state<Line[]>([]);
  let totalErr = $state<number | null>(null);
  let totalWarn = $state<number | null>(null);
  let level = $state<"all" | "warn" | "error">((localStorage.getItem("sr_log_level") as "all" | "warn" | "error") ?? "all");
  $effect(() => localStorage.setItem("sr_log_level", level));
  const shown = $derived(level === "all" ? lines : level === "error" ? lines.filter((l) => l.level === "error") : lines.filter((l) => l.level !== "info"));
  const MAX_RENDERED = 1500;
  const visible = $derived(shown.slice(0, MAX_RENDERED));
  const nWarn = $derived(totalWarn ?? lines.filter((l) => l.level === "warn").length);
  const nErr = $derived(totalErr ?? lines.filter((l) => l.level === "error").length);
  const updNotes = $derived(pickLocalizedNotes(updates.available?.notes ?? "", i18n.lang));
  const e = $derived(app.engine!);
  let restarting = $state(false);
  let exporting = $state(false);
  const clockTime = (ts: number) =>
    new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  async function exportDiagnostics() {
    if (exporting) return;
    exporting = true;
    try {
      const res = await post<{ ok: boolean; msg?: string }>("/api/diagnostics", { app_version: updates.current || "" })
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      if (res.msg) toast(res.msg, res.ok ? "ok" : "warn", 8000);
    } finally {
      exporting = false;
    }
  }

  let lastLogSig = "";
  async function load() {
    try {
      const res = await get<LogPayload>("/api/log?limit=10000");
      const first = res.lines[0], last = res.lines[res.lines.length - 1];
      const sig = `${res.lines.length}|${first?.t ?? ""}|${first?.text ?? ""}|${last?.t ?? ""}|${last?.text ?? ""}`;
      if (sig !== lastLogSig) {
        lastLogSig = sig;
        lines = res.lines;
      }
      totalErr = res.errors ?? null;
      totalWarn = res.warnings ?? null;
    } catch {}
  }
  onMount(() => {
    load();
    loadVersion();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  });

  async function restart() {
    if (restarting) return;
    const n = e.recording.active_count;
    const ok = await confirmDialog(t("system.restartTitle"), n ? t("system.restartTextActive", { n }) : t("system.restartTextIdle"), { ok: t("system.restartOk"), danger: n > 0 });
    if (!ok) return;
    restarting = true;
    try {
      await invoke("restart_engine");
      let up = false;
      for (let i = 0; i < 40; i++) {
        if (await ping()) { up = true; break; }
        await new Promise((r) => setTimeout(r, 250));
      }
      if (up) toast(t("system.restartDone"));
      else toast(t("system.restartError", { error: app.engineError ?? t("shell.engineConnecting") }), "warn");
    } catch (err) {
      toast(t("system.restartError", { error: String(err) }), "warn");
    } finally {
      restarting = false;
    }
  }
  const lvIcon = { info: "log", warn: "alert", error: "close" };

  async function copyLog() {
    // Copies the full engine buffer in chronological order and only for the
    // currently selected tab (All / Warnings and errors / Errors).
    let all = lines;
    try {
      all = (await get<LogPayload>("/api/log?limit=10000")).lines;
    } catch {}
    const filtered =
      level === "all"
        ? all
        : level === "error"
          ? all.filter((l) => l.level === "error")
          : all.filter((l) => l.level !== "info");
    const text = [...filtered].reverse().map((l) => `${l.t} [${l.level}] ${l.text}`).join("\n");
    const doneKey =
      level === "all"
        ? "system.copyLogDoneAll"
        : level === "error"
          ? "system.copyLogDoneError"
          : "system.copyLogDoneWarn";
    try {
      await copyToClipboard(text);
      toast(t(doneKey));
    } catch {
      try {
        await navigator.clipboard.writeText(text);
        toast(t(doneKey));
      } catch {
        toast(t("system.copyLogError"), "warn");
      }
    }
  }
</script>

<div class="page">
  <div class="ph"><h1>{t("system.title")}</h1><span class="sub">{t("system.sub")}</span></div>

  <div class="cards">
    <section class="card">
      <h3><Icon name="system" size={15} />{t("system.engine")}</h3>
      <dl class="kv">
        <dt>{t("system.state")}</dt><dd class:ok={app.connected}>{app.connected ? t("system.connected") : t("system.disconnected")}</dd>
        <dt>{t("system.watching")}</dt><dd>{!e.recording.enabled ? t("system.watchingOff") : e.recording.paused_until ? t("system.watchingPaused", { time: clockTime(e.recording.paused_until) }) : t("system.watchingOn")}</dd>
        <dt>{t("system.recording")}</dt><dd class="num">{e.recording.active_count}{e.recording.limit ? ` · ${t("system.recordingMax", { n: e.recording.active_count, limit: e.recording.limit })}` : ""}</dd>
        <dt>{t("system.renderQueue")}</dt><dd class="num">{e.render.queue_count}</dd>
      </dl>
      <div class="btns">
        <button class="sm" onclick={restart} disabled={restarting}><Icon name="refresh" size={14} />{restarting ? t("system.restarting") : t("system.restartEngine")}</button>
        <button class="sm" onclick={exportDiagnostics} disabled={exporting} title={t("system.diagHint")}><Icon name="download" size={14} />{exporting ? t("system.diagExporting") : t("system.diagExport")}</button>
      </div>
      {#if app.dataDir}<div class="faint small data" title={t("set.dataDir")}>{t("system.data")} <span class="mono">{app.dataDir}</span></div>{/if}
    </section>

    <section class="card">
      <h3><Icon name="download" size={15} />{t("upd.title")}</h3>
      <dl class="kv">
        <dt>{t("upd.installed")}</dt><dd>{updates.current || "—"}</dd>
        {#if updates.available}
          <dt>{t("upd.available")}</dt><dd class="ok">{updates.available.version}</dd>
        {:else if updates.checked && !updates.error}
          <dt>{t("upd.status")}</dt><dd>{t("upd.upToDate")}</dd>
        {/if}
      </dl>
      {#if updNotes}
        <div class="notes">{@html renderMarkdown(updNotes)}</div>
      {/if}
      {#if updates.installing}
        <div class="prog"><span style:width="{updates.progress < 0 ? 15 : updates.progress}%"></span></div>
        <div class="faint small">
          {updates.progress < 0 ? t("upd.downloading") : t("upd.downloadingPct", { pct: updates.progress })} {t("upd.restartNote")}
        </div>
      {:else}
        <div class="btns">
          <button class="sm" onclick={() => checkUpdates(true)} disabled={updates.checking}>
            <Icon name="refresh" size={14} />{updates.checking ? t("upd.searching") : t("upd.check")}
          </button>
          {#if updates.available}
            <button class="sm primary" onclick={openUpdateDialog}>
              <Icon name="download" size={14} />{t("upd.updateTo", { version: updates.available.version })}
            </button>
          {/if}
        </div>
      {/if}
      {#if updates.error}<div class="warn small">{updates.error}</div>{/if}
    </section>

    <section class="card">
      <h3><Icon name="disk" size={15} />{t("system.disks")}</h3>
      {#each e.disks as d (d.drive)}
        <div class="disk {d.level}">
          <span class="dl"><b>{d.drive}</b> {d.label}</span>
          <span class="num">{t("system.free", { size: gb(d.free_gb) })}</span>
          <span class="st">{d.level === "low" ? t("system.diskLow") : d.level === "warn" ? t("system.diskWarn") : t("system.diskGood")}</span>
        </div>
      {:else}
        <div class="muted">{t("system.noDisks")}</div>
      {/each}
      {#if e.recording.disk_warning}<div class="warn small">{e.recording.disk_warning}</div>{/if}
    </section>
  </div>

  <div class="ph loghead">
    <h2>{t("system.log")}</h2>
    <div class="r">
      <div class="seg">
        <button class:on={level === "all"} onclick={() => (level = "all")}>{t("system.logAll")}</button>
        <button class:on={level === "warn"} onclick={() => (level = "warn")}>{t("system.logWarn", { n: nWarn + nErr })}</button>
        <button class:on={level === "error"} onclick={() => (level = "error")}>{t("system.logError", { n: nErr })}</button>
      </div>
      <button class="ghost sm" onclick={copyLog} title={t("system.copyLog")}>{t("system.copyLog")}</button>
    </div>
  </div>
  {#if shown.length > MAX_RENDERED}
    <div class="trunc">{t("system.logTruncated", { n: MAX_RENDERED, total: shown.length })}</div>
  {/if}
  <div class="log">
    {#each visible as l, i (i)}
      <div class="line {l.level}"><span class="t num">{l.t}</span><span class="lv"><Icon name={lvIcon[l.level]} size={13} />{t("system.level" + l.level.charAt(0).toUpperCase() + l.level.slice(1))}</span><span class="tx">{l.text}</span></div>
    {:else}
      <div class="empty">{t("system.logEmpty")}</div>
    {/each}
  </div>
</div>

<style>
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; margin-bottom: 8px; }
  .card h3 { margin: 0 0 12px; font-size: 13px; font-weight: 600; color: var(--muted); display: flex; align-items: center; gap: 8px; }
  .kv { display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; font-size: 13.5px; margin: 0; }
  .kv dt { color: var(--faint); } .kv dd { margin: 0; text-align: right; }
  .kv dd.ok { color: var(--green); }
  .btns { margin-top: 14px; display: flex; gap: 6px; flex-wrap: wrap; }
  .data { margin-top: 10px; word-break: break-all; }
  .notes { margin-top: 10px; font-size: 12.5px; color: var(--muted); max-height: 120px; overflow: auto; }
  .notes :global(h1), .notes :global(h2), .notes :global(h3), .notes :global(h4) { font-size: 12.5px; margin: 10px 0 5px; font-weight: 650; color: var(--text); }
  .notes :global(:first-child) { margin-top: 0; }
  .notes :global(p) { margin: 0 0 7px; }
  .notes :global(ul), .notes :global(ol) { margin: 0 0 7px; padding-left: 18px; }
  .notes :global(li) { margin: 0 0 4px; }
  .notes :global(strong) { color: var(--text); }
  .notes :global(code) { font-family: "Cascadia Mono", Consolas, monospace; font-size: 11.5px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 4px; padding: 0 4px; }
  .notes :global(a) { color: var(--accent); }
  .notes :global(a.issue) { display: inline-block; font-size: 11px; border: 1px solid var(--accent-line); border-radius: 99px; padding: 0 6px; text-decoration: none; }
  .prog { margin-top: 14px; height: 6px; border-radius: 9px; background: var(--bar-bg); overflow: hidden; }
  .prog span { display: block; height: 100%; background: var(--accent); transition: width .3s; }
  .disk { display: grid; grid-template-columns: 1fr auto auto; gap: 12px; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 13.5px; }
  .disk:last-of-type { border-bottom: 0; }
  .disk .dl { color: var(--muted); } .disk .dl b { color: var(--text); }
  .disk .st { font-size: 12px; font-weight: 600; color: var(--green); }
  .disk.warn .st { color: var(--amber); }
  .disk.low .st { color: var(--danger-text); }
  .warn { color: var(--amber); margin-top: 8px; }
  .loghead { margin: 26px 0 10px; }
  .loghead h2 { margin: 0; }
  .trunc { margin: 0 0 8px; font-size: 12px; color: var(--muted); }
  .log { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 6px 0; font-size: 13px; }
  .line { display: grid; grid-template-columns: 76px 74px 1fr; gap: 10px; padding: 5px 14px; border-bottom: 1px solid var(--line); }
  .line:last-child { border-bottom: 0; }
  .t { color: var(--faint); }
  .lv { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 600; color: var(--faint); }
  .warn .lv, .line.warn .lv { color: var(--amber); }
  .line.error .lv { color: var(--danger-text); }
  .line.error .tx { color: var(--danger-text); }
  .tx { white-space: pre-wrap; word-break: break-word; color: var(--text); }
</style>
