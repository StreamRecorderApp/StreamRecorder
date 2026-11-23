<script lang="ts">
  import { app, openPlayer, report } from "../store.svelte";
  import { post } from "../api";
  import { duration, mb } from "../format";
  import Icon from "../Icon.svelte";

  const r = $derived(app.engine!.render);
  let scanning = $state(false);

  async function scan() {
    scanning = true;
    report(await post("/api/recover-temp"));
    scanning = false;
  }
</script>

<header class="head">
  <h1>Renderizado</h1>
  <button onclick={scan} disabled={scanning}><Icon name="refresh" size={16} />Buscar temporales</button>
</header>

<p class="muted info">
  El renderizado funciona siempre, aunque la vigilancia esté detenida.
  {r.merge_gap_minutes > 0 ? `Une cortes separados menos de ${r.merge_gap_minutes} min` : "No une cortes"},
  {r.min_recording_seconds > 0 ? `descarta vídeos de menos de ${r.min_recording_seconds} s` : "no descarta vídeos cortos"}.
  {#if r.pending_merge}<b>{r.pending_merge}</b> vídeo(s) esperando por si llega otro trozo.{/if}
</p>

<h2 class="section-title">Cola <span class="pill">{r.queue_count}</span></h2>
{#if r.items.length}
  <div class="queue">
    {#each r.items as it (it.name)}
      <div class="job card" class:working={it.is_working}>
        <div class="row">
          <span class="grow ellipsis mono" title={it.name}>{it.name}</span>
          <span class="label" class:active={it.is_working}>{it.label}</span>
        </div>
        <div class="bar">
          {#if it.is_working && it.pct != null}
            <div class="fill" style="width:{it.pct}%"></div>
          {:else if it.is_working}
            <div class="indet"></div>
          {/if}
        </div>
        <div class="row muted small">
          <span class="grow">{it.elapsed_str}</span>
          <span>{it.duration_str}</span>
        </div>
      </div>
    {/each}
  </div>
{:else}
  <div class="empty card">La cola está vacía.</div>
{/if}

<h2 class="section-title">Terminados recientemente</h2>
{#if r.history.length}
  <div class="card table-card">
    <table>
      <thead>
        <tr><th></th><th>Vídeo</th><th class="num">Duración / render</th><th class="num">Tamaño</th><th class="num">Códec</th><th class="num">Hora</th></tr>
      </thead>
      <tbody>
        {#each r.history as h, i (h.name + h.finished + i)}
          <tr>
            <td class="st">
              {#if h.ok}<span class="ok"><Icon name="check" size={16} /></span>{:else}<span class="bad"><Icon name="alert" size={16} /></span>{/if}
              {#if h.p}
                <button class="ghost" title="Reproducir" onclick={() => openPlayer([{ p: h.p!, name: h.name, user: h.name }], 0)}><Icon name="play" size={14} /></button>
              {/if}
            </td>
            <td class="ellipsis mono name" title={h.name}>{h.name}</td>
            <td class="num">{duration(h.video_secs)} en {duration(h.render_secs)}{h.video_secs && h.render_secs ? ` (x${(h.video_secs / h.render_secs).toFixed(1)})` : ""}</td>
            <td class="num">{mb(h.size_mb)}</td>
            <td class="num">{h.codec.toUpperCase()}</td>
            <td class="num">{h.finished}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{:else}
  <div class="empty card">Todavía no ha terminado ningún render desde que se abrió la app.</div>
{/if}

<style>
  .head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
  .info { margin: 0 0 20px; line-height: 1.5; }
  .section-title { display: flex; gap: 8px; align-items: center; margin-top: 6px; }
  .queue { display: flex; flex-direction: column; gap: 8px; margin-bottom: 24px; }
  .job { padding: 12px 14px; }
  .job.working { border-color: rgba(59,130,246,.55); box-shadow: inset 3px 0 0 var(--accent); }
  .label { font-size: .8rem; font-weight: 650; color: var(--muted); white-space: nowrap; }
  .label.active { color: #93c5fd; }
  .bar { height: 6px; border-radius: 99px; background: #0b0e13; overflow: hidden; margin: 9px 0 7px; position: relative; }
  .fill { height: 100%; background: linear-gradient(90deg, #2563eb, #60a5fa); transition: width .6s ease; }
  .indet { position: absolute; inset: 0; width: 35%; background: #3b82f6; animation: slide 1.2s infinite ease-in-out; border-radius: 99px; }
  @keyframes slide { from { left: -35%; } to { left: 100%; } }
  .small { font-size: .8rem; }
  .table-card { padding: 4px 0; overflow: auto; }
  table { width: 100%; border-collapse: collapse; font-size: .85rem; table-layout: fixed; }
  th { text-align: left; color: var(--muted); font-weight: 600; padding: 8px 12px; border-bottom: 1px solid var(--border); }
  td { padding: 7px 12px; border-bottom: 1px solid #1e2531; }
  tr:last-child td { border-bottom: 0; }
  th:first-child, td.st { width: 74px; }
  td.st { display: flex; align-items: center; gap: 4px; }
  .num { text-align: right; white-space: nowrap; width: 15%; }
  .ok { color: var(--green); display: inline-flex; }
  .bad { color: var(--red); display: inline-flex; }
</style>
