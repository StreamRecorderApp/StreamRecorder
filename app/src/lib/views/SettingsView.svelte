<script lang="ts">
  import { onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { enable, disable, isEnabled } from "@tauri-apps/plugin-autostart";
  import { app, confirmDialog, report, toast } from "../store.svelte";
  import { get, post } from "../api";
  import Icon from "../Icon.svelte";

  type S = Record<string, any>;
  let s = $state<S | null>(null);
  let bundled = $state<string | null>(null);
  let autostart = $state(false);
  let saving = $state(false);
  let preview = $state<{ count: number; gb: number; examples: string[] } | null>(null);
  let previewTimer: ReturnType<typeof setTimeout> | null = null;

  const codecs = [
    { id: "h264", label: "H.264 — máxima compatibilidad" },
    { id: "hevc", label: "H.265 / HEVC — 30-50 % menos espacio" },
    { id: "av1", label: "AV1 — el que menos ocupa" },
  ];

  async function load() {
    const d = await get<{ settings: S; paths: S; ffmpeg_bundled: string | null }>("/api/settings");
    s = { ...d.settings, ...d.paths };
    bundled = d.ffmpeg_bundled;
    try { autostart = await isEnabled(); } catch {}
    runPreview();
  }

  function schedulePreview() {
    if (previewTimer) clearTimeout(previewTimer);
    previewTimer = setTimeout(runPreview, 400);
  }

  async function runPreview() {
    if (!s) return;
    const d = Number(s.cleanup_max_age_days) || 0, g = Number(s.cleanup_max_gb_per_model) || 0;
    if (d <= 0 && g <= 0) { preview = null; return; }
    try { preview = await get(`/cleanup/preview?days=${d}&gb=${g}`); } catch { preview = null; }
  }

  async function save(ev: SubmitEvent) {
    ev.preventDefault();
    if (!s) return;
    if (preview && preview.count > 0) {
      const ok = await confirmDialog("Limpieza automática", `Con estos valores se borrarán ${preview.count} vídeo(s) (${preview.gb} GB) de forma permanente. ¿Guardar?`, { ok: "Guardar", danger: true });
      if (!ok) return;
    }
    saving = true;
    const res = await post<{ ok: boolean; msg: string }>("/api/settings", s);
    report(res);
    try {
      if (autostart !== (await isEnabled())) {
        if (autostart) await enable(); else await disable();
        toast(autostart ? "Se abrirá con Windows (en la bandeja)." : "Ya no se abrirá con Windows.");
      }
    } catch (e) {
      toast("No se pudo cambiar el arranque con Windows.", "warn");
    }
    await invoke("set_close_to_tray", { enabled: !!s.close_to_tray });
    saving = false;
    await load();
  }

  async function testNotify() {
    report(await post("/api/notify/test"));
  }

  onMount(load);
</script>

<header class="head">
  <h1>Ajustes</h1>
  <span class="faint small" title="Carpeta de datos (config.yaml, urls.txt)">{app.dataDir}</span>
</header>

{#if !s}
  <div class="empty">Cargando…</div>
{:else}
  <form class="grid" onsubmit={save}>
    <section class="card">
      <h2>Grabación</h2>
      <label class="field"><span>Al abrir la app, la vigilancia</span>
        <select bind:value={s.recording_on_launch}>
          <option value="off">Empieza detenida</option>
          <option value="on">Empieza activa</option>
          <option value="last">Como estaba al cerrar</option>
        </select>
      </label>
      <label class="field"><span>Comprobar los canales cada</span>
        <span class="inline"><input type="number" min="10" max="600" step="5" bind:value={s.check_interval_seconds} /> segundos</span>
      </label>
      <label class="field"><span>Grabaciones a la vez, como máximo</span>
        <span class="inline"><input type="number" min="0" max="500" step="1" bind:value={s.max_concurrent_recordings} /> (0 = sin límite)</span>
        <small>Si se llega al límite y entra en directo una modelo de prioridad más alta, se corta la grabación más reciente de menos prioridad (lo grabado se conserva). La prioridad se cambia en Modelos.</small>
      </label>
      <label class="field"><span>Reiniciar una grabación sin segmentos nuevos tras</span>
        <span class="inline"><input type="number" min="0" max="3600" step="5" bind:value={s.stall_seconds} /> segundos</span>
        <small>Vigilante de atascos: conserva lo grabado y la reabre al momento. 0 = desactivado.</small>
      </label>
      <label class="field"><span>Pausar la grabación si quedan menos de</span>
        <span class="inline"><input type="number" min="0" max="10000" step="1" bind:value={s.min_free_gb} /> GB libres</span>
      </label>
    </section>

    <section class="card">
      <h2>Vídeo final</h2>
      <label class="field"><span>Cómo se hace el vídeo final</span>
        <select bind:value={s.render_mode}>
          <option value="copy">Unir sin recodificar (rápido, calidad original)</option>
          <option value="nvenc">Recodificar con la gráfica (NVENC)</option>
        </select>
        <small>Sin recodificar es casi instantáneo y no pierde calidad. Si la resolución cambia a mitad de directo, se guarda en varios vídeos. Recodificar solo tiene sentido para usar H.265/AV1 y que ocupen menos.</small>
      </label>
      <label class="field"><span>Renders a la vez</span>
        <select bind:value={s.max_concurrent_renders}>
          <option value={1}>1 (la gráfica va más libre para jugar)</option>
          <option value={2}>2</option>
          <option value={3}>3</option>
          <option value={4}>4</option>
        </select>
        <small>Más a la vez vacía antes la cola, pero la gráfica trabaja más. Se aplica al momento: los que estén en marcha terminan.</small>
      </label>
      <label class="field" class:disabled={s.render_mode !== "nvenc"}><span>Códec (NVENC)</span>
        <select bind:value={s.video_codec}>{#each codecs as c}<option value={c.id}>{c.label}</option>{/each}</select>
        <small>Se aplica a los siguientes renders. Los trozos con códec distinto no se unen.</small>
      </label>
      <label class="check"><input type="checkbox" bind:checked={s.folder_per_model} />Guardar cada modelo en su propia carpeta</label>
      <label class="field"><span>Unir cortes del mismo modelo separados menos de</span>
        <span class="inline"><input type="number" min="0" max="240" bind:value={s.merge_gap_minutes} /> minutos</span>
        <small>0 = no unir.</small>
      </label>
      <label class="field"><span>Descartar vídeos finales de menos de</span>
        <span class="inline"><input type="number" min="0" max="3600" step="5" bind:value={s.min_recording_seconds} /> segundos</span>
        <small>Se comprueba después de unir. 0 = no descartar.</small>
      </label>
    </section>

    <section class="card">
      <h2>Avisos y ventana</h2>
      <label class="check"><input type="checkbox" bind:checked={s.notify_on_live} />Avisar cuando un modelo con campana se conecta</label>
      <label class="check"><input type="checkbox" bind:checked={s.notify_on_render} />Avisar cuando un vídeo final está listo</label>
      <label class="check"><input type="checkbox" bind:checked={s.close_to_tray} />La X minimiza a la bandeja (salir desde el icono)</label>
      <label class="check"><input type="checkbox" bind:checked={autostart} />Abrir con Windows (minimizada en la bandeja)</label>
      <button type="button" onclick={testNotify}><Icon name="bell" size={16} />Probar aviso</button>
    </section>

    <section class="card">
      <h2>Limpieza automática</h2>
      <p class="note">Borra vídeos finales de la carpeta de grabaciones (solo con nombre <code>modelo-Plataforma-fecha.mp4</code>). Se revisa cada 10 min. 0 = desactivada.</p>
      <label class="field"><span>Borrar vídeos de más de</span>
        <span class="inline"><input type="number" min="0" max="3650" bind:value={s.cleanup_max_age_days} oninput={schedulePreview} /> días</span>
      </label>
      <label class="field"><span>Máximo por modelo</span>
        <span class="inline"><input type="number" min="0" max="100000" bind:value={s.cleanup_max_gb_per_model} oninput={schedulePreview} /> GB (borra los más antiguos)</span>
      </label>
      <div class="preview" class:danger={preview && preview.count > 0}>
        {#if !preview}Limpieza desactivada.
        {:else if !preview.count}Con estos valores no se borraría nada ahora mismo.
        {:else}<b>Se borrarían {preview.count} vídeo(s) ({preview.gb} GB)</b>{#each preview.examples as ex}<div class="ellipsis">{ex}</div>{/each}{/if}
      </div>
    </section>

    <section class="card wide">
      <h2>Rutas</h2>
      <div class="paths">
        <label class="field"><span>Carpeta de grabaciones</span><input type="text" bind:value={s.output_dir} /></label>
        <label class="field"><span>Carpeta de temporales</span><input type="text" bind:value={s.temp_dir} /></label>
        <label class="field"><span>Ruta de ffmpeg.exe</span><input type="text" bind:value={s.ffmpeg_path} placeholder="Vacío = ffmpeg integrado" />
          {#if bundled}<small>{s.ffmpeg_path === bundled ? "Usando el ffmpeg integrado en el programa." : "Déjalo vacío para usar el ffmpeg integrado."}</small>{/if}
        </label>
      </div>
      <small class="faint">Las rutas nuevas se aplican a las siguientes grabaciones y renders.</small>
    </section>

    <div class="actions wide"><button class="primary" type="submit" disabled={saving}><Icon name="check" size={16} />Guardar ajustes</button></div>
  </form>
{/if}

<style>
  .head { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 16px; gap: 12px; }
  .small { font-size: .78rem; }
  .disabled { opacity: .5; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 14px; align-items: start; }
  .wide { grid-column: 1 / -1; }
  .field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }
  .field > span:first-child { color: #cfd6e2; }
  .inline { display: inline-flex; align-items: center; gap: 8px; color: var(--muted); }
  .inline input { width: 6.5em; }
  .field select { align-self: flex-start; }
  small { color: var(--faint); font-size: .78rem; line-height: 1.4; }
  .check { display: flex; align-items: center; gap: 9px; margin-bottom: 12px; cursor: pointer; }
  .note { font-size: .8rem; color: #fcd34d; background: #231a0b; border: 1px solid #5c4419; border-radius: 8px; padding: 8px 10px; margin: 0 0 14px; line-height: 1.45; }
  .preview { font-size: .8rem; color: var(--muted); background: #0f1319; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; line-height: 1.5; }
  .preview.danger { color: #fca5a5; border-color: #7f1d1d; background: #1d1010; }
  .paths { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 0 14px; }
  .actions { display: flex; justify-content: flex-end; }
  .actions button { padding: 10px 22px; }
</style>
