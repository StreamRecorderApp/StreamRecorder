<script lang="ts">
  import { app, showModelVideos } from "./store.svelte";
  import { get, type ModelStats, type StatsResponse } from "./api";
  import { hm, since } from "./format";
  import BarChart from "./BarChart.svelte";
  import Icon from "./Icon.svelte";

  let data = $state<ModelStats | null>(null);
  let loading = $state(false);
  let failed = $state(false);

  $effect(() => {
    const key = app.sheet;
    data = null;
    failed = false;
    if (!key) return;
    loading = true;
    get<StatsResponse>(`/library/stats?model=${encodeURIComponent(key)}`)
      .then((r) => { if (app.sheet === key) data = r.models[0] ?? null; })
      .catch(() => { failed = true; })
      .finally(() => { loading = false; });
  });

  const user = $derived(data?.user ?? app.sheet?.split("::")[1] ?? "");
  const platform = $derived(
    data?.platform ?? ({ chaturbate: "Chaturbate", stripchat: "Stripchat", amateurtv: "AmateurTV", camsoda: "CamSoda" } as Record<string, string>)[app.sheet?.split("::")[0] ?? ""] ?? "",
  );

  const DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
  const hourLabels = Array.from({ length: 24 }, (_, i) => String(i));
  const pad = (h: number) => String(h % 24).padStart(2, "0") + ":00";

  // Franja de 3 horas (circular) con más tiempo grabado
  const bestWindow = $derived.by(() => {
    if (!data || !data.seconds) return null;
    let best = 0, at = 0;
    for (let h = 0; h < 24; h++) {
      const s = data.hours[h] + data.hours[(h + 1) % 24] + data.hours[(h + 2) % 24];
      if (s > best) { best = s; at = h; }
    }
    return { from: pad(at), to: pad(at + 3), share: Math.round((best / data.seconds) * 100) };
  });
  const bestDay = $derived.by(() => {
    if (!data || !data.seconds) return null;
    const i = data.weekdays.indexOf(Math.max(...data.weekdays));
    return DAYS[i];
  });

  const plural = (d: string) => (d.endsWith("s") ? d : d + "s").toLowerCase();

  function close() { app.sheet = null; }
  function onKey(e: KeyboardEvent) { if (app.sheet && !app.player && e.key === "Escape") close(); }
</script>

<svelte:window onkeydown={onKey} />

{#if app.sheet}
  <div class="overlay" role="presentation" onclick={(e) => e.target === e.currentTarget && close()}>
    <div class="sheet card" role="dialog" aria-modal="true">
      <div class="top">
        <div class="grow">
          <div class="row"><h2 class="name">{user}</h2>{#if platform}<span class="plat-tag {platform.toLowerCase()}">{platform}</span>{/if}</div>
          {#if data}<div class="muted small">Grabando desde el {data.first} · última vez {since(data.last_epoch)} ({data.last})</div>{/if}
        </div>
        <button class="ghost" title="Cerrar (Esc)" onclick={close}><Icon name="close" /></button>
      </div>

      {#if loading}
        <div class="empty">Calculando…</div>
      {:else if failed}
        <div class="empty">No se pudo cargar la ficha.</div>
      {:else if !data}
        <div class="empty">Todavía no hay vídeos de {user} en la Biblioteca.</div>
      {:else}
        <div class="tiles">
          <div class="tile"><span class="v">{hm(data.seconds)}</span><span class="l">grabadas</span></div>
          <div class="tile"><span class="v">{data.count}</span><span class="l">vídeo{data.count === 1 ? "" : "s"}</span></div>
          <div class="tile"><span class="v">{data.size}</span><span class="l">en disco</span></div>
          <div class="tile"><span class="v">{data.avg}</span><span class="l">duración media</span></div>
        </div>

        {#if bestWindow}
          <p class="insight"><Icon name="chart" size={16} /><span>Suele estar en directo entre las <b>{bestWindow.from}</b> y las <b>{bestWindow.to}</b> ({bestWindow.share}% de lo grabado){#if bestDay}, sobre todo los <b>{plural(bestDay)}</b>{/if}.</span></p>
        {/if}

        <h3>Tiempo grabado por hora del día</h3>
        <BarChart values={data.hours} labels={hourLabels} tickEvery={3} format={hm} tipLabel={(_, i) => `${pad(i)} – ${pad(i + 1)}`} />

        <h3>Por día de la semana</h3>
        <BarChart values={data.weekdays} labels={["L", "M", "X", "J", "V", "S", "D"]} format={hm} tipLabel={(_, i) => DAYS[i]} height={90} />
      {/if}

      <div class="actions">
        <button class="primary" onclick={() => showModelVideos(user)}><Icon name="library" size={16} />Ver sus vídeos</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; background: rgba(4, 5, 8, .75); z-index: 140; display: grid; place-items: center; padding: 3vh 3vw; }
  .sheet { width: min(640px, 100%); max-height: 100%; overflow: auto; display: flex; flex-direction: column; gap: 12px; padding: 18px 20px; }
  .top { display: flex; align-items: flex-start; gap: 8px; }
  .name { margin: 0; font-size: 1.2rem; }
  .small { font-size: .8rem; margin-top: 3px; }
  .tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
  .tile { background: var(--panel-2); border: 1px solid var(--border); border-radius: 9px; padding: 10px 12px; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .tile .v { font-size: 1.15rem; font-weight: 700; white-space: nowrap; }
  .tile .l { font-size: .75rem; color: var(--muted); }
  .insight { display: flex; gap: 8px; align-items: flex-start; margin: 0; padding: 9px 12px; border-radius: 9px; background: rgba(59, 130, 246, .08); border: 1px solid rgba(59, 130, 246, .25); color: #cfe0fb; font-size: .88rem; }
  .insight :global(svg) { flex-shrink: 0; margin-top: 2px; color: #93c5fd; }
  h3 { font-size: .78rem; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); margin: 6px 0 0; font-weight: 600; }
  .actions { display: flex; justify-content: flex-end; margin-top: 4px; }
  @media (max-width: 560px) { .tiles { grid-template-columns: repeat(2, 1fr); } }
</style>
