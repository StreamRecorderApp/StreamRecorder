<script lang="ts">
  import { untrack } from "svelte";
  import { app, go, openPlayer, parseSession, report, showModelVideos, watchLive, type PlayItem } from "../store.svelte";
  import { openUrl } from "@tauri-apps/plugin-opener";
  import { get, post, url, type ModelStats, type Profile, type StatsResponse } from "../api";
  import { age, ageLevel, hm, platformName, since } from "../format";
  import BarChart from "../BarChart.svelte";
  import Icon from "../Icon.svelte";
  import ModelMenu from "../ModelMenu.svelte";

  type Vid = PlayItem & { dur_s: number | null; seen?: boolean | null };
  const key = $derived(app.model ?? "");
  const [platKey, userKey] = $derived(key.split("::"));
  const m = $derived(app.engine?.models.find((x) => x.key.toLowerCase() === key) ?? null);
  const live = $derived(app.engine?.active.find((a) => {
    const s = parseSession(a.name);
    return s.user.toLowerCase() === userKey && s.platform.toLowerCase() === platKey;
  }) ?? null);

  let data = $state<ModelStats | null>(null);
  let vids = $state<Vid[]>([]);
  let loading = $state(true);

  $effect(() => {
    const k = key;
    data = null; vids = []; loading = true;
    if (!k) return;
    const user = k.split("::")[1];
    Promise.all([
      get<StatsResponse>(`/library/stats?model=${encodeURIComponent(k)}`).then((r) => { if (app.model === k) data = r.models[0] ?? null; }).catch(() => {}),
      get<{ items: Vid[] }>(`/library/list?q=${encodeURIComponent(user)}&limit=24&sort=date_desc`)
        .then((r) => { if (app.model === k) vids = r.items.filter((v) => (v.user ?? "").toLowerCase() === user && (v.platform ?? "").toLowerCase() === k.split("::")[0]); })
        .catch(() => {}),
    ]).finally(() => { if (app.model === k) loading = false; });
  });

  // ---------- perfil público (de la plataforma, con caché en el motor)
  let prof = $state<Profile | null>(null);
  let profBusy = $state(false);
  let aboutOpen = $state(false);
  async function loadProfile(refresh = false) {
    const k = key;
    if (!k || !["chaturbate", "stripchat"].includes(k.split("::")[0])) { prof = null; return; }
    profBusy = true;
    const u = m?.user ?? k.split("::")[1];
    const r = await get<Profile>(`/api/profile?model=${encodeURIComponent(k)}&user=${encodeURIComponent(u)}${refresh ? "&refresh=1" : ""}`)
      .catch(() => ({ ok: false, msg: "Sin conexión con el motor." }) as Profile);
    if (app.model !== k) return;
    profBusy = false;
    if (r.ok || !prof) prof = r;
    if (refresh && !r.ok) report({ ok: false, msg: r.msg ?? "No se pudo actualizar el perfil." });
    else if (refresh && r.stale) report({ ok: false, msg: r.msg ?? "No se pudo actualizar; se muestra el guardado." });
  }
  $effect(() => {
    void key;
    untrack(() => { prof = null; aboutOpen = false; loadProfile(); });
  });
  const avatarSrc = $derived(prof?.ok && prof.fetched_at ? url(`/api/profile/avatar?model=${encodeURIComponent(key)}&user=${encodeURIComponent(m?.user ?? userKey ?? "")}&t=${Math.floor(prof.fetched_at)}`) : null);
  let avatarFailed = $state(false);
  $effect(() => { void avatarSrc; avatarFailed = false; });
  const fmtNum = (n: number) => n.toLocaleString("es-ES");
  const ago = (t?: number) => {
    if (!t) return "";
    const s = Date.now() / 1000 - t;
    return s < 3600 ? `hace ${Math.max(1, Math.round(s / 60))} min` : s < 86400 ? `hace ${Math.round(s / 3600)} h` : `hace ${Math.round(s / 86400)} días`;
  };
  const lastBroadcast = $derived.by(() => {
    const v = prof?.last_broadcast;
    if (!v) return null;
    const d = new Date(v);
    return isNaN(d.getTime()) ? null : d.toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  });

  const user = $derived(m?.user ?? data?.user ?? userKey ?? "");
  const plat = $derived(platformName(m?.platform ?? data?.platform ?? platKey ?? ""));
  const DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
  const pad = (h: number) => String(h % 24).padStart(2, "0") + ":00";
  const hourLabels = Array.from({ length: 24 }, (_, i) => String(i));
  const bestWindow = $derived.by(() => {
    if (!data || !data.seconds) return null;
    let best = 0, at = 0;
    for (let h = 0; h < 24; h++) {
      const s = data.hours[h] + data.hours[(h + 1) % 24] + data.hours[(h + 2) % 24];
      if (s > best) { best = s; at = h; }
    }
    return { from: pad(at), to: pad(at + 3), share: Math.round((best / data.seconds) * 100) };
  });
  const bestDay = $derived(data && data.seconds ? DAYS[data.weekdays.indexOf(Math.max(...data.weekdays))] : null);

  const stateCls = (s: string) => ({ Grabando: "live", "En espera (límite)": "wait", "No grabable": "blocked", Pausado: "paused" })[s] ?? "";
  const initials = (u: string) => u.replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?";
  const hue = (u: string) => [...u].reduce((a, c) => a + c.charCodeAt(0) * 7, 0) % 360;
  async function act(action: string, extra: Record<string, unknown> = {}) {
    if (!m) return;
    report(await post("/api/model", { action, platform: m.platform, username: m.user, ...extra }));
  }
  const backLabel = $derived(({ live: "Directo", library: "Biblioteca", render: "Renderizado", stats: "Estadísticas", system: "Sistema", settings: "Ajustes", model: "Directo" } as Record<string, string>)[app.back]);
</script>

<div class="page">
  <button class="ghost back" onclick={() => go(app.back === "model" ? "live" : app.back)}><Icon name="back" size={15} />{backLabel}</button>

  <div class="prof">
    {#if live?.thumb}<img class="av live" src={url(live.thumb)} alt="" />
    {:else if avatarSrc && !avatarFailed}<img class="av" src={avatarSrc} alt="" onerror={() => (avatarFailed = true)} />
    {:else}<span class="av" class:live={!!live} style:--h={hue(user)}>{initials(user)}</span>{/if}
    <div class="grow">
      <h1 class="row">{user} {#if plat}<span class="plat-tag {plat.toLowerCase()}">{plat}</span>{/if}</h1>
      {#if prof?.display_name && prof.display_name.toLowerCase() !== user.toLowerCase()}<div class="dname">{prof.display_name}</div>{/if}
      <div class="meta">
        {#if m}<span class="pill {stateCls(m.state)}">{m.state === "En pausa" ? "Sin vigilar" : m.state}</span>{:else}<span class="pill">Ya no está en tu lista</span>{/if}
        {#if live}<span class="num">{live.media} · <span class="age {ageLevel(live.age)}">último dato hace {age(live.age)}</span></span>{/if}
        {#if data}<span>Grabando desde el {data.first} · última vez {since(data.last_epoch)}</span>{/if}
      </div>
      {#if m?.reason}<div class="reason">{m.reason}</div>{/if}
    </div>
    {#if m}
      <div class="acts">
        {#if live}<button class="primary" onclick={() => watchLive(live.name)}><Icon name="eye" size={15} />Ver en directo</button>{/if}
        <div class="seg" title="Prioridad: con límite de grabaciones, las de prioridad alta pasan delante">
          <button class:on={m.priority === 0} onclick={() => act("priority", { value: 0 })}>Baja</button>
          <button class:on={(m.priority ?? 1) === 1} onclick={() => act("priority", { value: 1 })}>Normal</button>
          <button class:on={m.priority === 2} onclick={() => act("priority", { value: 2 })}>Alta</button>
        </div>
        <button class:on-bell={m.notify} onclick={() => act("notify")} title="Aviso de Windows cuando se conecte"><Icon name="bell" size={15} />{m.notify ? "Aviso activado" : "Avisarme"}</button>
        <button onclick={() => act("pause")}><Icon name={m.paused ? "play" : "pause"} size={15} />{m.paused ? "Reanudar" : "Pausar"}</button>
        <ModelMenu {m} />
      </div>
    {/if}
  </div>

  {#if prof?.ok}
    <section class="profile">
      <div class="pgrid">
        {#if prof.followers != null}<div><small>Seguidores</small><b class="num">{fmtNum(prof.followers)}</b></div>{/if}
        {#if prof.age}<div><small>Edad</small><b>{prof.age} años</b></div>{/if}
        {#if prof.location}<div><small>Zona</small><b>{prof.location}</b></div>{/if}
        {#if prof.languages?.length}<div><small>Idiomas</small><b>{prof.languages.join(", ")}</b></div>{/if}
        {#if lastBroadcast}<div><small>Última emisión</small><b>{lastBroadcast}</b></div>{/if}
      </div>
      {#if prof.status_text}<p class="status">«{prof.status_text}»</p>{/if}
      {#if prof.about}
        <p class="about" class:open={aboutOpen}>{prof.about}</p>
        {#if prof.about.length > 280}<button class="ghost sm" onclick={() => (aboutOpen = !aboutOpen)}>{aboutOpen ? "Ver menos" : "Ver más"}</button>{/if}
      {/if}
      {#if prof.interests?.length}
        <div class="tags"><small>{prof.interests_label ?? "Intereses"}</small>{#each prof.interests as t}<span>{t}</span>{/each}</div>
      {/if}
      <div class="pfoot">
        <span class="faint small">Datos públicos de su perfil en {plat} · {prof.cached ? `guardados ${ago(prof.fetched_at)}` : "recién descargados"}{prof.stale ? " (no se pudo actualizar)" : ""}</span>
        <span class="grow"></span>
        {#if prof.room_url}<button class="ghost sm" onclick={() => openUrl(prof!.room_url!)}><Icon name="external" size={14} />Abrir su sala</button>{/if}
        <button class="ghost sm" disabled={profBusy} onclick={() => loadProfile(true)}><Icon name="refresh" size={14} />{profBusy ? "Actualizando…" : "Actualizar perfil"}</button>
      </div>
    </section>
  {:else if profBusy}
    <div class="faint small pload">Buscando su perfil público…</div>
  {:else if prof && !prof.ok}
    <div class="faint small pload">Perfil: {prof.msg} <button class="ghost sm" onclick={() => loadProfile(true)}>Reintentar</button></div>
  {/if}

  {#if loading}
    <div class="empty">Cargando…</div>
  {:else if !data}
    <div class="empty">Todavía no hay vídeos de {user} en la Biblioteca.</div>
  {:else}
    <div class="facts">
      <div><small>Grabado</small><b>{hm(data.seconds)}</b></div>
      <div><small>Vídeos</small><b>{data.count} · {data.size}</b></div>
      <div><small>Duración media</small><b>{data.avg}</b></div>
      <div><small>Suele estar en directo</small><b>{bestWindow ? `${bestWindow.from}–${bestWindow.to}` : "—"}</b></div>
    </div>
    {#if bestWindow}
      <p class="insight"><Icon name="chart" size={15} /><span>El {bestWindow.share} % de lo grabado cae entre las <b>{bestWindow.from}</b> y las <b>{bestWindow.to}</b>{#if bestDay}, sobre todo los <b>{bestDay.toLowerCase()}{bestDay.endsWith("s") ? "" : "s"}</b>{/if}.</span></p>
    {/if}
    <div class="charts">
      <section class="chart"><h3>Por hora del día</h3>
        <BarChart values={data.hours} labels={hourLabels} tickEvery={3} format={hm} tipLabel={(_, i) => `${pad(i)} – ${pad(i + 1)}`} height={110} /></section>
      <section class="chart"><h3>Por día de la semana</h3>
        <BarChart values={data.weekdays} labels={["L", "M", "X", "J", "V", "S", "D"]} format={hm} tipLabel={(_, i) => DAYS[i]} height={110} /></section>
    </div>
  {/if}

  {#if vids.length}
    <h2 class="sec">Sus vídeos <span class="c">{data?.count ?? vids.length}</span><span class="line"></span>
      <button class="ghost sm" onclick={() => showModelVideos(user)}>Ver todos en la Biblioteca<Icon name="chevron" size={14} /></button></h2>
    <div class="grid">
      {#each vids as v, i (v.p)}
        <button class="vc" onclick={() => openPlayer(vids, i)} title="Reproducir">
          <span class="im"><img loading="lazy" src={url(`/library/thumb?p=${encodeURIComponent(v.p)}`)} alt="" />
            {#if v.seen === false}<span class="new">NUEVO</span>{/if}<span class="dur num">{v.duration}</span>
            <span class="play"><span><Icon name="play" size={18} /></span></span></span>
          <span class="m">{v.date} · {v.size}{#if v.fav} · <span class="fav">favorito</span>{/if}</span>
        </button>
      {/each}
    </div>
  {/if}
</div>

<style>
  .back { color: var(--muted); padding: 4px 8px 4px 4px; margin-bottom: 14px; }
  .prof { display: flex; gap: 18px; align-items: center; margin-bottom: 20px; flex-wrap: wrap; }
  .av { width: 72px; height: 72px; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; font-size: 22px; font-weight: 700; color: hsl(var(--h) 45% 82%); background: hsl(var(--h) 28% 22%); object-fit: cover; box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px #3a414d; }
  .av.live { box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--live); }
  .prof h1 { font-size: 26px; gap: 10px; }
  .meta { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; color: var(--muted); font-size: 13.5px; margin-top: 6px; }
  .reason { margin-top: 6px; color: #d3c5ff; font-size: 13px; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: #ffb3bb; }
  .acts { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }
  .on-bell { color: var(--amber); border-color: rgba(242, 178, 69, .45); }
  .facts { display: flex; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); margin-bottom: 14px; }
  .facts div { flex: 1; padding: 12px 16px; border-left: 1px solid var(--line); min-width: 0; }
  .facts div:first-child { border-left: 0; }
  .facts small { color: var(--faint); font-size: 12.5px; display: block; }
  .facts b { font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .insight { display: flex; gap: 8px; align-items: flex-start; margin: 0 0 14px; padding: 9px 12px; border-radius: 9px; background: #151d36; border: 1px solid rgba(123, 155, 255, .3); color: #d5defc; font-size: 13.5px; }
  .insight :global(svg) { flex-shrink: 0; margin-top: 2px; color: var(--accent); }
  .charts { display: grid; grid-template-columns: 1.5fr 1fr; gap: 14px; }
  .chart { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px 12px; min-width: 0; }
  .chart h3 { margin: 0 0 12px; font-size: 14px; font-weight: 600; }
  .sec .ghost { margin-left: 4px; font-size: 12.5px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px 14px; }
  .vc { display: flex; flex-direction: column; align-items: stretch; gap: 6px; padding: 0; background: transparent; border: 0; text-align: left; font-weight: 400; }
  .vc:hover { background: transparent; }
  .im { position: relative; aspect-ratio: 16/9; border-radius: 9px; overflow: hidden; background: #07090d; outline: 1px solid rgba(255,255,255,.04); }
  .vc:hover .im, .vc:focus-visible .im { outline: 2px solid var(--accent); }
  .im img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .dur { position: absolute; right: 7px; bottom: 7px; font-size: 11.5px; font-weight: 600; padding: 0 6px; border-radius: 5px; background: rgba(0,0,0,.75); }
  .new { position: absolute; left: 7px; bottom: 7px; font-size: 11px; font-weight: 700; padding: 0 6px; border-radius: 5px; background: var(--accent); color: #0d1430; }
  .play { position: absolute; inset: 0; display: grid; place-items: center; opacity: 0; transition: opacity .15s; background: rgba(0,0,0,.28); }
  .play > span { width: 42px; height: 42px; border-radius: 50%; background: rgba(255,255,255,.93); color: #111; display: grid; place-items: center; }
  .vc:hover .play { opacity: 1; }
  .m { color: var(--faint); font-size: 12.5px; }
  .fav { color: #fbbf24; }
  .dname { color: var(--muted); font-size: 14px; margin-top: 2px; }
  .profile { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px 10px; margin-bottom: 16px; }
  .pgrid { display: flex; flex-wrap: wrap; gap: 10px 32px; }
  .pgrid small { display: block; color: var(--faint); font-size: 12.5px; }
  .pgrid b { font-weight: 600; }
  .status { margin: 12px 0 0; color: #d5defc; font-size: 13.5px; }
  .about { margin: 12px 0 2px; white-space: pre-wrap; line-height: 1.55; color: #cfd5df; max-width: 80ch; display: -webkit-box; -webkit-line-clamp: 5; line-clamp: 5; -webkit-box-orient: vertical; overflow: hidden; }
  .about.open { display: block; }
  .tags { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 12px; }
  .tags small { color: var(--faint); font-size: 12.5px; margin-right: 4px; }
  .tags span { font-size: 12.5px; padding: 1px 9px; border-radius: 99px; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }
  .pfoot { display: flex; align-items: center; gap: 6px; margin-top: 12px; padding-top: 8px; border-top: 1px solid var(--line); flex-wrap: wrap; }
  .pload { margin: -6px 0 16px; display: flex; align-items: center; gap: 8px; }
  @media (max-width: 1000px) { .charts { grid-template-columns: 1fr; } }
</style>
