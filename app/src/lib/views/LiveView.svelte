<script lang="ts">
  import { onMount, tick } from "svelte";
  import { app, openSheet, parseSession, report, toast } from "../store.svelte";
  import { get, post, url, type Model, type StatsResponse } from "../api";
  import { age, ageLevel, platformName, since } from "../format";
  import Icon from "../Icon.svelte";
  import LiveViewer from "../LiveViewer.svelte";
  import ModelMenu from "../ModelMenu.svelte";

  const e = $derived(app.engine!);
  let viewer: LiveViewer | undefined = $state();
  let watching = $state<string[]>([]);

  // ---------- filtros
  type F = "all" | "rec" | "online" | "offline" | "paused";
  let filter = $state<F>((sessionStorage.getItem("sr_live_f") as F) ?? "all");
  let q = $state(sessionStorage.getItem("sr_filter") ?? "");
  let plat = $state(sessionStorage.getItem("sr_live_p") ?? "");
  let order = $state<"prio" | "name">((sessionStorage.getItem("sr_live_o") as "prio" | "name") ?? "prio");
  $effect(() => {
    sessionStorage.setItem("sr_live_f", filter);
    sessionStorage.setItem("sr_filter", q);
    sessionStorage.setItem("sr_live_p", plat);
    sessionStorage.setItem("sr_live_o", order);
  });

  const match = (m: { user: string; platform: string }) =>
    (!q.trim() || m.user.toLowerCase().includes(q.trim().toLowerCase())) && (!plat || m.platform.toLowerCase() === plat);
  const byOrder = (a: Model, b: Model) =>
    order === "name" ? a.user.localeCompare(b.user, "es", { sensitivity: "base" })
      : (b.priority ?? 1) - (a.priority ?? 1) || a.user.localeCompare(b.user, "es", { sensitivity: "base" });

  const modelOf = (name: string) => {
    const s = parseSession(name);
    return e.models.find((m) => m.user.toLowerCase() === s.user.toLowerCase() && platformName(m.platform).toLowerCase() === s.platform.toLowerCase());
  };
  const ONLINE = ["En espera (límite)", "No grabable"];
  const recAll = $derived(e.active.map((r) => ({ r, s: parseSession(r.name), m: modelOf(r.name) })));
  const onlineAll = $derived(e.models.filter((m) => ONLINE.includes(m.state)));
  const offlineAll = $derived(e.models.filter((m) => !m.paused && m.state !== "Grabando" && !ONLINE.includes(m.state)));
  const pausedAll = $derived(e.models.filter((m) => m.paused));

  const recList = $derived(
    recAll.filter((x) => match({ user: x.s.user, platform: x.s.platform }))
      .sort((a, b) => (order === "prio" ? (b.m?.priority ?? 1) - (a.m?.priority ?? 1) : 0) || a.s.user.localeCompare(b.s.user, "es", { sensitivity: "base" })),
  );
  const onlineList = $derived(onlineAll.filter(match).sort(byOrder));
  const offlineList = $derived(offlineAll.filter(match).sort(byOrder));
  const pausedList = $derived(pausedAll.filter(match).sort(byOrder));
  const show = (g: F) => filter === "all" || filter === g;

  // ---------- fotos de perfil guardadas (se descargan al abrir la ficha de cada una)
  let avatars = $state(new Set<string>());
  onMount(() => {
    const load = () =>
      get<{ keys: string[] }>("/api/profile/avatars")
        .then((d) => (avatars = new Set(d.keys)))
        .catch(() => {});
    load();
    // Al volver de la ficha (o al recuperar el foco) ya puede haber foto nueva.
    const timer = setInterval(load, 30_000);
    window.addEventListener("focus", load);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", load);
    };
  });
  const avatarUrl = (m: Model) => url(`/api/profile/avatar?model=${encodeURIComponent(m.key.toLowerCase())}&user=${encodeURIComponent(m.user)}`);

  // ---------- última vez grabada (de la Biblioteca)
  let lastSeen = $state<Record<string, number>>({});
  onMount(() => {
    get<StatsResponse>("/library/stats").then((d) => {
      const map: Record<string, number> = {};
      for (const m of d.models) map[m.key.toLowerCase()] = m.last_epoch;
      lastSeen = map;
    }).catch(() => {});
  });

  // ---------- añadir modelo
  let showAdd = $state(false);
  let raw = $state("");
  let platform = $state("Chaturbate");
  let adding = $state(false);
  let addInput: HTMLInputElement | undefined = $state();
  async function openAdd() {
    showAdd = !showAdd;
    if (showAdd) { await tick(); addInput?.focus(); }
  }
  async function add(ev: SubmitEvent) {
    ev.preventDefault();
    if (!raw.trim()) return;
    adding = true;
    const res = await post("/api/models/add", { raw, platform });
    adding = false;
    report(res);
    if (res.ok) { raw = ""; showAdd = false; }
  }

  // ---------- modo solo
  const focus = $derived(e.recording.focus ?? []);
  const focusNames = $derived(focus.map((k) => e.models.find((m) => m.key === k)?.user ?? k.split("::")[1]).join(", "));

  async function setPriority(m: Model, value: number) {
    report(await post("/api/model", { action: "priority", platform: m.platform, username: m.user, value }));
  }

  // Si cambia el alto de la cabecera (formulario, avisos), los vídeos se mueven: se recolocan
  let topEl: HTMLDivElement | undefined = $state();
  $effect(() => {
    if (!topEl) return;
    const ro = new ResizeObserver(() => viewer?.sync());
    ro.observe(topEl);
    return () => ro.disconnect();
  });

  function watch(name: string) {
    viewer?.add(name);
  }

  onMount(async () => {
    await tick();
    if (app.watchRequest) { const n = app.watchRequest; app.watchRequest = null; watch(n); }
    if (app.addRequest) { app.addRequest = false; openAdd(); }
  });
  // Si llega una petición estando ya en Directo (desde el buscador o una ficha)
  $effect(() => {
    if (app.watchRequest && viewer) { const n = app.watchRequest; app.watchRequest = null; watch(n); }
    if (app.addRequest) { app.addRequest = false; if (!showAdd) openAdd(); }
  });

  const initials = (u: string) => u.replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?";
  const hue = (u: string) => [...u].reduce((a, c) => a + c.charCodeAt(0) * 7, 0) % 360;
  const mbStr = (v: number) => (v >= 1024 ? `${(v / 1024).toFixed(2)} GB` : `${v.toFixed(0)} MB`);
  const lastOf = (m: Model) => {
    const t = lastSeen[m.key.toLowerCase()];
    return t ? `grabada ${since(t)}` : "sin vídeos todavía";
  };
  const counts = $derived({ all: e.models.length, rec: e.active.length, online: onlineAll.length, offline: offlineAll.length, paused: pausedAll.length });
</script>

<div class="live" class:watching={watching.length > 0}>
  <div class="top" bind:this={topEl}>
    <div class="ph">
      <h1>Directo</h1>
      <span class="sub">
        {#if !e.recording.enabled}Vigilancia detenida · el renderizado sigue funcionando
        {:else}{focus.length ? `Modo solo: ${focus.length} de ${e.recording.total_models}` : `${e.recording.total_models} modelos`} · {e.recording.active_count}{e.recording.limit ? ` de ${e.recording.limit}` : ""} grabando{/if}
      </span>
      <div class="r">
        <label class="search"><Icon name="search" size={15} /><input type="search" placeholder="Buscar modelo" bind:value={q} /></label>
        <button class="primary" onclick={openAdd}><Icon name="plus" size={16} />Añadir modelo</button>
      </div>
    </div>

    {#if showAdd}
      <form class="add" onsubmit={add}>
        <Icon name="plus" size={16} />
        <input bind:this={addInput} class="grow" type="text" placeholder="Pega un enlace (https://chaturbate.com/usuario) o escribe un usuario" bind:value={raw} />
        <select bind:value={platform} title="Plataforma si escribes solo el usuario">
          {#each ["Chaturbate", "Stripchat", "AmateurTV", "CamSoda"] as p}<option>{p}</option>{/each}
        </select>
        <button class="primary" type="submit" disabled={adding || !raw.trim()}>Añadir</button>
        <button class="ghost" type="button" title="Cancelar" onclick={() => (showAdd = false)}><Icon name="close" size={16} /></button>
      </form>
    {/if}

    {#if focus.length}
      <div class="banner focus">
        <Icon name="target" size={16} />
        <span class="grow"><b>Modo solo</b> · solo se vigila a <b>{focusNames}</b>. Las demás no se comprueban.</span>
        <button class="sm" onclick={async () => report(await post("/api/model", { action: "focus_clear" }))}>Volver a todas</button>
      </div>
    {/if}
    {#if e.recording.disk_warning}
      <div class="banner warn"><Icon name="alert" size={16} />{e.recording.disk_warning}</div>
    {/if}

    <div class="chips">
      <button class="chip" class:on={filter === "all"} onclick={() => (filter = "all")}>Todas <span class="c">{counts.all}</span></button>
      <button class="chip" class:on={filter === "rec"} onclick={() => (filter = "rec")}><span class="sd" style:background="var(--live)"></span>Grabando <span class="c">{counts.rec}</span></button>
      <button class="chip" class:on={filter === "online"} onclick={() => (filter = "online")}><span class="sd" style:background="var(--amber)"></span>Conectadas sin grabar <span class="c">{counts.online}</span></button>
      <button class="chip" class:on={filter === "offline"} onclick={() => (filter = "offline")}><span class="sd" style:background="#5c6370"></span>Desconectadas <span class="c">{counts.offline}</span></button>
      <button class="chip" class:on={filter === "paused"} onclick={() => (filter = "paused")}>Pausadas <span class="c">{counts.paused}</span></button>
      <span class="vs"></span>
      <select bind:value={plat} class:on={plat} aria-label="Plataforma">
        <option value="">Todas las plataformas</option>
        {#each ["chaturbate", "stripchat", "amateurtv", "camsoda"] as p}<option value={p}>{platformName(p)}</option>{/each}
      </select>
      <select bind:value={order} aria-label="Orden">
        <option value="prio">Orden: prioridad</option>
        <option value="name">Orden: nombre</option>
      </select>
    </div>
  </div>

  <div class="body">
    <div class="vcol"><LiveViewer bind:this={viewer} bind:watching /></div>

    <div class="list">
      {#if show("rec")}
        <h2 class="sec">Grabando <span class="c">{recList.length}</span><span class="line"></span></h2>
        {#if recList.length}
          <div class="rec-grid">
            {#each recList as { r, s, m } (r.name)}
              <article class="rc" class:on={watching.includes(r.name)}>
                <button class="shot" onclick={() => watch(r.name)} title={watching.includes(r.name) ? "Ya está en el visor" : "Ver en directo (la grabación sigue)"}>
                  {#if r.thumb}<img src={url(r.thumb)} alt="" />{:else}<span class="nothumb">Sin imagen todavía</span>{/if}
                  <span class="lt">EN DIRECTO</span>
                  <span class="hov"><span class="vbtn"><Icon name="eye" size={15} />{watching.includes(r.name) ? "Viendo" : "Ver"}</span></span>
                </button>
                <div class="info">
                  <div class="row">
                    <button class="link ellipsis nm" onclick={() => s.platform && openSheet(`${s.platform}::${s.user}`)} title="Ficha de {s.user}">{s.user}</button>
                    {#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{s.platform}</span>{/if}
                    {#if m?.priority === 2}<span class="prio-hi" title="Prioridad alta"><Icon name="prio-high" size={14} /></span>{/if}
                    <span class="grow"></span>
                    {#if m}<ModelMenu {m} />{/if}
                  </div>
                  <div class="st num"><span>{r.media}</span><span>{mbStr(r.mb)}</span><span class="age {ageLevel(r.age)}" title="Último segmento recibido">{age(r.age)}</span></div>
                </div>
              </article>
            {/each}
          </div>
        {:else}
          <div class="none">{e.recording.enabled ? "Ninguna modelo en directo ahora mismo." : "La vigilancia está detenida: pulsa «Vigilancia detenida» abajo a la izquierda para empezar."}</div>
        {/if}
      {/if}

      {#if show("online") && onlineList.length}
        <h2 class="sec">Conectadas sin grabar <span class="c">{onlineList.length}</span><span class="line"></span></h2>
        <div class="rows">
          {#each onlineList as m (m.key)}
            <div class="orow">
              {#if avatars.has(m.key.toLowerCase())}<img class="av" src={avatarUrl(m)} alt="" loading="lazy" />{:else}<span class="av" style:--h={hue(m.user)}>{initials(m.user)}</span>{/if}
              <div class="grow">
                <div class="row"><button class="link nm ellipsis" onclick={() => openSheet(m.key)}>{m.user}</button><span class="plat-tag {m.platform.toLowerCase()}">{platformName(m.platform)}</span></div>
                <div class="why">{m.state === "No grabable" ? (m.reason ?? "No se puede grabar") : `En espera: ya hay ${e.recording.limit} grabaciones a la vez`}</div>
              </div>
              {#if m.state === "En espera (límite)" && (m.priority ?? 1) < 2}
                <button class="sm" title="Con prioridad alta pasa delante de las de menos prioridad" onclick={() => setPriority(m, 2)}><Icon name="prio-high" size={14} />Darle prioridad</button>
              {/if}
              <ModelMenu {m} />
            </div>
          {/each}
        </div>
      {/if}

      {#if show("offline")}
        <h2 class="sec">Desconectadas <span class="c">{offlineList.length}</span><span class="line"></span></h2>
        {#if offlineList.length}
          <div class="off-grid">
            {#each offlineList as m (m.key)}
              <div class="oc" class:out={m.state === "Fuera del modo solo"}>
                {#if avatars.has(m.key.toLowerCase())}<img class="av" src={avatarUrl(m)} alt="" loading="lazy" />{:else}<span class="av" style:--h={hue(m.user)}>{initials(m.user)}</span>{/if}
                <div class="t">
                  <button class="link nm ellipsis" onclick={() => openSheet(m.key)}>{m.user}</button>
                  <small><span class="plat-tag {m.platform.toLowerCase()}">{platformName(m.platform)}</span> <span class="ellipsis">{m.state === "Fuera del modo solo" ? "fuera del modo solo" : lastOf(m)}</span></small>
                </div>
                <span class="mk">
                  {#if m.priority === 2}<span class="prio-hi" title="Prioridad alta"><Icon name="prio-high" size={14} /></span>{/if}
                  {#if m.priority === 0}<span title="Prioridad baja"><Icon name="prio-low" size={14} /></span>{/if}
                  {#if m.notify}<span title="Te avisa al conectarse"><Icon name="bell" size={14} /></span>{/if}
                </span>
                <ModelMenu {m} />
              </div>
            {/each}
          </div>
        {:else}
          <div class="none">Ninguna.</div>
        {/if}
      {/if}

      {#if show("paused") && pausedList.length}
        <h2 class="sec">Pausadas <span class="c">{pausedList.length}</span><span class="line"></span></h2>
        <div class="off-grid paused">
          {#each pausedList as m (m.key)}
            <div class="oc">
              {#if avatars.has(m.key.toLowerCase())}<img class="av" src={avatarUrl(m)} alt="" loading="lazy" />{:else}<span class="av" style:--h={hue(m.user)}>{initials(m.user)}</span>{/if}
              <div class="t">
                <button class="link nm ellipsis" onclick={() => openSheet(m.key)}>{m.user}</button>
                <small><span class="plat-tag {m.platform.toLowerCase()}">{platformName(m.platform)}</span> {lastOf(m)}</small>
              </div>
              <button class="ghost" title="Reanudar" onclick={async () => report(await post("/api/model", { action: "pause", platform: m.platform, username: m.user }))}><Icon name="play" size={15} /></button>
              <ModelMenu {m} />
            </div>
          {/each}
        </div>
      {/if}

      {#if !e.models.length}
        <div class="none">Todavía no hay modelos. Pulsa «Añadir modelo» y pega el enlace de su sala.</div>
      {/if}
    </div>
  </div>
</div>

<style>
  .live { height: 100%; display: flex; flex-direction: column; min-height: 0; }
  .top { padding: 22px 28px 0; }
  .body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); }
  .vcol { display: none; }
  .list { overflow: auto; padding: 0 28px 40px; min-height: 0; }
  .watching .body { grid-template-columns: minmax(0, 1fr) 380px; gap: 20px; padding: 0 0 18px 28px; }
  .watching .vcol { display: block; min-height: 0; }
  .watching .list { padding: 0 20px 20px 0; }

  .add { display: flex; align-items: center; gap: 8px; padding: 8px 10px; margin-bottom: 14px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--accent); color: var(--muted); }
  .add input[type="text"] { background: transparent; border: 0; padding: 6px 2px; }
  .banner { display: flex; gap: 10px; align-items: center; padding: 9px 14px; border-radius: var(--radius); margin-bottom: 14px; font-size: 13.5px; }
  .banner.focus { background: #172142; border: 1px solid rgba(123, 155, 255, .45); color: #d5defc; }
  .banner.focus :global(svg) { color: var(--accent); flex-shrink: 0; }
  .banner.warn { background: #2a1f0c; border: 1px solid #8a5a17; color: #ffd38a; }

  .none { color: var(--muted); padding: 4px 2px 6px; font-size: 13.5px; }
  .nm { font-weight: 600; }
  .prio-hi { color: var(--amber); display: inline-flex; }

  .rec-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }
  .rc { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }
  .rc.on { border-color: var(--accent); }
  .shot { all: unset; cursor: pointer; display: block; position: relative; aspect-ratio: 16/9; width: 100%; background: #07090d; }
  .shot img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .nothumb { position: absolute; inset: 0; display: grid; place-items: center; color: var(--faint); font-size: 13px; }
  .lt { position: absolute; top: 9px; left: 9px; display: flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 700; letter-spacing: .05em; padding: 2px 8px; border-radius: 6px; background: rgba(0,0,0,.62); }
  .lt::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--live); }
  .hov { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(0,0,0,.35); opacity: 0; transition: opacity .15s; }
  .shot:hover .hov, .shot:focus-visible .hov { opacity: 1; }
  .vbtn { display: inline-flex; align-items: center; gap: 7px; padding: 7px 14px; border-radius: 8px; background: rgba(255,255,255,.93); color: #111; font-weight: 600; }
  .info { padding: 8px 8px 10px 12px; }
  .st { display: flex; gap: 12px; color: var(--muted); font-size: 12.5px; white-space: nowrap; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: #ffb3bb; font-weight: 600; }
  .watching .rec-grid { grid-template-columns: 1fr; gap: 8px; }
  .watching .rc { display: grid; grid-template-columns: 116px minmax(0, 1fr); }
  .watching .shot { aspect-ratio: auto; height: 100%; min-height: 66px; }
  .watching .lt, .watching .hov { display: none; }
  .watching .info { padding: 6px 6px 6px 10px; }

  .rows { display: flex; flex-direction: column; gap: 6px; }
  .orow { display: flex; align-items: center; gap: 12px; padding: 9px 10px 9px 12px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); }
  .why { color: var(--muted); font-size: 13px; }

  .av { width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; font-size: 11.5px; font-weight: 700; letter-spacing: .02em;
    color: hsl(var(--h) 45% 82%); background: hsl(var(--h) 28% 22%); }
  .off-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 8px; }
  .watching .off-grid { grid-template-columns: 1fr; }
  .oc { display: flex; align-items: center; gap: 10px; padding: 7px 4px 7px 10px; border-radius: var(--radius); border: 1px solid var(--line); background: rgba(20, 23, 28, .55); min-width: 0; }
  .oc:hover { background: var(--panel); border-color: var(--border); }
  img.av { object-fit: cover; background: #07090d; }
  .oc .av { filter: saturate(.4); opacity: .85; }
  .oc.out { opacity: .55; }
  .oc .t { flex: 1; min-width: 0; }
  .oc .t small { display: flex; align-items: center; gap: 6px; color: var(--faint); font-size: 12px; white-space: nowrap; overflow: hidden; }
  .mk { display: flex; gap: 3px; color: var(--faint); }
  .off-grid.paused .oc { opacity: .7; }
</style>
