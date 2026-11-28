<script lang="ts">
  import { app, confirmDialog, openMosaic, openPlayer, openSheet, report, toast } from "../store.svelte";
  import { SvelteSet } from "svelte/reactivity";
  import { get, post, url, type Model } from "../api";
  import { age, ageLevel, platformName } from "../format";
  import Icon from "../Icon.svelte";

  const e = $derived(app.engine!);
  let raw = $state("");
  let platform = $state("Chaturbate");
  let adding = $state(false);
  let filter = $state(sessionStorage.getItem("sr_filter") ?? "");
  $effect(() => sessionStorage.setItem("sr_filter", filter));

  const order = ["Chaturbate", "Stripchat", "AmateurTV", "CamSoda"];
  const groups = $derived.by(() => {
    const q = filter.trim().toLowerCase();
    const map = new Map<string, Model[]>();
    for (const m of e.models) {
      if (q && !m.user.toLowerCase().includes(q)) continue;
      const p = platformName(m.platform);
      if (!map.has(p)) map.set(p, []);
      map.get(p)!.push(m);
    }
    const rank = (s: string) => ({ Grabando: 0, "En espera (límite)": 1, "No grabable": 1, Vigilando: 2, "En pausa": 2, "Fuera del modo solo": 3, Pausado: 4 })[s] ?? 2;
    for (const list of map.values())
      list.sort((a, b) => Number(b.focus) - Number(a.focus) || rank(a.state) - rank(b.state) || b.priority - a.priority || a.user.localeCompare(b.user));
    return [...map.entries()].sort((a, b) => (order.indexOf(a[0]) + 99) % 99 - (order.indexOf(b[0]) + 99) % 99);
  });

  async function toggle() {
    if (e.recording.enabled) {
      const n = e.recording.active_count;
      const ok = await confirmDialog(
        "¿Detener la vigilancia?",
        n ? `Se cerrarán ${n} grabación(es) en curso; lo grabado pasará a renderizarse.` : "Dejarán de comprobarse los canales.",
        { ok: "Detener", danger: true },
      );
      if (!ok) return;
    }
    report(await post("/api/recording", { action: e.recording.enabled ? "stop" : "start" }));
  }

  async function add(ev: SubmitEvent) {
    ev.preventDefault();
    if (!raw.trim()) return;
    adding = true;
    const res = await post("/api/models/add", { raw, platform });
    adding = false;
    report(res);
    if (res.ok) raw = "";
  }

  const focus = $derived(e.recording.focus ?? []);
  const focusNames = $derived(
    focus.map((k) => e.models.find((m) => m.key === k)?.user ?? k.split("::")[1]).join(", "),
  );

  async function clearFocus() {
    report(await post("/api/model", { action: "focus_clear" }));
  }

  // Prioridad: normal -> alta -> baja -> normal
  const prioNext = (p: number) => (p === 1 ? 2 : p === 2 ? 0 : 1);
  const prioInfo = (p: number) =>
    p === 2 ? { icon: "prio-high", label: "Prioridad alta" } : p === 0 ? { icon: "prio-low", label: "Prioridad baja" } : { icon: "prio-normal", label: "Prioridad normal" };
  async function setPriority(m: Model) {
    report(await post("/api/model", { action: "priority", platform: m.platform, username: m.user, value: prioNext(m.priority ?? 1) }));
  }

  // ---------- mosaico: ver varios directos a la vez
  const MAX_TILES = 4;
  let picking = $state(false);
  const picked = new SvelteSet<string>();
  function togglePick(name: string) {
    if (picked.has(name)) picked.delete(name);
    else if (picked.size >= MAX_TILES) toast(`Como máximo ${MAX_TILES} a la vez.`, "warn");
    else picked.add(name);
  }
  function startPicking() { picking = true; picked.clear(); }
  function stopPicking() { picking = false; picked.clear(); }
  function launchMosaic() {
    const names = [...picked];
    if (names.length < 2) { toast("Elige al menos 2 directos.", "warn"); return; }
    openMosaic(names.map((n) => ({ name: n, ...parseSession(n) })));
    stopPicking();
  }

  async function act(m: Model, action: "pause" | "notify" | "remove" | "focus") {
    if (action === "remove") {
      const ok = await confirmDialog(`¿Quitar a ${m.user}?`, `Se quitará de ${m.source}. Los vídeos ya grabados no se borran.`, { ok: "Quitar", danger: true });
      if (!ok) return;
    }
    report(await post("/api/model", { action, platform: m.platform, username: m.user }));
  }

  // "usuario-Plataforma-fecha" -> { user, platform }
  const parseSession = (name: string) => {
    const m = name.match(/^(.+)-(Chaturbate|Stripchat|AmateurTV|CamSoda)-\d{4}-/i);
    return m ? { user: m[1], platform: m[2] } : { user: name, platform: "" };
  };

  // Grabando ahora: por orden alfabético del nombre (sin distinguir mayúsculas) y luego por plataforma
  const activeSorted = $derived(
    [...e.active].sort((a, b) => {
      const x = parseSession(a.name), y = parseSession(b.name);
      return x.user.localeCompare(y.user, "es", { sensitivity: "base" }) || x.platform.localeCompare(y.platform) || a.name.localeCompare(b.name);
    }),
  );

  // Ver la emisión en directo en el reproductor (mpv), sin parar la grabación
  async function watchLive(name: string) {
    const info = parseSession(name);
    type Live = { ok: boolean; msg?: string; url?: string; user_agent?: string; referrer?: string };
    const res: Live = await get<Live>(`/api/live?name=${encodeURIComponent(name)}`)
      .catch(() => ({ ok: false, msg: "No se pudo contactar con el motor." }));
    if (!res.ok || !res.url) { toast(res.msg || "No se pudo abrir el directo.", "warn"); return; }
    openPlayer([{ p: "live:" + name, name, user: info.user, platform: info.platform,
                  live: { url: res.url, user_agent: res.user_agent, referrer: res.referrer } }], 0);
  }

  const badge = (s: string) => ({ Grabando: "live", Pausado: "paused", "No grabable": "blocked", "Fuera del modo solo": "out", "En espera (límite)": "wait" })[s] ?? "idle";
</script>

<header class="head">
  <h1>Grabación</h1>
</header>

<section class="control card" class:on={e.recording.enabled}>
  <div class="grow">
    <div class="ctl-title"><span class="dot"></span>{e.recording.enabled ? "Vigilancia y grabación activas" : "Vigilancia y grabación detenidas"}</div>
    <div class="muted">
      {#if e.recording.enabled && focus.length}
        Modo solo: comprobando {focus.length} de {e.recording.total_models} canales · {e.recording.active_count} grabando ahora
      {:else if e.recording.enabled}
        Comprobando {e.recording.total_models} canales · {e.recording.active_count}{e.recording.limit ? ` de ${e.recording.limit}` : ""} grabando ahora{e.recording.waiting ? ` · ${e.recording.waiting} en espera por el límite` : ""}
      {:else}
        No se comprueba ningún canal. El renderizado sigue funcionando{e.recording.active_count ? ` · ${e.recording.active_count} grabación(es) cerrándose` : ""}.
      {/if}
    </div>
  </div>
  <button class={e.recording.enabled ? "danger" : "success"} onclick={toggle}>
    <Icon name={e.recording.enabled ? "stop" : "rec"} />
    {e.recording.enabled ? "Detener" : "Iniciar vigilancia"}
  </button>
</section>

{#if focus.length}
  <div class="focus-banner">
    <Icon name="target" />
    <span class="grow"><b>Modo solo</b> · solo se vigila a <b>{focusNames}</b>. Las demás no se comprueban (las grabaciones que ya estaban en marcha terminan normalmente).</span>
    <button onclick={clearFocus}>Volver a todas</button>
  </div>
{/if}

{#if e.recording.disk_warning}
  <div class="warn-banner"><Icon name="alert" />{e.recording.disk_warning}</div>
{/if}

<form class="add card" onsubmit={add}>
  <Icon name="plus" />
  <input class="grow" type="text" placeholder="Pega un enlace (https://chaturbate.com/usuario) o escribe un usuario" bind:value={raw} />
  <select bind:value={platform} title="Plataforma si escribes solo el usuario">
    {#each order as p}<option>{p}</option>{/each}
  </select>
  <button class="primary" type="submit" disabled={adding || !raw.trim()}>Añadir</button>
</form>

<div class="rec-head">
  <h2 class="section-title">Grabando ahora <span class="pill">{e.active.length}</span></h2>
  {#if picking}
    <span class="muted small">Elige hasta {MAX_TILES} directos ({picked.size} elegidos)</span>
    <span class="grow"></span>
    <button class="primary" onclick={launchMosaic} disabled={picked.size < 2}><Icon name="grid" size={16} />Ver {picked.size || ""} a la vez</button>
    <button class="ghost" onclick={stopPicking}>Cancelar</button>
  {:else if e.active.length >= 2}
    <span class="grow"></span>
    <button class="ghost" onclick={startPicking} title="Ver varios directos a la vez en mosaico"><Icon name="grid" size={16} />Ver varios a la vez</button>
  {/if}
</div>
{#if e.active.length}
  <div class="rec-grid">
    {#each activeSorted as r (r.name)}
      {@const info = parseSession(r.name)}
      <article class="rec card" class:picking class:picked={picked.has(r.name)}>
        <div class="thumb">
          {#if picking}<button class="pick" onclick={() => togglePick(r.name)} aria-label="Elegir para el mosaico">{#if picked.has(r.name)}<span class="pick-n">{[...picked].indexOf(r.name) + 1}</span>{/if}</button>{/if}
          {#if r.thumb}<img src={url(r.thumb)} alt="" />{:else}<span class="faint">Sin imagen todavía</span>{/if}
          <span class="live-tag"><span class="dot"></span>EN DIRECTO</span>
          <button class="watch" onclick={() => watchLive(r.name)} title="Ver la emisión en directo (la grabación sigue)"><Icon name="play" size={16} />Ver en directo</button>
        </div>
        <div class="rec-info">
          <div class="row rec-title">
            <button class="link ellipsis rec-name" title="Ver la ficha de {info.user}" onclick={() => info.platform && openSheet(`${info.platform.toLowerCase()}::${info.user.toLowerCase()}`)}>{info.user}</button>
            {#if info.platform}<span class="plat-tag {info.platform.toLowerCase()}">{info.platform}</span>{/if}
          </div>
          <div class="row muted small">
            <span>{r.media}</span><span>·</span><span>{r.mb.toFixed(0)} MB</span>
            <span class="grow"></span>
            <span class="age {ageLevel(r.age)}" title="Último segmento recibido">{age(r.age)}</span>
          </div>
        </div>
      </article>
    {/each}
  </div>
{:else}
  <div class="empty card">Ninguna grabación en curso.</div>
{/if}

<div class="models-head">
  <h2 class="section-title">Modelos <span class="pill">{e.models.length}</span></h2>
  <div class="search"><Icon name="search" size={16} /><input type="search" placeholder="Buscar modelo…" bind:value={filter} /></div>
</div>

{#each groups as [plat, list] (plat)}
  <h3 class="plat">{plat} <span class="faint">{list.length}</span></h3>
  <div class="models">
    {#each list as m (m.key)}
      <div class="model" class:paused={m.paused} class:out={focus.length && !m.focus} class:focused={m.focus}>
        {#if m.thumb}<img class="mthumb" src={url(m.thumb)} alt="" />{/if}
        <div class="grow">
          <button class="link ellipsis mname" title="Ver la ficha de {m.user}" onclick={() => openSheet(m.key)}>{m.user}</button>
          <div class="faint small ellipsis">{m.source}</div>
        </div>
        <div class="mright">
          <span class="pill {badge(m.state)}" title={m.reason ?? ""}>{m.state}</span>
          <div class="row actions">
            <button class="ghost prio-btn p{m.priority ?? 1}" title="{prioInfo(m.priority ?? 1).label} (clic para cambiar). Con límite de grabaciones, las de prioridad alta pasan por delante." onclick={() => setPriority(m)}><Icon name={prioInfo(m.priority ?? 1).icon} size={16} /></button>
            <button class="ghost focus-btn" class:on={m.focus} title={m.focus ? "Quitar del modo solo" : focus.length ? "Añadir al modo solo" : "Seguir solo a esta modelo (las demás dejan de vigilarse)"} onclick={() => act(m, "focus")}><Icon name="target" size={16} /></button>
            <button class="ghost" class:on={m.notify} title={m.notify ? "Quitar aviso" : "Avisarme cuando se conecte"} onclick={() => act(m, "notify")}><Icon name="bell" size={16} /></button>
            <button class="ghost" title={m.paused ? "Reanudar" : "Pausar solo este modelo"} onclick={() => act(m, "pause")}><Icon name={m.paused ? "play" : "pause"} size={16} /></button>
            <button class="ghost danger-hover" title="Quitar de la lista" onclick={() => act(m, "remove")}><Icon name="trash" size={16} /></button>
          </div>
        </div>
      </div>
    {/each}
  </div>
{:else}
  <div class="empty">No hay modelos que coincidan.</div>
{/each}

<style>
  .head { margin-bottom: 16px; }
  .control { display: flex; align-items: center; gap: 16px; margin-bottom: 14px; border-left: 3px solid var(--faint); }
  .control.on { border-left-color: var(--red); }
  .ctl-title { display: flex; align-items: center; gap: 10px; font-weight: 650; font-size: 1.05rem; margin-bottom: 3px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--faint); display: inline-block; }
  .control.on .dot { background: var(--red); animation: pulse 1.6s infinite; }
  @keyframes pulse { 50% { box-shadow: 0 0 0 6px rgba(239,68,68,.15); } }
  .control button { padding: 10px 18px; font-size: .95rem; }
  .warn-banner { display: flex; gap: 10px; align-items: center; padding: 10px 14px; border-radius: 10px; background: #2a1c0c; border: 1px solid #8a5a17; color: #fcd34d; margin-bottom: 14px; }
  .add { display: flex; align-items: center; gap: 10px; padding: 10px 12px; margin-bottom: 22px; color: var(--muted); }
  .add input { color: var(--text); }
  .section-title { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; }
  .rec-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; margin-bottom: 26px; }
  .rec { padding: 0; overflow: hidden; }
  .thumb { aspect-ratio: 16/9; background: #07090d; display: grid; place-items: center; position: relative; }
  .thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .live-tag { position: absolute; top: 8px; left: 8px; display: flex; gap: 6px; align-items: center; font-size: .68rem; font-weight: 800; letter-spacing: .06em; background: rgba(0,0,0,.65); padding: 3px 8px; border-radius: 6px; }
  .live-tag .dot { width: 7px; height: 7px; background: var(--red); }
  .watch { position: absolute; right: 8px; bottom: 8px; padding: 5px 10px; font-size: .78rem; font-weight: 650; background: rgba(0,0,0,.7); border-color: rgba(255,255,255,.25); opacity: 0; transition: opacity .15s; }
  .rec:hover .watch { opacity: 1; }
  .watch:hover { background: var(--accent-2); border-color: var(--accent); }
  .rec-info { padding: 10px 12px; }
  .rec-title { margin-bottom: 3px; gap: 8px; }
  .rec-name { font-weight: 650; min-width: 0; }
  .small { font-size: .8rem; }
  .age.ok { color: #86efac; }
  .age.warn { color: #fcd34d; }
  .age.bad { color: #fca5a5; font-weight: 700; }
  .models-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 6px; }
  .search { display: flex; align-items: center; gap: 6px; color: var(--muted); }
  .search input { width: 220px; }
  .plat { font-size: .78rem; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); margin: 18px 0 8px; display: flex; gap: 8px; }
  .models { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 8px; }
  .model { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 9px; background: var(--panel); border: 1px solid var(--border); min-width: 0; }
  .model.paused, .model.out { opacity: .5; }
  .model.out:hover { opacity: 1; }
  .model.focused { border-color: rgba(59, 130, 246, .6); box-shadow: inset 3px 0 0 var(--accent); }
  .focus-btn.on { color: #60a5fa !important; }
  .focus-banner { display: flex; gap: 10px; align-items: center; padding: 10px 14px; border-radius: 10px; background: #13223b; border: 1px solid rgba(59, 130, 246, .5); color: #cfe0fb; margin-bottom: 14px; }
  .focus-banner :global(svg) { color: #60a5fa; flex-shrink: 0; }
  .focus-banner button { flex-shrink: 0; }
  .model.paused:hover { opacity: 1; }
  .prio-btn.p1 { color: var(--faint); }
  .prio-btn.p2 { color: #fbbf24 !important; }
  .prio-btn.p0 { color: #94a3b8 !important; }
  .rec-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
  .rec-head .section-title { margin: 0; }
  .pick { position: absolute; inset: 0; z-index: 3; background: transparent; border: 0; border-radius: 0; padding: 0; cursor: pointer; }
  .pick:hover { background: rgba(59,130,246,.12); }
  .rec.picked { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent); }
  .pick-n { position: absolute; top: 8px; right: 8px; width: 26px; height: 26px; border-radius: 50%; background: var(--accent); color: #fff; font-weight: 800; display: grid; place-items: center; }
  .rec.picking .watch { display: none; }
  .mthumb { width: 96px; aspect-ratio: 16/9; object-fit: cover; border-radius: 6px; flex-shrink: 0; }
  .mname { font-weight: 600; display: block; max-width: 100%; }
  .mright { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; flex-shrink: 0; }
  .actions { gap: 0; }
</style>
