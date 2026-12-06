<script lang="ts">
  import { onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { app, confirmDialog, toast } from "../store.svelte";
  import { get } from "../api";
  import { gb } from "../format";
  import { checkUpdates, installUpdate, loadVersion, updates } from "../updates.svelte";
  import Icon from "../Icon.svelte";

  type Line = { t: string; level: "info" | "warn" | "error"; text: string };
  let lines = $state<Line[]>([]);
  let level = $state<"all" | "warn" | "error">((localStorage.getItem("sr_log_level") as "all" | "warn" | "error") ?? "all");
  $effect(() => localStorage.setItem("sr_log_level", level));
  const shown = $derived(level === "all" ? lines : level === "error" ? lines.filter((l) => l.level === "error") : lines.filter((l) => l.level !== "info"));
  const nWarn = $derived(lines.filter((l) => l.level === "warn").length);
  const nErr = $derived(lines.filter((l) => l.level === "error").length);
  const e = $derived(app.engine!);
  let restarting = $state(false);

  async function load() {
    try { lines = (await get<{ lines: Line[] }>("/api/log?limit=500")).lines; } catch {}
  }
  onMount(() => {
    load();
    loadVersion();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  });

  async function restart() {
    const n = e.recording.active_count;
    const ok = await confirmDialog("¿Reiniciar el motor?", n ? `Se cortarán ${n} grabación(es); lo grabado se conserva y se renderiza al volver.` : "Tarda unos segundos.", { ok: "Reiniciar", danger: n > 0 });
    if (!ok) return;
    restarting = true;
    try { await invoke("restart_engine"); toast("Motor reiniciado."); } catch (err) { toast(`No se pudo reiniciar: ${err}`, "warn"); }
    restarting = false;
  }
  const lvName = { info: "Info", warn: "Aviso", error: "Error" };
  const lvIcon = { info: "log", warn: "alert", error: "close" };
</script>

<div class="page">
  <div class="ph"><h1>Sistema</h1><span class="sub">Motor, discos y registro</span></div>

  <div class="cards">
    <section class="card">
      <h3><Icon name="system" size={15} />Motor</h3>
      <dl class="kv">
        <dt>Estado</dt><dd class:ok={app.connected}>{app.connected ? "Conectado" : "Sin conexión"}</dd>
        <dt>Vigilancia</dt><dd>{e.recording.enabled ? "Activa" : "Detenida"}</dd>
        <dt>Grabando</dt><dd class="num">{e.recording.active_count}{e.recording.limit ? ` de ${e.recording.limit} como máximo` : ""}</dd>
        <dt>Cola de render</dt><dd class="num">{e.render.queue_count}</dd>
      </dl>
      <div class="btns">
        <button class="sm" onclick={restart} disabled={restarting}><Icon name="refresh" size={14} />{restarting ? "Reiniciando…" : "Reiniciar motor"}</button>
      </div>
      {#if app.dataDir}<div class="faint small data" title="Carpeta de datos (config.yaml, urls.txt)">Datos: <span class="mono">{app.dataDir}</span></div>{/if}
    </section>

    <section class="card">
      <h3><Icon name="download" size={15} />Actualizaciones</h3>
      <dl class="kv">
        <dt>Versión instalada</dt><dd>{updates.current || "—"}</dd>
        {#if updates.available}
          <dt>Nueva versión</dt><dd class="ok">{updates.available.version}</dd>
        {:else if updates.checked && !updates.error}
          <dt>Estado</dt><dd>Al día</dd>
        {/if}
      </dl>
      {#if updates.available?.notes}
        <div class="notes">{updates.available.notes}</div>
      {/if}
      {#if updates.installing}
        <div class="prog"><span style:width="{updates.progress < 0 ? 15 : updates.progress}%"></span></div>
        <div class="faint small">
          {updates.progress < 0 ? "Descargando…" : `Descargando… ${updates.progress} %`} La app se reiniciará al terminar.
        </div>
      {:else}
        <div class="btns">
          <button class="sm" onclick={() => checkUpdates(true)} disabled={updates.checking}>
            <Icon name="refresh" size={14} />{updates.checking ? "Buscando…" : "Buscar actualizaciones"}
          </button>
          {#if updates.available}
            <button class="sm primary" onclick={installUpdate}>
              <Icon name="download" size={14} />Actualizar a {updates.available.version}
            </button>
          {/if}
        </div>
      {/if}
      {#if updates.error}<div class="warn small">{updates.error}</div>{/if}
    </section>

    <section class="card">
      <h3><Icon name="disk" size={15} />Discos</h3>
      {#each e.disks as d (d.drive)}
        <div class="disk {d.level}">
          <span class="dl"><b>{d.drive}</b> {d.label}</span>
          <span class="num">{gb(d.free_gb)} libres</span>
          <span class="st">{d.level === "low" ? "Casi lleno" : d.level === "warn" ? "Queda poco" : "Bien"}</span>
        </div>
      {:else}
        <div class="muted">Sin datos de los discos.</div>
      {/each}
      {#if e.recording.disk_warning}<div class="warn small">{e.recording.disk_warning}</div>{/if}
    </section>
  </div>

  <div class="ph loghead">
    <h2>Registro</h2>
    <div class="r">
      <div class="seg">
        <button class:on={level === "all"} onclick={() => (level = "all")}>Todo</button>
        <button class:on={level === "warn"} onclick={() => (level = "warn")}>Avisos y errores {nWarn + nErr}</button>
        <button class:on={level === "error"} onclick={() => (level = "error")}>Errores {nErr}</button>
      </div>
    </div>
  </div>
  <div class="log">
    {#each shown as l, i (i)}
      <div class="line {l.level}"><span class="t num">{l.t}</span><span class="lv"><Icon name={lvIcon[l.level]} size={13} />{lvName[l.level]}</span><span class="tx">{l.text}</span></div>
    {:else}
      <div class="empty">Sin mensajes.</div>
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
  .notes { margin-top: 10px; font-size: 12.5px; color: var(--muted); white-space: pre-wrap; max-height: 120px; overflow: auto; }
  .prog { margin-top: 14px; height: 6px; border-radius: 9px; background: #2a303a; overflow: hidden; }
  .prog span { display: block; height: 100%; background: var(--accent); transition: width .3s; }
  .disk { display: grid; grid-template-columns: 1fr auto auto; gap: 12px; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 13.5px; }
  .disk:last-of-type { border-bottom: 0; }
  .disk .dl { color: var(--muted); } .disk .dl b { color: var(--text); }
  .disk .st { font-size: 12px; font-weight: 600; color: var(--green); }
  .disk.warn .st { color: var(--amber); }
  .disk.low .st { color: #ffb3bb; }
  .warn { color: var(--amber); margin-top: 8px; }
  .loghead { margin: 26px 0 10px; }
  .loghead h2 { margin: 0; }
  .log { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 6px 0; font-size: 13px; }
  .line { display: grid; grid-template-columns: 76px 74px 1fr; gap: 10px; padding: 5px 14px; border-bottom: 1px solid var(--line); }
  .line:last-child { border-bottom: 0; }
  .t { color: var(--faint); }
  .lv { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 600; color: var(--faint); }
  .warn .lv, .line.warn .lv { color: var(--amber); }
  .line.error .lv { color: #ffb3bb; }
  .line.error .tx { color: #ffd0d5; }
  .tx { white-space: pre-wrap; word-break: break-word; color: #c9d0db; }
</style>
