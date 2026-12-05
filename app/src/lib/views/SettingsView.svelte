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
  let snapshot = $state("");
  const dirty = $derived(!!s && snapshot !== JSON.stringify([s, autostart]));
  const SECTIONS = [
    { id: "rec", label: "Grabación" },
    { id: "video", label: "Vídeo final" },
    { id: "notify", label: "Avisos y ventana" },
    { id: "clean", label: "Limpieza automática" },
    { id: "paths", label: "Rutas" },
  ];
  let active = $state("rec");
  function jump(id: string) {
    active = id;
    document.getElementById("set-" + id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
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
    snapshot = JSON.stringify([s, autostart]);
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

  async function save(ev?: SubmitEvent) {
    ev?.preventDefault();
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

<div class="page">
  <div class="ph">
    <h1>Ajustes</h1>
    {#if s && !dirty}<span class="saved"><Icon name="check" size={14} />Todo guardado</span>{/if}
  </div>

  {#if !s}
    <div class="empty">Cargando…</div>
  {:else}
    <div class="set">
      <nav class="snav" aria-label="Secciones de ajustes">
        {#each SECTIONS as x (x.id)}
          <button class:on={active === x.id} onclick={() => jump(x.id)}>{x.label}</button>
        {/each}
      </nav>

      <form class="body" onsubmit={save}>
        <section id="set-rec">
          <h2>Grabación</h2>
          <p class="lead">Cómo y cuándo se vigilan y graban los canales.</p>
          <div class="fld">
            <div><b>Al abrir la app, la vigilancia</b></div>
            <div class="in"><select bind:value={s.recording_on_launch}>
              <option value="off">Empieza detenida</option>
              <option value="on">Empieza activa</option>
              <option value="last">Como estaba al cerrar</option>
            </select></div>
          </div>
          <div class="fld">
            <div><b>Comprobar los canales cada</b><small>Menos tiempo detecta antes las conexiones, pero Chaturbate limita las peticiones (error 429).</small></div>
            <div class="in"><input type="number" min="10" max="600" step="5" bind:value={s.check_interval_seconds} /><span class="u">s</span></div>
          </div>
          <div class="fld">
            <div><b>Grabaciones a la vez, como máximo</b><small>0 = sin límite. Si se llega al límite y se conecta una de prioridad más alta, se corta la más reciente de menos prioridad (lo grabado se conserva).</small></div>
            <div class="in"><input type="number" min="0" max="500" step="1" bind:value={s.max_concurrent_recordings} /><span class="u"></span></div>
          </div>
          <div class="fld">
            <div><b>Reiniciar una grabación sin segmentos nuevos tras</b><small>Vigilante de atascos: conserva lo grabado y la reabre al momento. 0 = desactivado.</small></div>
            <div class="in"><input type="number" min="0" max="3600" step="5" bind:value={s.stall_seconds} /><span class="u">s</span></div>
          </div>
          <div class="fld">
            <div><b>Pausar la grabación si quedan menos de</b><small>Espacio libre mínimo en el disco de los temporales.</small></div>
            <div class="in"><input type="number" min="0" max="10000" step="1" bind:value={s.min_free_gb} /><span class="u">GB</span></div>
          </div>
        </section>

        <section id="set-video">
          <h2>Vídeo final</h2>
          <p class="lead">Qué se hace con lo grabado al terminar cada emisión.</p>
          <div class="fld">
            <div><b>Cómo se hace el vídeo final</b><small>Sin recodificar es casi instantáneo y no pierde calidad. Recodificar solo tiene sentido para usar H.265/AV1 y que ocupen menos.</small></div>
            <div class="in"><select bind:value={s.render_mode}>
              <option value="copy">Unir sin recodificar</option>
              <option value="nvenc">Recodificar con la gráfica (NVENC)</option>
            </select></div>
          </div>
          <div class="fld">
            <div><b>Renders a la vez</b><small>Más a la vez vacía antes la cola, pero la gráfica trabaja más. Se aplica al momento.</small></div>
            <div class="in"><select bind:value={s.max_concurrent_renders}>
              <option value={1}>1 (gráfica más libre)</option><option value={2}>2</option><option value={3}>3</option><option value={4}>4</option>
            </select></div>
          </div>
          <div class="fld" class:disabled={s.render_mode !== "nvenc"}>
            <div><b>Códec (NVENC)</b><small>Se aplica a los siguientes renders. Los trozos con códec distinto no se unen.</small></div>
            <div class="in"><select bind:value={s.video_codec}>{#each codecs as c}<option value={c.id}>{c.label}</option>{/each}</select></div>
          </div>
          <div class="fld">
            <div><b>Una carpeta por modelo</b><small>Guarda los vídeos de cada modelo en su propia carpeta.</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.folder_per_model} role="switch" aria-checked={!!s.folder_per_model} aria-label="Una carpeta por modelo" onclick={() => (s!.folder_per_model = !s!.folder_per_model)}></button></div>
          </div>
          <div class="fld">
            <div><b>Unir cortes del mismo modelo separados menos de</b><small>0 = no unir.</small></div>
            <div class="in"><input type="number" min="0" max="240" bind:value={s.merge_gap_minutes} /><span class="u">min</span></div>
          </div>
          <div class="fld">
            <div><b>Descartar vídeos finales de menos de</b><small>Se comprueba después de unir. 0 = no descartar.</small></div>
            <div class="in"><input type="number" min="0" max="3600" step="5" bind:value={s.min_recording_seconds} /><span class="u">s</span></div>
          </div>
        </section>

        <section id="set-notify">
          <h2>Avisos y ventana</h2>
          <p class="lead">Avisos de Windows y comportamiento de la ventana.</p>
          <div class="fld">
            <div><b>Avisar cuando se conecta una modelo con campana</b></div>
            <div class="in"><button type="button" class="sw" class:on={s.notify_on_live} role="switch" aria-checked={!!s.notify_on_live} aria-label="Avisar al conectarse" onclick={() => (s!.notify_on_live = !s!.notify_on_live)}></button></div>
          </div>
          <div class="fld">
            <div><b>Avisar cuando un vídeo final está listo</b></div>
            <div class="in"><button type="button" class="sw" class:on={s.notify_on_render} role="switch" aria-checked={!!s.notify_on_render} aria-label="Avisar al terminar un render" onclick={() => (s!.notify_on_render = !s!.notify_on_render)}></button></div>
          </div>
          <div class="fld">
            <div><b>La X minimiza a la bandeja</b><small>Para salir del todo, usa «Salir» en el icono de la bandeja.</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.close_to_tray} role="switch" aria-checked={!!s.close_to_tray} aria-label="Minimizar a la bandeja" onclick={() => (s!.close_to_tray = !s!.close_to_tray)}></button></div>
          </div>
          <div class="fld">
            <div><b>Abrir con Windows</b><small>Arranca minimizada en la bandeja.</small></div>
            <div class="in"><button type="button" class="sw" class:on={autostart} role="switch" aria-checked={autostart} aria-label="Abrir con Windows" onclick={() => (autostart = !autostart)}></button></div>
          </div>
          <div class="fld">
            <div><b>Probar los avisos</b><small>Manda un aviso de prueba para comprobar que Windows los muestra.</small></div>
            <div class="in"><button type="button" class="sm" onclick={testNotify}><Icon name="bell" size={14} />Probar aviso</button></div>
          </div>
        </section>

        <section id="set-clean">
          <h2>Limpieza automática</h2>
          <p class="lead warnlead">Borra vídeos finales de la carpeta de grabaciones (solo los que se llaman <code>modelo-Plataforma-fecha.mp4</code>; los favoritos nunca). Se revisa cada 10 min. 0 = desactivada.</p>
          <div class="fld">
            <div><b>Borrar vídeos de más de</b></div>
            <div class="in"><input type="number" min="0" max="3650" bind:value={s.cleanup_max_age_days} oninput={schedulePreview} /><span class="u">días</span></div>
          </div>
          <div class="fld">
            <div><b>Máximo por modelo</b><small>Si se pasa, borra sus vídeos más antiguos.</small></div>
            <div class="in"><input type="number" min="0" max="100000" bind:value={s.cleanup_max_gb_per_model} oninput={schedulePreview} /><span class="u">GB</span></div>
          </div>
          <div class="preview" class:danger={preview && preview.count > 0}>
            {#if !preview}Limpieza desactivada.
            {:else if !preview.count}Con estos valores no se borraría nada ahora mismo.
            {:else}<b>Se borrarían {preview.count} vídeo(s) ({preview.gb} GB)</b>{#each preview.examples as ex}<div class="ellipsis">{ex}</div>{/each}{/if}
          </div>
        </section>

        <section id="set-paths">
          <h2>Rutas</h2>
          <p class="lead">Las rutas nuevas se aplican a las siguientes grabaciones y renders.</p>
          <div class="fld col">
            <div><b>Carpeta de grabaciones</b></div>
            <input type="text" bind:value={s.output_dir} />
          </div>
          <div class="fld col">
            <div><b>Carpeta de temporales</b><small>Mejor en un disco rápido (SSD/NVMe).</small></div>
            <input type="text" bind:value={s.temp_dir} />
          </div>
          <div class="fld col">
            <div><b>Ruta de ffmpeg.exe</b>{#if bundled}<small>{s.ffmpeg_path === bundled ? "Usando el ffmpeg integrado en el programa." : "Déjalo vacío para usar el ffmpeg integrado."}</small>{/if}</div>
            <input type="text" bind:value={s.ffmpeg_path} placeholder="Vacío = ffmpeg integrado" />
          </div>
          {#if app.dataDir}<p class="faint small">Carpeta de datos (config.yaml, urls.txt): <span class="mono">{app.dataDir}</span></p>{/if}
        </section>

        {#if dirty}
          <div class="savebar">
            <span class="grow">Hay cambios sin guardar</span>
            <button type="button" class="ghost" onclick={load}>Descartar</button>
            <button class="primary" type="submit" disabled={saving}><Icon name="check" size={16} />{saving ? "Guardando…" : "Guardar"}</button>
          </div>
        {/if}
      </form>
    </div>
  {/if}
</div>

<style>
  .saved { color: var(--green); font-size: 13px; display: inline-flex; gap: 6px; align-items: center; }
  .set { display: grid; grid-template-columns: 190px minmax(0, 760px); gap: 36px; }
  .snav { display: flex; flex-direction: column; gap: 1px; position: sticky; top: 0; align-self: start; }
  .snav button { justify-content: flex-start; background: transparent; border: 0; padding: 7px 10px; border-radius: 7px; color: var(--muted); font-weight: 500; }
  .snav button:hover { background: var(--panel); color: var(--text); }
  .snav button.on { background: var(--panel-2); color: var(--text); }
  section { margin-bottom: 34px; scroll-margin-top: 16px; }
  section h2 { font-size: 18px; margin: 0 0 2px; font-weight: 650; }
  .lead { color: var(--muted); font-size: 13px; margin: 0 0 6px; }
  .warnlead { color: #ffd38a; }
  .warnlead code { font-size: 12px; }
  .fld { display: grid; grid-template-columns: minmax(0, 1fr) 240px; gap: 20px; align-items: center; padding: 13px 0; border-bottom: 1px solid var(--line); }
  .fld b { font-weight: 550; display: block; }
  .fld small { color: var(--faint); font-size: 12.5px; display: block; margin-top: 2px; max-width: 58ch; line-height: 1.45; }
  .fld .in { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
  .fld .in select { width: 100%; }
  .fld .in input[type="number"] { width: 96px; text-align: right; font-variant-numeric: tabular-nums; }
  .fld .u { width: 34px; color: var(--muted); font-size: 13px; }
  .fld.col { grid-template-columns: 1fr; gap: 8px; }
  .fld.col input { width: 100%; }
  .disabled { opacity: .5; }
  .preview { margin-top: 12px; font-size: 13px; color: var(--muted); background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 9px 12px; line-height: 1.5; }
  .preview.danger { color: #ffb3bb; border-color: #7f1d2a; background: #1d1012; }
  .savebar { position: sticky; bottom: 12px; display: flex; align-items: center; gap: 8px; padding: 10px 12px 10px 16px; border-radius: var(--radius); background: #172142; border: 1px solid var(--accent); box-shadow: 0 12px 32px rgba(0,0,0,.45); }
</style>
