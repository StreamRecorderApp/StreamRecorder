<script lang="ts">
  import { onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { listen } from "@tauri-apps/api/event";
  import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification";
  import { app, confirmDialog, go, report, toast, type Section } from "$lib/store.svelte";
  import { loadEngineInfo, ping, post, subscribe, get } from "$lib/api";
  import { checkUpdates, loadVersion, openUpdateDialog, shouldAutoOpenUpdateDialog, updates } from "$lib/updates.svelte";
  import { t, initLang } from "$lib/i18n.svelte";
  import { ui, setTheme, setCorner, type Corner } from "$lib/theme.svelte";
  import { gb } from "$lib/format";
  import Icon from "$lib/Icon.svelte";
  import Dialogs from "$lib/Dialogs.svelte";
  import Palette from "$lib/Palette.svelte";
  import Player from "$lib/Player.svelte";
  import OverviewView from "$lib/views/OverviewView.svelte";
  import LiveView from "$lib/views/LiveView.svelte";
  import ViewerView from "$lib/views/ViewerView.svelte";
  import ModelsView from "$lib/views/ModelsView.svelte";
  import ActivityView from "$lib/views/ActivityView.svelte";
  import ScheduleView from "$lib/views/ScheduleView.svelte";
  import RenderView from "$lib/views/RenderView.svelte";
  import LibraryView from "$lib/views/LibraryView.svelte";
  import StatsView from "$lib/views/StatsView.svelte";
  import SystemView from "$lib/views/SystemView.svelte";
  import SettingsView from "$lib/views/SettingsView.svelte";
  import ModelView from "$lib/views/ModelView.svelte";

  const workspace = $derived<{ id: Section; label: string; icon: string }[]>([
    { id: "overview", label: t("nav.overview"), icon: "home" },
    { id: "live", label: t("nav.live"), icon: "rec" },
    { id: "viewer", label: t("nav.viewer"), icon: "eye" },
    { id: "models", label: t("nav.models"), icon: "users" },
    { id: "library", label: t("nav.library"), icon: "library" },
  ]);
  const production = $derived<{ id: Section; label: string; icon: string }[]>([
    { id: "render", label: t("nav.render"), icon: "render" },
    { id: "activity", label: t("nav.activity"), icon: "activity" },
    { id: "schedule", label: t("nav.schedule"), icon: "calendar" },
    { id: "stats", label: t("nav.stats"), icon: "chart" },
  ]);
  const bottom = $derived<{ id: Section; label: string; icon: string }[]>([
    { id: "system", label: t("nav.system"), icon: "system" },
    { id: "settings", label: t("nav.settings"), icon: "settings" },
  ]);
  const corners = $derived<{ id: Corner; label: string }[]>([
    { id: "tl", label: t("set.cornerTL") },
    { id: "tr", label: t("set.cornerTR") },
    { id: "bl", label: t("set.cornerBL") },
    { id: "br", label: t("set.cornerBR") },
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
      : st.recording.paused_until
        ? t("shell.trayPaused")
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
    try {
      await invoke("restart_engine");
      await waitEngine();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err ?? "");
      app.engineError = msg || t("common.engineDown");
    }
  }

  const pauseClock = (ts: number) =>
    new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  async function toggleRecording(ask = true) {
    if (!e) return;
    if (e.recording.enabled && e.recording.paused_until) {
      report(await post("/api/recording", { action: "resume" })
        .catch(() => ({ ok: false, msg: t("common.engineDown") })));
      return;
    }
    if (e.recording.enabled && ask) {
      const n = e.recording.active_count;
      const ok = await confirmDialog(
        t("shell.stopWatchingTitle"),
        n ? t("shell.stopWatchingText", { n }) : t("shell.stopWatchingIdle"),
        { ok: t("shell.stopWatchingOk"), danger: true },
      );
      if (!ok) return;
    }
    report(await post("/api/recording", { action: e.recording.enabled ? "stop" : "start" })
      .catch(() => ({ ok: false, msg: t("common.engineDown") })));
  }

  const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad|iPod/.test(navigator.platform);
  const shortcut = isMac ? "⌘K" : "Ctrl K";

  function onKey(ev: KeyboardEvent) {
    if (app.confirm || (updates.dialog && updates.available)) return;
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.shiftKey && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      app.palette = !app.palette;
    }
  }

  onMount(() => {
    let unsub: (() => void) | null = null;
    let wasConnected = false;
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
        onConnection: (c) => {
          // Al reconectar (o tras reiniciar/actualizar el motor) hay que volver a fijar el
          // idioma: el motor arranca con el guardado y sin esto podía quedarse en castellano.
          if (c && !wasConnected) initLang();
          wasConnected = c;
          app.connected = c;
        },
        onNotify: (n) => {
          toast(`${n.title}: ${n.message}`, "ok", 7000, n.target ?? null);
          notify(n.title, n.message);
        },
      });
    })();
    unlisten.push(listen("tray-toggle-recording", () => toggleRecording(false)));
    unlisten.push(listen<string | null>("engine-status", (ev) => {
      app.engineError = ev.payload;
      if (!ev.payload) initLang();
    }));
    return () => {
      unsub?.();
      unlisten.forEach((p) => p.then((f) => f()));
    };
  });
</script>

<svelte:window onkeydown={onKey} onclick={() => (ui.bellOpen = false)} />

<div class="app" class:rail class:horiz={ui.nav === "horizontal"}>
  <header class="appbar">
    <div class="brand" title="StreamRecorder">
      <img src="/logo.png" alt="" />
      <span class="lbl">StreamRecorder</span>
    </div>
    <button class="gsearch" title={t("nav.searchTitle")} onclick={() => (app.palette = true)}>
      <Icon name="search" size={14} /><span class="grow">{t("nav.search")}</span><kbd>{shortcut}</kbd>
    </button>
    <div class="grow"></div>

    {#if e}
      <button class="watchpill" class:off={!e.recording.enabled} class:paused={!!e.recording.paused_until} onclick={() => toggleRecording()}
        title={e.recording.enabled
          ? (e.recording.paused_until ? t("nav.watchTitlePaused", { time: pauseClock(e.recording.paused_until) }) : t("nav.watchTitleOn"))
          : t("nav.watchTitleOff")}
        aria-pressed={e.recording.enabled}>
        <span class="wd"></span>
        <span class="wl">{!e.recording.enabled ? t("nav.watchStopped") : e.recording.paused_until ? t("nav.watchPaused") : t("nav.watching")}</span>
        {#if e.recording.enabled && !e.recording.paused_until}<small>{e.recording.total_models}</small>{/if}
        <span class="tg"></span>
      </button>
    {/if}

    <div class="themes" role="group" aria-label={t("shell.themeAria")}>
      <button type="button" class:on={ui.theme === "oled"} onclick={() => setTheme("oled")} title={t("set.themeOledHint")}>
        <Icon name="oled" size={12} /><span class="tl">{t("set.themeOled")}</span>
      </button>
      <button type="button" class:on={ui.theme === "dark"} onclick={() => setTheme("dark")} title={t("set.themeDarkHint")}>
        <Icon name="moon" size={12} /><span class="tl">{t("set.themeDark")}</span>
      </button>
      <button type="button" class:on={ui.theme === "light"} onclick={() => setTheme("light")} title={t("set.themeLightHint")}>
        <Icon name="sun" size={12} /><span class="tl">{t("set.themeLight")}</span>
      </button>
    </div>

    <div class="bellwrap" role="presentation" onclick={(ev) => ev.stopPropagation()}>
      <button class="ibtn" type="button" aria-label={t("shell.notifyCorner")} aria-haspopup="menu" aria-expanded={ui.bellOpen}
        onclick={() => (ui.bellOpen = !ui.bellOpen)}>
        <Icon name="bell" size={15} />
        {#if e?.log_errors}<span class="ping"></span>{/if}
      </button>
      {#if ui.bellOpen}
        <div class="menu bellmenu" role="menu" aria-label={t("shell.notifyCorner")}>
          <div class="mhd">{t("shell.notifyCorner")}</div>
          <div class="ctg">
            {#each corners as c (c.id)}
              <button type="button" class:on={ui.corner === c.id} onclick={() => { setCorner(c.id); ui.bellOpen = false; }}>{c.label}</button>
            {/each}
          </div>
          <div class="sep"></div>
          <button type="button" class="mi" role="menuitem" onclick={() => { ui.bellOpen = false; go("settings"); }}>
            <Icon name="settings" size={14} />{t("set.appearance")}
          </button>
        </div>
      {/if}
    </div>
  </header>

  <div class="bodyrow">
    <aside class="side" aria-label={t("shell.navAria")}>
      <div class="glabel lbl">{t("nav.groupWorkspace")}</div>
      {#each workspace as s (s.id)}
        <button class="nav" class:on={current === s.id && !app.player} class:here={current === s.id && !!app.player} title={s.label} onclick={() => go(s.id)}>
          <Icon name={s.icon} size={16} />
          <span class="lbl grow">{s.label}</span>
          {#if s.id === "live" && e?.recording.active_count}
            <em class="b live lbl">{e.recording.active_count}</em>
          {:else if s.id === "viewer" && e?.recording.active_count}
            <em class="b lbl">{e.recording.active_count}</em>
          {/if}
        </button>
      {/each}

      <div class="glabel lbl">{t("nav.groupProduction")}</div>
      {#each production as s (s.id)}
        <button class="nav" class:on={current === s.id && !app.player} class:here={current === s.id && !!app.player} title={s.label} onclick={() => go(s.id)}>
          <Icon name={s.icon} size={16} />
          <span class="lbl grow">{s.label}</span>
          {#if s.id === "render" && working}
            <em class="mini lbl" title="{working.pct != null ? Math.round(working.pct) + ' %' : working.label}"><i style:width="{working.pct ?? 30}%"></i></em>
          {:else if s.id === "render" && e?.render.queue_count}
            <em class="b lbl">{e.render.queue_count}</em>
          {/if}
        </button>
      {/each}

      <div class="grow"></div>
      <div class="glabel lbl">{t("nav.groupSystem")}</div>

      {#each bottom as s (s.id)}
        <button class="nav" class:on={current === s.id && !app.player} title={s.label} onclick={() => go(s.id)}>
          <Icon name={s.icon} size={16} />
          <span class="lbl grow">{s.label}</span>
          {#if s.id === "system" && updates.available}
            <span class="upd-dot" title={t("upd.availableBadge", { version: updates.available.version })} aria-label={t("upd.availableBadge", { version: updates.available.version })}></span>
          {/if}
          {#if s.id === "system" && e?.log_errors}<em class="b err lbl">{e.log_errors}</em>{/if}
        </button>
      {/each}
    </aside>

    <main class:full={!!app.player || app.section === "live" || app.section === "viewer"}>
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
      {:else if app.section === "overview"}<OverviewView />
      {:else if app.section === "live"}<LiveView />
      {:else if app.section === "viewer"}<ViewerView />
      {:else if app.section === "models"}<ModelsView />
      {:else if app.section === "library"}<LibraryView />
      {:else if app.section === "render"}<RenderView />
      {:else if app.section === "activity"}<ActivityView />
      {:else if app.section === "schedule"}<ScheduleView />
      {:else if app.section === "stats"}<StatsView />
      {:else if app.section === "system"}<SystemView />
      {:else if app.section === "model"}<ModelView />
      {:else}<SettingsView />{/if}
    </main>
  </div>

  <footer class="status">
    {#if e}
      <span class="s"><span class="d" class:rec={e.recording.active_count > 0}></span>{t("shell.recording", { n: e.recording.active_count })}{e.recording.waiting ? ` · ${t("shell.waiting", { n: e.recording.waiting })}` : ""}</span>
      {#if e.recording.focus?.length}<span class="s focus"><Icon name="target" size={12} />{t("shell.focusMode")}</span>{/if}
      {#if working}
        <span class="s">Render {working.pct != null ? Math.round(working.pct) + " %" : working.label}{e.render.queue_count > 1 ? ` · ${t("shell.queueOne", { n: e.render.queue_count - 1 })}` : ""}</span>
      {:else if e.render.queue_count}
        <span class="s">{t("shell.queue", { n: e.render.queue_count })}</span>
      {/if}
      {#each e.disks as d (d.drive)}
        <span class="s disk {d.level}" title={d.label}><Icon name="disk" size={12} />{t("shell.free", { drive: d.drive, size: gb(d.free_gb) })}</span>
      {/each}
      {#if e.recording.disk_warning}<span class="s warn"><Icon name="alert" size={12} />{e.recording.disk_warning}</span>{/if}
    {/if}
    <span class="s r"><span class="d" class:ok={app.connected}></span>{app.connected ? t("shell.engineConnected") : t("shell.engineConnecting")}</span>
  </footer>
</div>

<Palette />
<Dialogs />

<style>
  .app { display: flex; flex-direction: column; height: 100vh; background: var(--bg); overflow: hidden; }

  /* barra superior */
  .appbar { height: 44px; flex: none; display: flex; align-items: center; gap: 12px; padding: 0 14px; border-bottom: 1px solid var(--line); background: var(--side); min-width: 0; }
  .brand { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
  .brand img { width: 24px; height: 24px; border-radius: 7px; display: block; }
  .brand .lbl { font-size: 12.5px; font-weight: 650; letter-spacing: -.005em; white-space: nowrap; }
  .gsearch { display: flex; align-items: center; gap: 7px; width: 320px; height: 28px; margin-left: 8px; padding: 0 9px; border-radius: 7px; border: 1px solid var(--border); background: var(--panel); color: var(--faint); font-size: 11.5px; font-weight: 500; text-align: left; }
  .gsearch:hover { border-color: var(--border-strong); color: var(--muted); background: var(--panel); }
  .gsearch .grow { text-align: left; }
  .gsearch kbd { font: 600 9px "IBM Plex Sans", sans-serif; color: var(--faint); border: 1px solid var(--border); border-radius: 4px; padding: 0 4px; margin-left: auto; }
  .watchpill { display: flex; align-items: center; gap: 7px; height: 28px; padding: 0 8px 0 9px; border-radius: 7px; border: 1px solid var(--border); background: var(--panel); font-size: 11px; font-weight: 600; color: var(--text); }
  .watchpill:hover { border-color: var(--border-strong); background: var(--panel); }
  .watchpill .wd { width: 6px; height: 6px; border-radius: 50%; background: var(--green); box-shadow: 0 0 0 3px rgba(61, 220, 151, .14); }
  .watchpill.off .wd { background: var(--faint); box-shadow: none; }
  .watchpill.paused .wd { background: var(--amber); box-shadow: 0 0 0 3px rgba(245, 158, 11, .14); }
  .watchpill small { font-weight: 600; font-size: 10.5px; color: var(--faint); }
  .watchpill .tg { width: 24px; height: 14px; border-radius: 99px; background: rgba(61, 220, 151, .2); border: 1px solid rgba(61, 220, 151, .45); position: relative; }
  .watchpill .tg::after { content: ""; position: absolute; top: 2px; right: 2px; width: 8px; height: 8px; border-radius: 50%; background: var(--green); }
  .watchpill.off .tg { background: var(--panel-3); border-color: var(--border-strong); }
  .watchpill.off .tg::after { right: auto; left: 2px; background: var(--faint); }
  .themes { display: flex; gap: 2px; border: 1px solid var(--border); background: var(--panel); border-radius: 7px; padding: 2px; }
  .themes button { display: flex; align-items: center; gap: 4px; height: 22px; padding: 0 6px; border: 0; border-radius: 5px; background: transparent; color: var(--faint); font-size: 10.5px; font-weight: 550; }
  .themes button:hover { background: transparent; color: var(--text); border: 0; }
  .themes button.on { background: var(--panel-3); color: var(--text); box-shadow: inset 0 0 0 1px var(--border-strong); }
  .ibtn { width: 28px; height: 28px; border-radius: 7px; border: 1px solid var(--border); background: var(--panel); display: grid; place-items: center; color: var(--muted); position: relative; padding: 0; }
  .ibtn:hover { color: var(--text); border-color: var(--border-strong); background: var(--panel); }
  .ibtn .ping { position: absolute; top: 5px; right: 5px; width: 6px; height: 6px; border-radius: 50%; background: var(--accent); border: 1px solid var(--panel); }
  .bellwrap { position: relative; }
  .bellmenu { right: 0; top: 34px; width: 236px; }
  .bellmenu .mhd { font-size: 10px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--faint); padding: 4px 8px 6px; }
  .ctg { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; padding: 0 4px 4px; }
  .ctg button { height: 28px; justify-content: center; font-size: 11px; background: var(--panel); border: 1px solid var(--border); border-radius: 6px; color: var(--muted); font-weight: 550; }
  .ctg button:hover { color: var(--text); border-color: var(--border-strong); background: var(--panel); }
  .ctg button.on { border-color: var(--accent-line); color: var(--accent); background: var(--accent-soft); font-weight: 650; }

  /* cuerpo: lateral + contenido */
  .bodyrow { flex: 1; min-height: 0; display: flex; }
  .side { width: 208px; flex: none; background: var(--side); border-right: 1px solid var(--line); display: flex; flex-direction: column; padding: 13px 10px 12px; overflow-y: auto; overflow-x: hidden; gap: 1px; }
  .glabel { font-size: 9.5px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--faint); padding: 0 8px; margin: 6px 0 5px; }
  .nav { display: flex; justify-content: flex-start; gap: 9px; height: 32px; padding: 0 8px; border-radius: 7px; background: transparent; border: 0; color: var(--muted); font-size: 12.5px; font-weight: 500; text-align: left; position: relative; flex-shrink: 0; }
  .nav:hover { background: var(--hover); color: var(--text); border: 0; }
  .nav.on { background: var(--accent-soft); color: var(--text); font-weight: 600; }
  .nav.on :global(svg), .nav.here :global(svg) { color: var(--accent); }
  .nav.on::before { content: ""; position: absolute; left: -10px; top: 7px; bottom: 7px; width: 2.5px; border-radius: 0 3px 3px 0; background: var(--accent); }
  .b { font-style: normal; font-size: 9.5px; font-weight: 700; padding: 0 5px; min-width: 17px; height: 17px; display: grid; place-items: center; border-radius: 99px; background: var(--panel-2); color: var(--muted); }
  .b.live { background: var(--accent-soft); color: var(--accent); }
  .b.err { background: var(--danger-bg); color: var(--danger-text); }
  .upd-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); flex-shrink: 0; }
  .mini { width: 34px; height: 4px; border-radius: 9px; background: var(--bar-bg); overflow: hidden; }
  .mini i { display: block; height: 100%; background: var(--accent); transition: width .6s; }

  main { flex: 1; overflow: auto; min-width: 0; min-height: 0; position: relative; }
  main.full { overflow: hidden; }
  .blocker { height: 100%; display: flex; flex-direction: column; gap: 14px; align-items: center; justify-content: center; }
  .blocker-card { max-width: 520px; text-align: center; }
  .blocker-card h2 { display: flex; gap: 8px; justify-content: center; align-items: center; color: var(--danger-text); }
  .spinner { width: 32px; height: 32px; border-radius: 50%; border: 3px solid var(--border); border-top-color: var(--accent); animation: spin .9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* pestañas horizontales */
  .horiz .bodyrow { flex-direction: column; }
  .horiz .side { width: auto; flex-direction: row; align-items: center; height: 38px; padding: 0 12px; gap: 3px; border-right: 0; border-bottom: 1px solid var(--line); overflow-x: auto; overflow-y: hidden; }
  .horiz .side > .glabel, .horiz .side > .grow { display: none; }
  .horiz .nav { width: auto; height: 27px; padding: 0 9px; gap: 7px; }
  .horiz .nav .lbl { display: inline; }
  .horiz .nav.on::before { left: 8px; right: 8px; top: auto; bottom: -6px; width: auto; height: 2px; border-radius: 2px 2px 0 0; }

  /* con reproductor abierto: lateral compacto */
  .rail .side { width: 54px; padding: 10px 6px; }
  .rail .side .lbl { display: none; }
  .rail .nav { justify-content: center; padding: 0; }
  .rail .nav.on::before { left: -6px; }
  .rail .gsearch .grow, .rail .gsearch kbd { display: none; }
  .rail .gsearch { width: auto; }
  .rail.horiz .side { width: auto; padding: 0 12px; }
  .rail.horiz .nav { padding: 0 9px; }
  .rail.horiz .side .lbl { display: inline; }

  /* barra de estado */
  .status { height: 26px; flex: none; display: flex; align-items: center; gap: 14px; padding: 0 14px; border-top: 1px solid var(--line); background: var(--side); font-size: 10.5px; color: var(--muted); min-width: 0; overflow: hidden; }
  .status .s { display: flex; align-items: center; gap: 6px; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .status .d { width: 6px; height: 6px; border-radius: 50%; background: var(--faint); }
  .status .d.rec { background: var(--live); }
  .status .d.ok { background: var(--green); }
  .status .focus { color: var(--accent); }
  .status .disk.warn, .status .warn { color: var(--warn-text); }
  .status .disk.low { color: var(--danger-text); }
  .status .r { margin-left: auto; }

  @media (max-width: 980px) {
    .gsearch { width: 180px; }
    .themes .tl { display: none; }
  }
  @media (max-width: 760px) {
    .gsearch .grow, .gsearch kbd { display: none; }
    .gsearch { width: 30px; padding: 0; justify-content: center; }
    .watchpill .wl { display: none; }
  }
</style>
