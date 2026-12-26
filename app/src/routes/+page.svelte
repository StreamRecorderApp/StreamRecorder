<script lang="ts">
  import { onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { listen } from "@tauri-apps/api/event";
  import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification";
  import { app, confirmDialog, go, report, toast, type Section } from "$lib/store.svelte";
  import { loadEngineInfo, ping, post, subscribe, get } from "$lib/api";
  import { checkUpdates, loadVersion, openUpdateDialog, shouldAutoOpenUpdateDialog, updates } from "$lib/updates.svelte";
  import { t, initLang } from "$lib/i18n.svelte";
  import { gb } from "$lib/format";
  import Icon from "$lib/Icon.svelte";
  import Dialogs from "$lib/Dialogs.svelte";
  import Palette from "$lib/Palette.svelte";
  import Player from "$lib/Player.svelte";
  import LiveView from "$lib/views/LiveView.svelte";
  import RenderView from "$lib/views/RenderView.svelte";
  import LibraryView from "$lib/views/LibraryView.svelte";
  import StatsView from "$lib/views/StatsView.svelte";
  import SystemView from "$lib/views/SystemView.svelte";
  import SettingsView from "$lib/views/SettingsView.svelte";
  import ModelView from "$lib/views/ModelView.svelte";

  const top = $derived<{ id: Section; label: string; icon: string }[]>([
    { id: "live", label: t("nav.live"), icon: "rec" },
    { id: "library", label: t("nav.library"), icon: "library" },
    { id: "render", label: t("nav.render"), icon: "render" },
    { id: "stats", label: t("nav.stats"), icon: "chart" },
  ]);
  const bottom = $derived<{ id: Section; label: string; icon: string }[]>([
    { id: "system", label: t("nav.system"), icon: "system" },
    { id: "settings", label: t("nav.settings"), icon: "settings" },
  ]);

  const e = $derived(app.engine);
  const working = $derived(e?.render.items.find((i) => i.is_working) ?? null);
  const rail = $derived(!!app.player);
  const current = $derived(app.section === "model" ? app.back : app.section);

  let booting = $state(true);

  /** El lanzador manda códigos («engine.exit|1|texto»): aquí se traducen. */
  function engineErrorText(msg: string): string {
    const [code, a, ...rest] = msg.split("|");
    if (!code.startsWith("engine.")) return msg;
    // El detalle puede traer «|» (líneas de consola unidas): se vuelve a juntar.
    const detail = rest.join("|");
    const b = detail ? t("engine.says", { detail }) : "";
    return t(code, { a: a ?? "", b });
  }

  // Estado en la bandeja del sistema: vigilando o grabando N
  $effect(() => {
    const st = app.engine;
    if (!st) return;
    const rec = st.recording.active_count ?? 0;
    const text = !st.recording.enabled
      ? t("shell.trayStopped")
      : rec
        ? t("shell.trayRecording", { n: rec })
        : t("shell.trayWatching");
    invoke("set_tray_status", { text }).catch(() => {});
  });

  async function notify(title: string, body: string) {
    try {
      let granted = await isPermissionGranted();
      if (!granted) granted = (await requestPermission()) === "granted";
      if (granted) sendNotification({ title, body });
    } catch {
      /* sin permisos de avisos: se ignora */
    }
  }

  async function waitEngine() {
    booting = true;
    for (let i = 0; i < 120; i++) {
      const info = await loadEngineInfo().catch(() => null);
      if (info) {
        app.dataDir = info.data_dir;
        app.engineError = info.error;
        if (info.error) break;
      }
      if (await ping()) {
        app.engineError = null;
        break;
      }
      await new Promise((r) => setTimeout(r, 500));
    }
    booting = false;
  }

  async function retryEngine() {
    app.engineError = null;
    await invoke("restart_engine");
    await waitEngine();
  }

  async function toggleRecording(ask = true) {
    if (!e) return;
    if (e.recording.enabled && ask) {
      const n = e.recording.active_count;
      const ok = await confirmDialog(
        t("shell.stopWatchingTitle"),
        n ? t("shell.stopWatchingText", { n }) : t("shell.stopWatchingIdle"),
        { ok: t("shell.stopWatchingOk"), danger: true },
      );
      if (!ok) return;
    }
    report(await post("/api/recording", { action: e.recording.enabled ? "stop" : "start" }));
  }

  function onKey(ev: KeyboardEvent) {
    if (ev.ctrlKey && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      app.palette = !app.palette;
    }
  }

  onMount(() => {
    let unsub: (() => void) | null = null;
    const unlisten: Promise<() => void>[] = [];
    (async () => {
      await waitEngine();
      initLang();
      // Aviso de versión nueva (en segundo plano, sin molestar si no hay red)
      loadVersion();
      checkUpdates(false).then((found) => {
        if (found && updates.available && shouldAutoOpenUpdateDialog()) openUpdateDialog();
      });
      // La X minimiza a la bandeja según el ajuste
      try {
        const s = await get<{ settings: Record<string, unknown> }>("/api/settings");
        await invoke("set_close_to_tray", { enabled: s.settings.close_to_tray !== false });
      } catch {}
      unsub = subscribe({
        onState: (s) => (app.engine = s),
        onConnection: (c) => (app.connected = c),
        onNotify: (n) => {
          toast(`${n.title}: ${n.message}`, "ok", 7000, n.target ?? null);
          notify(n.title, n.message);
        },
      });
    })();
    unlisten.push(listen("tray-toggle-recording", () => toggleRecording(false)));
    unlisten.push(listen<string | null>("engine-status", (ev) => (app.engineError = ev.payload)));
    return () => {
      unsub?.();
      unlisten.forEach((p) => p.then((f) => f()));
    };
  });
</script>

<svelte:window onkeydown={onKey} />

<div class="app" class:rail>
  <aside class="side">
    <div class="brand"><span class="logo"><span class="logo-dot"></span></span><span class="lbl">StreamRecorder</span></div>
    <button class="find" title={t("nav.searchTitle")} onclick={() => (app.palette = true)}>
      <Icon name="search" size={15} /><span class="lbl grow">{t("nav.search")}</span><kbd class="lbl">Ctrl K</kbd>
    </button>

    {#each top as s (s.id)}
      <button class="nav" class:on={current === s.id && !app.player} class:here={current === s.id && !!app.player} title={s.label} onclick={() => go(s.id)}>
        <Icon name={s.icon} />
        <span class="lbl grow">{s.label}</span>
        {#if s.id === "live" && e?.recording.active_count}
          <em class="b live lbl">{e.recording.active_count}</em>
        {:else if s.id === "render" && working}
          <em class="mini lbl" title="{working.pct != null ? Math.round(working.pct) + ' %' : working.label}"><i style:width="{working.pct ?? 30}%"></i></em>
        {:else if s.id === "render" && e?.render.queue_count}
          <em class="b lbl">{e.render.queue_count}</em>
        {/if}
      </button>
    {/each}

    <div class="grow"></div>

    {#each bottom as s (s.id)}
      <button class="nav" class:on={current === s.id && !app.player} title={s.label} onclick={() => go(s.id)}>
        <Icon name={s.icon} />
        <span class="lbl grow">{s.label}</span>
        {#if s.id === "system" && updates.available}
          <span class="upd-dot" title={t("upd.availableBadge", { version: updates.available.version })} aria-label={t("upd.availableBadge", { version: updates.available.version })}></span>
        {/if}
        {#if s.id === "system" && e?.log_errors}<em class="b err lbl">{e.log_errors}</em>{/if}
      </button>
    {/each}

    <div class="sep"></div>
    {#if e}
      <button class="watch" class:on={e.recording.enabled} onclick={() => toggleRecording()}
        title={e.recording.enabled ? t("nav.watchTitleOn") : t("nav.watchTitleOff")}>
        <span class="d"></span>
        <span class="lbl grow">{e.recording.enabled ? t("nav.watching") : t("nav.watchStopped")}</span>
        {#if e.recording.enabled}<small class="lbl">{e.recording.total_models}</small>{/if}
      </button>
    {/if}
  </aside>

  <main class:full={!!app.player || app.section === "live"}>
    {#if app.engineError}
      <div class="blocker">
        <div class="card blocker-card">
          <h2><Icon name="alert" /> {t("shell.engineUnavailable")}</h2>
          <p class="muted">{engineErrorText(app.engineError)}</p>
          <button class="primary" onclick={retryEngine}><Icon name="refresh" />{t("shell.retry")}</button>
        </div>
      </div>
    {:else if !app.engine}
      <div class="blocker"><div class="spinner"></div><span class="muted">{booting ? t("shell.startingEngine") : t("shell.connecting")}</span></div>
    {:else if app.player}
      <Player />
    {:else if app.section === "live"}<LiveView />
    {:else if app.section === "library"}<LibraryView />
    {:else if app.section === "render"}<RenderView />
    {:else if app.section === "stats"}<StatsView />
    {:else if app.section === "system"}<SystemView />
    {:else if app.section === "model"}<ModelView />
    {:else}<SettingsView />{/if}
  </main>

  <footer class="status">
    {#if e}
      <span class="s"><span class="d" class:rec={e.recording.active_count > 0}></span>{t("shell.recording", { n: e.recording.active_count })}{e.recording.waiting ? ` · ${t("shell.waiting", { n: e.recording.waiting })}` : ""}</span>
      {#if e.recording.focus?.length}<span class="s focus"><Icon name="target" size={13} />{t("shell.focusMode")}</span>{/if}
      {#if working}
        <span class="s">Render {working.pct != null ? Math.round(working.pct) + " %" : working.label}{e.render.queue_count > 1 ? ` · ${t("shell.queueOne", { n: e.render.queue_count - 1 })}` : ""}</span>
      {:else if e.render.queue_count}
        <span class="s">{t("shell.queue", { n: e.render.queue_count })}</span>
      {/if}
      {#each e.disks as d (d.drive)}
        <span class="s disk {d.level}" title={d.label}><Icon name="disk" size={13} />{t("shell.free", { drive: d.drive, size: gb(d.free_gb) })}</span>
      {/each}
      {#if e.recording.disk_warning}<span class="s warn"><Icon name="alert" size={13} />{e.recording.disk_warning}</span>{/if}
    {/if}
    <span class="s r"><span class="d" class:ok={app.connected}></span>{app.connected ? t("shell.engineConnected") : t("shell.engineConnecting")}</span>
  </footer>
</div>

<Palette />
<Dialogs />

<style>
  .app { display: grid; grid-template-columns: 220px minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) 28px; height: 100vh; }
  .app.rail { grid-template-columns: 64px minmax(0, 1fr); }
  .side { background: var(--side); border-right: 1px solid var(--border); display: flex; flex-direction: column; padding: 12px 10px; gap: 2px; min-height: 0; overflow: hidden; }
  .brand { display: flex; align-items: center; gap: 10px; padding: 4px 8px 14px; font-weight: 650; font-size: 15px; white-space: nowrap; }
  .logo { width: 26px; height: 26px; border-radius: 8px; background: #1d222b; display: grid; place-items: center; flex-shrink: 0; }
  .logo-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--live); box-shadow: 0 0 0 2.5px #fff; }
  .find { display: flex; justify-content: flex-start; gap: 8px; padding: 7px 10px; border-radius: 8px; background: transparent; border: 1px solid var(--border); color: var(--faint); margin-bottom: 12px; font-weight: 500; }
  .find:hover { border-color: #353c48; color: var(--muted); background: transparent; }
  .find .grow { text-align: left; }
  kbd { font: 500 11px "IBM Plex Sans", sans-serif; color: var(--muted); background: var(--hover); border: 1px solid #323844; border-bottom-width: 2px; border-radius: 4px; padding: 0 5px; }
  .nav { display: flex; justify-content: flex-start; gap: 11px; padding: 8px 10px; border-radius: 8px; background: transparent; border: 0; color: var(--muted); font-weight: 500; text-align: left; position: relative; }
  .nav:hover { background: var(--panel); color: var(--text); }
  .nav.on { background: var(--panel-2); color: var(--text); }
  .nav.on :global(svg), .nav.here :global(svg) { color: var(--accent); }
  .b { font-style: normal; font-size: 11.5px; font-weight: 700; padding: 0 7px; border-radius: 99px; background: #2b313c; color: #d6dbe3; }
  .b.live { background: var(--live-bg); color: #fff; }
  .b.err { background: #6f2430; color: #ffd5da; }
  .upd-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 3px rgba(123, 155, 255, .18); flex-shrink: 0; }
  .mini { width: 38px; height: 4px; border-radius: 9px; background: #2b313c; overflow: hidden; }
  .mini i { display: block; height: 100%; background: var(--accent); transition: width .6s; }
  .sep { height: 1px; background: var(--border); margin: 10px 6px; }
  .watch { display: flex; justify-content: flex-start; text-align: left; gap: 10px; padding: 9px 12px; border-radius: 9px; border: 1px solid var(--border); background: var(--panel); color: var(--muted); font-weight: 600; }
  .watch .d { width: 9px; height: 9px; border-radius: 50%; background: var(--faint); flex-shrink: 0; }
  .watch .grow { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .watch small { font-weight: 500; font-size: 12px; color: var(--faint); }
  .watch.on { border-color: rgba(255, 90, 105, .4); background: rgba(255, 90, 105, .1); color: #ffd0d5; }
  .watch.on:hover { background: rgba(255, 90, 105, .16); }
  .watch.on .d { background: var(--live); animation: pulse 1.8s infinite; }
  .watch.on small { color: #f3a8b1; }
  @keyframes pulse { 50% { box-shadow: 0 0 0 5px rgba(255, 90, 105, .16); } }
  .rail .lbl { display: none; }
  .rail .nav, .rail .find, .rail .watch { justify-content: center; padding-left: 0; padding-right: 0; }
  .rail .brand { justify-content: center; padding: 4px 0 14px; }
  .rail .watch { background: transparent; border-color: transparent; }

  main { overflow: auto; min-width: 0; min-height: 0; position: relative; }
  main.full { overflow: hidden; }
  .blocker { height: 100%; display: flex; flex-direction: column; gap: 14px; align-items: center; justify-content: center; }
  .blocker-card { max-width: 520px; text-align: center; }
  .blocker-card h2 { display: flex; gap: 8px; justify-content: center; align-items: center; color: #ffb3bb; }
  .spinner { width: 34px; height: 34px; border-radius: 50%; border: 3px solid var(--border); border-top-color: var(--accent); animation: spin .9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }

  .status { grid-column: 1 / -1; display: flex; align-items: center; gap: 18px; padding: 0 12px; border-top: 1px solid var(--border); background: var(--side); font-size: 12px; color: var(--muted); min-width: 0; overflow: hidden; }
  .status .s { display: flex; align-items: center; gap: 6px; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .status .d { width: 7px; height: 7px; border-radius: 50%; background: var(--faint); }
  .status .d.rec { background: var(--live); }
  .status .d.ok { background: var(--green); }
  .status .focus { color: #a9bcff; }
  .status .disk.warn, .status .warn { color: var(--amber); }
  .status .disk.low { color: #ffb3bb; }
  .status .r { margin-left: auto; }
</style>
