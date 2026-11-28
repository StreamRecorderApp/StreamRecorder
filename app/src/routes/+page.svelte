<script lang="ts">
  import { onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { listen } from "@tauri-apps/api/event";
  import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification";
  import { app, toast, report } from "$lib/store.svelte";
  import { loadEngineInfo, ping, post, subscribe, get } from "$lib/api";
  import { gb } from "$lib/format";
  import Icon from "$lib/Icon.svelte";
  import Dialogs from "$lib/Dialogs.svelte";
  import Player from "$lib/Player.svelte";
  import Mosaic from "$lib/Mosaic.svelte";
  import RecordingView from "$lib/views/RecordingView.svelte";
  import RenderView from "$lib/views/RenderView.svelte";
  import LibraryView from "$lib/views/LibraryView.svelte";
  import StatsView from "$lib/views/StatsView.svelte";
  import ModelSheet from "$lib/ModelSheet.svelte";
  import LogView from "$lib/views/LogView.svelte";
  import SettingsView from "$lib/views/SettingsView.svelte";

  type Section = typeof app.section;
  const sections: { id: Section; label: string; icon: string }[] = [
    { id: "rec", label: "Grabación", icon: "rec" },
    { id: "render", label: "Renderizado", icon: "render" },
    { id: "library", label: "Biblioteca", icon: "library" },
    { id: "stats", label: "Estadísticas", icon: "chart" },
    { id: "log", label: "Registro", icon: "log" },
    { id: "settings", label: "Ajustes", icon: "settings" },
  ];

  const count = (id: Section): number | null => {
    const e = app.engine;
    if (!e) return null;
    if (id === "rec") return e.recording.active_count;
    if (id === "render") return e.render.queue_count;
    if (id === "log") return e.log_errors;
    return null;
  };

  let booting = $state(true);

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

  async function toggleRecording() {
    if (!app.engine) return;
    report(await post("/api/recording", { action: app.engine.recording.enabled ? "stop" : "start" }));
  }

  onMount(() => {
    let unsub: (() => void) | null = null;
    const unlisten: Promise<() => void>[] = [];
    (async () => {
      await waitEngine();
      // La X minimiza a la bandeja según el ajuste
      try {
        const s = await get<{ settings: Record<string, unknown> }>("/api/settings");
        await invoke("set_close_to_tray", { enabled: s.settings.close_to_tray !== false });
      } catch {}
      unsub = subscribe({
        onState: (s) => {
          app.engine = s;
        },
        onConnection: (c) => {
          app.connected = c;
        },
        onNotify: (n) => {
          toast(`${n.title}: ${n.message}`, "ok", 7000);
          notify(n.title, n.message);
        },
      });
    })();
    unlisten.push(listen("tray-toggle-recording", toggleRecording));
    unlisten.push(
      listen<string | null>("engine-status", (e) => {
        app.engineError = e.payload;
      }),
    );
    return () => {
      unsub?.();
      unlisten.forEach((p) => p.then((f) => f()));
    };
  });
</script>

<div class="shell">
  <aside class="side">
    <div class="brand">
      <span class="logo"><span class="logo-dot"></span></span>
      <span>StreamRecorder</span>
    </div>

    <nav>
      {#each sections as s (s.id)}
        {@const n = count(s.id)}
        <button class="nav" class:active={app.section === s.id} onclick={() => (app.section = s.id)}>
          <Icon name={s.icon} />
          <span class="grow">{s.label}</span>
          {#if n}
            <span class="badge" class:err={s.id === "log"}>{n}</span>
          {/if}
        </button>
      {/each}
    </nav>

    <div class="side-foot">
      {#if app.engine}
        <div class="rec-state" class:on={app.engine.recording.enabled}>
          <span class="dot"></span>
          {app.engine.recording.enabled ? "Vigilando" : "Vigilancia detenida"}
        </div>
        {#each app.engine.disks as d (d.drive)}
          <div class="disk {d.level}" title="{d.label}: {gb(d.free_gb)} libres">
            <Icon name="disk" size={14} />
            <span class="grow">{d.drive} {d.label}</span>
            <span>{gb(d.free_gb)}</span>
          </div>
        {/each}
      {/if}
      <div class="conn" class:ok={app.connected}>
        <span class="dot"></span>{app.connected ? "Motor conectado" : "Conectando con el motor…"}
      </div>
    </div>
  </aside>

  <main>
    {#if app.engineError}
      <div class="blocker">
        <div class="card blocker-card">
          <h2><Icon name="alert" /> El motor no está disponible</h2>
          <p class="muted">{app.engineError}</p>
          <button class="primary" onclick={retryEngine}><Icon name="refresh" />Reintentar</button>
        </div>
      </div>
    {:else if booting && !app.engine}
      <div class="blocker"><div class="spinner"></div><span class="muted">Iniciando el motor…</span></div>
    {:else if !app.engine}
      <div class="blocker"><div class="spinner"></div><span class="muted">Conectando…</span></div>
    {:else}
      {#if app.section === "rec"}<RecordingView />
      {:else if app.section === "render"}<RenderView />
      {:else if app.section === "library"}<LibraryView />
      {:else if app.section === "stats"}<StatsView />
      {:else if app.section === "log"}<LogView />
      {:else}<SettingsView />{/if}
    {/if}
  </main>
</div>

<ModelSheet />
<Player />
<Mosaic />
<Dialogs />

<style>
  .shell { display: grid; grid-template-columns: 232px 1fr; height: 100vh; }
  .side { background: var(--side); border-right: 1px solid var(--border); display: flex; flex-direction: column; padding: 14px 10px; gap: 14px; }
  .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 1.05rem; padding: 4px 8px 8px; }
  .logo { width: 28px; height: 28px; border-radius: 8px; background: linear-gradient(#263046, #121620); border: 1px solid #3a4660; display: grid; place-items: center; }
  .logo-dot { width: 12px; height: 12px; border-radius: 50%; background: #ef4444; box-shadow: 0 0 0 3px #e9eef6; }
  nav { display: flex; flex-direction: column; gap: 2px; }
  .nav { justify-content: flex-start; text-align: left; gap: 10px; background: transparent; border-color: transparent; color: var(--muted); padding: 9px 10px; font-weight: 550; }
  .nav:hover { background: var(--hover); color: var(--text); }
  .nav.active { background: var(--panel-2); color: var(--text); border-color: var(--border); box-shadow: inset 3px 0 0 var(--accent); }
  .badge { font-size: .72rem; font-weight: 700; padding: 1px 7px; border-radius: 999px; background: #263043; color: #cfd8e6; }
  .badge.err { background: #7f1d1d; color: #fff; }
  .side-foot { margin-top: auto; display: flex; flex-direction: column; gap: 6px; font-size: .8rem; padding: 0 4px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--faint); display: inline-block; flex-shrink: 0; }
  .rec-state { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 8px; background: var(--panel); border: 1px solid var(--border); font-weight: 600; color: var(--muted); }
  .rec-state.on { color: #fecaca; border-color: rgba(239,68,68,.4); }
  .rec-state.on .dot { background: var(--red); animation: pulse 1.6s infinite; }
  @keyframes pulse { 50% { box-shadow: 0 0 0 5px rgba(239, 68, 68, .15); } }
  .disk { display: flex; align-items: center; gap: 6px; color: var(--muted); padding: 2px 6px; }
  .disk.warn { color: #fcd34d; }
  .disk.low { color: #fca5a5; }
  .conn { display: flex; align-items: center; gap: 8px; color: var(--faint); padding: 4px 6px; }
  .conn.ok .dot { background: var(--green); }
  main { overflow: auto; padding: 22px 26px 40px; }
  .blocker { height: 100%; display: flex; flex-direction: column; gap: 14px; align-items: center; justify-content: center; }
  .blocker-card { max-width: 520px; text-align: center; }
  .blocker-card h2 { display: flex; gap: 8px; justify-content: center; align-items: center; color: #fca5a5; }
  .spinner { width: 34px; height: 34px; border-radius: 50%; border: 3px solid var(--border); border-top-color: var(--accent); animation: spin 0.9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
