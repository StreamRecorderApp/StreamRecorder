<script lang="ts">
  import { onMount, tick } from "svelte";
  import { SvelteSet } from "svelte/reactivity";
  import { app, confirmDialog, modelKey, openSheet, parseSession, report, samePlatform, sameUser, toast, watchLive } from "../store.svelte";
  import { get, post, url, type ActiveRec, type Model, type StatsResponse } from "../api";
  import { age, ageLevel, comparePlatforms, formatViewers, platformName, since } from "../format";
  import { i18n, stateLabel, t } from "../i18n.svelte";
  import { localeTag } from "../locales";
  import { modelMatchesLink, parseModelLink } from "../modelSearch";
  import Icon from "../Icon.svelte";
  import ModelMenu from "../ModelMenu.svelte";

  const e = $derived(app.engine!);

  // ---------- filtros
  let q = $state(sessionStorage.getItem("sr_filter") ?? "");
  let plat = $state(sessionStorage.getItem("sr_live_p") ?? "");
  let order = $state<"prio" | "name" | "platform">((sessionStorage.getItem("sr_live_o") as "prio" | "name" | "platform") ?? "platform");
  let view = $state<"cards" | "table">((() => { try { return localStorage.getItem("sr_live_view") === "table" ? "table" : "cards"; } catch { return "cards"; } })());
  function setView(v: "cards" | "table") { view = v; try { localStorage.setItem("sr_live_view", v); } catch { /* sin almacenamiento */ } }
  $effect(() => {
    sessionStorage.setItem("sr_filter", q);
    sessionStorage.setItem("sr_live_p", plat);
    sessionStorage.setItem("sr_live_o", order);
  });
  type SortKey = "model" | "platform" | "state" | "quality" | "viewers" | "priority";
  let sortKey = $state<SortKey>((() => {
    try {
      const raw = sessionStorage.getItem("sr_live_sk");
      return raw === "platform" || raw === "state" || raw === "quality" || raw === "viewers" || raw === "priority" ? raw : "model";
    } catch { return "model"; }
  })());
  let sortDir = $state<"asc" | "desc">((() => {
    try { return sessionStorage.getItem("sr_live_sd") === "desc" ? "desc" : "asc"; } catch { return "asc"; }
  })());
  $effect(() => {
    try {
      sessionStorage.setItem("sr_live_sk", sortKey);
      sessionStorage.setItem("sr_live_sd", sortDir);
    } catch { /* sin almacenamiento */ }
  });
  function setSort(key: SortKey) {
    if (sortKey === key) sortDir = sortDir === "asc" ? "desc" : "asc";
    else {
      sortKey = key;
      sortDir = key === "viewers" || key === "quality" || key === "priority" ? "desc" : "asc";
    }
  }
  const sortMark = (key: SortKey) => (sortKey === key ? (sortDir === "asc" ? "↑" : "↓") : "↕");

  const match = (m: { user: string; platform: string }) => {
    const link = parseModelLink(q);
    if (link) return modelMatchesLink(m, link);
    return (!q.trim() || m.user.toLowerCase().includes(q.trim().toLowerCase()))
      && (!plat || m.platform.toLowerCase() === plat);
  };
  const byOrder = (a: Model, b: Model) => {
    const loc = localeTag(i18n.lang);
    return order === "platform"
      ? comparePlatforms(a.platform, b.platform)
        || a.user.localeCompare(b.user, loc, { sensitivity: "base" })
      : order === "name" ? a.user.localeCompare(b.user, loc, { sensitivity: "base" })
        : (b.priority ?? 1) - (a.priority ?? 1) || a.user.localeCompare(b.user, loc, { sensitivity: "base" });
  };

  const modelOf = (name: string) => {
    const s = parseSession(name);
    return e.models.find((m) => sameUser(m.user, s.user) && samePlatform(m.platform, s.platform));
  };
  const ONLINE = ["En espera (límite)", "No grabable"];
  const activeByModel = $derived(new Map(e.active.map((r) => {
    const s = parseSession(r.name);
    return [modelKey(s.platform, s.user), r] as const;
  })));
  const recAll = $derived(e.active.map((r) => ({ r, s: parseSession(r.name), m: modelOf(r.name) })));
  const onlineAll = $derived(e.models.filter((m) => ONLINE.includes(m.state)));

  const recList = $derived(
    recAll.filter((x) => match({ user: x.s.user, platform: x.s.platform }))
      .sort((a, b) => (order === "prio" ? (b.m?.priority ?? 1) - (a.m?.priority ?? 1) : 0)
        || (order === "platform" ? a.s.platform.localeCompare(b.s.platform, localeTag(i18n.lang), { sensitivity: "base" }) : 0)
        || a.s.user.localeCompare(b.s.user, localeTag(i18n.lang), { sensitivity: "base" })),
  );
  const onlineList = $derived(onlineAll.filter(match).sort(byOrder));
  const recOf = (m: Model) => activeByModel.get(modelKey(m.platform, m.user)) ?? null;
  const isRec = (m: Model) => !!recOf(m) || m.state === "Grabando";
  const isOnline = (m: Model) => ONLINE.includes(m.state);
  const stateCls = (s: string) => ({ Grabando: "live", "En espera (límite)": "online", "No grabable": "blocked", Pausado: "paused" })[s] ?? "";
  const rowStatus = (m: Model, rec: ActiveRec | null) =>
    rec ? { label: stateLabel("Grabando"), cls: "live" }
      : isOnline(m) ? { label: t("models.online"), cls: "online" }
      : { label: stateLabel(m.state), cls: stateCls(m.state) };
  const priorityLabel = (m: Model) =>
    (m.priority ?? 1) >= 2 ? t("common.high") : (m.priority ?? 1) <= 0 ? t("common.low") : t("common.normal");
  const parseQuality = (res: string | null | undefined): number | null => {
    const m = /^(\d+)p/i.exec(String(res ?? ""));
    return m ? Number(m[1]) : null;
  };

  type TableRow = { m: Model; rec: ActiveRec | null };
  const tableRows = $derived.by(() => {
    const loc = localeTag(i18n.lang);
    const dir = sortDir === "asc" ? 1 : -1;
    const rows: TableRow[] = e.models
      .filter((m) => (isRec(m) || isOnline(m)) && match(m))
      .map((m) => ({ m, rec: recOf(m) }));
    rows.sort((a, b) => {
      let cmp = 0;
      if (sortKey === "model") {
        cmp = a.m.user.localeCompare(b.m.user, loc, { sensitivity: "base" }) * dir;
      } else if (sortKey === "platform") {
        cmp = comparePlatforms(a.m.platform, b.m.platform) * dir;
      } else if (sortKey === "state") {
        cmp = rowStatus(a.m, a.rec).label.localeCompare(rowStatus(b.m, b.rec).label, loc, { sensitivity: "base" }) * dir;
      } else {
        let av: number | null = null;
        let bv: number | null = null;
        if (sortKey === "quality") {
          av = parseQuality(a.rec?.resolution);
          bv = parseQuality(b.rec?.resolution);
        } else if (sortKey === "viewers") {
          av = a.m.viewers ?? null;
          bv = b.m.viewers ?? null;
        } else {
          av = a.m.priority ?? 1;
          bv = b.m.priority ?? 1;
        }
        if (av === null && bv === null) cmp = 0;
        else if (av === null) cmp = 1;
        else if (bv === null) cmp = -1;
        else cmp = (av - bv) * dir;
      }
      return cmp
        || a.m.user.localeCompare(b.m.user, loc, { sensitivity: "base" })
        || a.m.key.localeCompare(b.m.key);
    });
    return rows;
  });

  // Con "Orden: plataforma" cada lista se parte en secciones con el nombre de la plataforma
  type Group<T> = { platform: string; items: T[] };
  const grouped = <T,>(items: T[], of: (x: T) => string): Group<T>[] => {
    if (order !== "platform") return [{ platform: "", items }];
    const map = new Map<string, T[]>();
    for (const it of items) {
      const name = of(it);
      const arr = map.get(name);
      if (arr) arr.push(it);
      else map.set(name, [it]);
    }
    return [...map.entries()]
      .sort((a, b) => comparePlatforms(a[0], b[0]))
      .map(([platform, items]) => ({ platform, items }));
  };
  const recGroups = $derived(grouped(recList, (x) => platformName(x.s.platform || "—")));
  const onlineGroups = $derived(grouped(onlineList, (m) => platformName(m.platform)));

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
    if (!raw.trim() || adding) return;
    adding = true;
    try {
      const res = await post<{ ok: boolean; msg: string }>("/api/models/add", { raw, platform })
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      report(res);
      if (res.ok) { raw = ""; showAdd = false; }
    } finally {
      adding = false;
    }
  }

  // ---------- grabar una URL ahora (sin añadirla a la lista)
  let recordingUrl = $state(false);
  async function recordNow() {
    if (!raw.trim() || recordingUrl) return;
    recordingUrl = true;
    try {
      const res = await post<{ ok: boolean; msg: string }>("/api/record-url", { url: raw })
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      toast(res.msg, res.ok ? "ok" : "warn");
      if (res.ok) { raw = ""; showAdd = false; }
    } finally {
      recordingUrl = false;
    }
  }

  // ---------- importar / exportar la lista
  let showTransfer = $state(false);
  let transferText = $state("");
  let importing = $state(false);
  async function exportModels() {
    const d = await get<{ yaml?: string }>("/api/models/export").catch(() => null);
    if (!d?.yaml) { toast(t("live.transferError"), "warn"); return; }
    transferText = d.yaml;
  }
  async function importModels() {
    if (!transferText.trim() || importing) return;
    importing = true;
    try {
      const res = await post<{ ok: boolean; msg?: string }>("/api/models/import", { yaml: transferText })
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      report({ ok: res.ok, msg: res.msg ?? "" });
      if (res.ok) { transferText = ""; showTransfer = false; }
    } finally {
      importing = false;
    }
  }

  // ---------- pausa temporal de la vigilancia
  let pausing = $state(false);
  const clockTime = (ts: number) =>
    new Date(ts * 1000).toLocaleTimeString(localeTag(i18n.lang), { hour: "2-digit", minute: "2-digit" });
  async function pauseWatch() {
    if (pausing) return;
    pausing = true;
    try {
      const res = await post<{ ok: boolean; msg?: string }>("/api/recording", { action: "pause", minutes: 30 })
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      if (res.msg) toast(res.msg, res.ok ? "ok" : "warn");
    } finally {
      pausing = false;
    }
  }
  async function resumeWatch() {
    if (pausing) return;
    pausing = true;
    try {
      const res = await post<{ ok: boolean; msg?: string }>("/api/recording", { action: "resume" })
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      if (res.msg) toast(res.msg, res.ok ? "ok" : "warn");
    } finally {
      pausing = false;
    }
  }

  // ---------- selección múltiple
  let selecting = $state(false);
  const picked = new SvelteSet<string>();
  const modelByKey = $derived(new Map(e.models.map((m) => [m.key, m])));
  function toggleSelecting() {
    selecting = !selecting;
    if (!selecting) picked.clear();
  }
  function togglePick(key: string) {
    if (picked.has(key)) picked.delete(key);
    else picked.add(key);
  }
  function pickAll() {
    const all = view === "table"
      ? tableRows.map((x) => x.m.key)
      : onlineList.map((m) => m.key);
    if (all.length && all.every((k) => picked.has(k))) all.forEach((k) => picked.delete(k));
    else all.forEach((k) => picked.add(k));
  }
  async function bulk(action: string, extra: Record<string, unknown> = {}, only?: (m: Model) => boolean) {
    try {
      for (const k of [...picked]) {
        const m = modelByKey.get(k);
        if (m && (!only || only(m))) {
          await post("/api/model", { action, platform: m.platform, username: m.user, ...extra })
            .catch(() => ({ ok: false, msg: t("common.engineDown") }));
        }
      }
    } finally {
      picked.clear();
    }
  }
  async function bulkRemove() {
    const n = picked.size;
    if (!n) return;
    if (!(await confirmDialog(t("live.removeManyTitle", { n }), t("live.removeManyText"), { ok: t("common.remove"), danger: true }))) return;
    await bulk("remove");
  }

  // ---------- modo solo
  const focus = $derived(e.recording.focus ?? []);
  const focusNames = $derived(focus.map((k) => e.models.find((m) => m.key === k)?.user ?? k.split("::")[1]).join(", "));

  async function setPriority(m: Model, value: number) {
    report(await post("/api/model", { action: "priority", platform: m.platform, username: m.user, value })
      .catch(() => ({ ok: false, msg: t("common.engineDown") })));
  }

  onMount(async () => {
    await tick();
    if (app.addRequest) { app.addRequest = false; openAdd(); }
  });
  // Si llega una petición estando ya en Directo (desde el buscador o una ficha)
  $effect(() => {
    if (app.addRequest) { app.addRequest = false; if (!showAdd) openAdd(); }
  });

  const initials = (u: string) => u.replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?";
  const hue = (u: string) => [...u].reduce((a, c) => a + c.charCodeAt(0) * 7, 0) % 360;
  const mbStr = (v: number) => (v >= 1024 ? `${(v / 1024).toFixed(2)} GB` : `${v.toFixed(0)} MB`);
  const lastOf = (m: Model) => {
    const when = lastSeen[m.key.toLowerCase()];
    return when ? t("live.recordedAgo", { when: since(when) }) : t("live.noVideosYet");
  };
</script>

<div class="liveview">
  <div class="top">
    <div class="ph">
      <h1>{t("live.title")}</h1>
      <span class="sub">
        {#if !e.recording.enabled}{t("live.watchStopped")}
        {:else if e.recording.paused_until}{t("live.watchPausedSub", { time: clockTime(e.recording.paused_until), n: e.recording.active_count })}
        {:else}{focus.length ? t("live.focusSub", { n: focus.length, total: e.recording.total_models }) : t("live.modelsSub", { n: e.recording.total_models })} · {e.recording.limit ? t("live.recordingCountLimit", { n: e.recording.active_count, limit: e.recording.limit }) : t("live.recordingCount", { n: e.recording.active_count })}{/if}
      </span>
      <div class="r">
        <label class="search"><Icon name="search" size={15} /><input type="search" placeholder={t("live.searchPlaceholder")} bind:value={q} /></label>
        <div class="seg viewseg" role="group" aria-label={t("live.viewCards")}>
          <button type="button" class:on={view === "cards"} aria-pressed={view === "cards"} title={t("live.viewCards")} onclick={() => setView("cards")}><Icon name="grid" size={14} /><span class="vlbl">{t("live.viewCards")}</span></button>
          <button type="button" class:on={view === "table"} aria-pressed={view === "table"} title={t("live.viewTable")} onclick={() => setView("table")}><Icon name="table" size={14} /><span class="vlbl">{t("live.viewTable")}</span></button>
        </div>
        {#if e.recording.enabled}
          {#if e.recording.paused_until}
            <button class="sm" type="button" disabled={pausing} onclick={resumeWatch}><Icon name="play" size={14} />{t("live.resumeWatching")}</button>
          {:else}
            <button class="ghost" type="button" disabled={pausing} title={t("live.pauseWatchingHint")} aria-label={t("live.pauseWatchingHint")} onclick={pauseWatch}><Icon name="pause" size={16} /></button>
          {/if}
        {/if}
        <button class="ghost" title={t("live.importExport")} onclick={() => (showTransfer = !showTransfer)}><Icon name="download" size={16} /></button>
        <button class="ghost" class:on={selecting} title={t("live.select")} onclick={toggleSelecting}><Icon name="check" size={16} /></button>
        <button class="primary" onclick={openAdd}><Icon name="plus" size={16} />{t("live.addModel")}</button>
      </div>
    </div>

    {#if showAdd}
      <form class="add" onsubmit={add}>
        <Icon name="plus" size={16} />
        <input bind:this={addInput} class="grow" type="text" placeholder={t("live.addPlaceholder")} bind:value={raw} />
        <select bind:value={platform} title={t("live.platformTitle")}>
          {#each ["Chaturbate", "Stripchat", "AmateurTV", "CamSoda"] as p}<option>{p}</option>{/each}
        </select>
        <button class="primary" type="submit" disabled={adding || !raw.trim()}>{t("live.add")}</button>
        <button class="sm" type="button" title={t("live.recordNowHint")} disabled={recordingUrl || !raw.trim()} onclick={recordNow}>{t("live.recordNow")}</button>
        <button class="ghost" type="button" title={t("common.cancel")} onclick={() => (showAdd = false)}><Icon name="close" size={16} /></button>
      </form>
    {/if}

    {#if showTransfer}
      <div class="transfer">
        <div class="trow">
          <span class="grow muted small">{t("live.transferHint")}</span>
          <button class="ghost sm" onclick={exportModels}><Icon name="download" size={14} />{t("live.exportModels")}</button>
          <button class="primary sm" onclick={importModels} disabled={importing || !transferText.trim()}>{importing ? t("live.importing") : t("live.importModels")}</button>
          <button class="ghost" title={t("common.cancel")} onclick={() => (showTransfer = false)}><Icon name="close" size={16} /></button>
        </div>
        <textarea bind:value={transferText} placeholder={t("live.transferPlaceholder")} spellcheck="false" aria-label={t("live.importExport")}></textarea>
      </div>
    {/if}

    {#if e.recording.enabled && e.recording.paused_until}
      <div class="banner pause">
        <Icon name="pause" size={16} />
        <span class="grow">{t("live.watchPausedUntil", { time: clockTime(e.recording.paused_until) })}</span>
        <button class="sm" type="button" disabled={pausing} onclick={resumeWatch}><Icon name="play" size={14} />{t("live.resumeWatching")}</button>
      </div>
    {/if}
    {#if focus.length}
      <div class="banner focus">
        <Icon name="target" size={16} />
        <span class="grow"><b>{t("shell.focusMode")}</b> · {t("live.focusOnly", { names: focusNames })}</span>
        <button class="sm" onclick={async () => report(await post("/api/model", { action: "focus_clear" }).catch(() => ({ ok: false, msg: t("common.engineDown") })))}>{t("live.backToAll")}</button>
      </div>
    {/if}
    {#if e.recording.disk_warning}
      <div class="banner warn"><Icon name="alert" size={16} />{e.recording.disk_warning}</div>
    {/if}

    <div class="chips">
      <select bind:value={plat} class:on={plat} aria-label={t("live.platformAria")}>
        <option value="">{t("live.allPlatforms")}</option>
        {#each ["chaturbate", "stripchat", "amateurtv", "camsoda"] as p}<option value={p}>{platformName(p)}</option>{/each}
      </select>
      {#if view === "cards"}
        <select bind:value={order} aria-label={t("live.orderAria")}>
          <option value="prio">{t("live.orderPriority")}</option>
          <option value="name">{t("live.orderName")}</option>
          <option value="platform">{t("live.orderPlatform")}</option>
        </select>
      {/if}
    </div>

    {#if selecting}
      <div class="bulkbar">
        <b>{t("live.selected", { n: picked.size })}</b>
        <button class="sm ghost" onclick={pickAll}>{t("live.selectAll")}</button>
        <span class="vs"></span>
        <button class="sm" disabled={!picked.size} onclick={() => bulk("priority", { value: 2 })}>{t("common.high")}</button>
        <button class="sm" disabled={!picked.size} onclick={() => bulk("priority", { value: 1 })}>{t("common.normal")}</button>
        <button class="sm" disabled={!picked.size} onclick={() => bulk("priority", { value: 0 })}>{t("common.low")}</button>
        <button class="sm" disabled={!picked.size} title={t("shell.focusMode")} onclick={() => bulk("focus", {}, (m) => !m.focus)}><Icon name="target" size={14} />{t("shell.focusMode")}</button>
        <button class="sm" disabled={!picked.size} onclick={() => bulk("pause", {}, (m) => !m.paused)}>{t("model.pause")}</button>
        <button class="sm" disabled={!picked.size} onclick={() => bulk("pause", {}, (m) => m.paused)}>{t("live.resume")}</button>
        <button class="sm danger" disabled={!picked.size} onclick={bulkRemove}><Icon name="trash" size={14} />{t("common.remove")}</button>
        <button class="ghost" title={t("common.cancel")} onclick={toggleSelecting}><Icon name="close" size={16} /></button>
      </div>
    {/if}
  </div>

  <div class="body">
    <div class="list">
      {#if view === "table"}
        <div class="tbox">
          <table class="t">
            <thead><tr>
              <th><button type="button" class="thbtn" class:on={sortKey === "model"} onclick={() => setSort("model")} title={t("live.sortBy", { col: t("live.tableModel") })}>{t("live.tableModel")}<span class="arw">{sortMark("model")}</span></button></th>
              <th><button type="button" class="thbtn" class:on={sortKey === "platform"} onclick={() => setSort("platform")} title={t("live.sortBy", { col: t("live.tablePlatform") })}>{t("live.tablePlatform")}<span class="arw">{sortMark("platform")}</span></button></th>
              <th><button type="button" class="thbtn" class:on={sortKey === "state"} onclick={() => setSort("state")} title={t("live.sortBy", { col: t("live.tableState") })}>{t("live.tableState")}<span class="arw">{sortMark("state")}</span></button></th>
              <th class="num"><button type="button" class="thbtn" class:on={sortKey === "quality"} onclick={() => setSort("quality")} title={t("live.sortBy", { col: t("live.tableQuality") })}>{t("live.tableQuality")}<span class="arw">{sortMark("quality")}</span></button></th>
              <th class="num"><button type="button" class="thbtn" class:on={sortKey === "viewers"} onclick={() => setSort("viewers")} title={t("live.sortBy", { col: t("live.tableViewers") })}>{t("live.tableViewers")}<span class="arw">{sortMark("viewers")}</span></button></th>
              <th><button type="button" class="thbtn" class:on={sortKey === "priority"} onclick={() => setSort("priority")} title={t("live.sortBy", { col: t("live.tablePriority") })}>{t("live.tablePriority")}<span class="arw">{sortMark("priority")}</span></button></th>
              <th>{t("live.tableDetails")}</th>
              <th>{t("live.tableLast")}</th>
              <th class="n">{t("live.tableActions")}</th>
            </tr></thead>
            <tbody>
              {#each tableRows as { m, rec } (m.key)}
                <tr>
                  <td>
                    <div class="row">
                      {#if selecting}<button class="pick" class:on={picked.has(m.key)} onclick={() => togglePick(m.key)} aria-label={t("live.select")}>{#if picked.has(m.key)}<Icon name="check" size={12} />{/if}</button>{/if}
                      <button class="link nm ellipsis" onclick={() => openSheet(m.key)} title={t("player.profileTitle", { user: m.user })}>{m.user}</button>
                      {#if m.notify}<span class="prio-hi" title={t("live.notifies")}><Icon name="bell" size={12} /></span>{/if}
                    </div>
                  </td>
                  <td><span class="plat-tag {m.platform.toLowerCase()}">{platformName(m.platform)}</span></td>
                  <td><span class="pill {rowStatus(m, rec).cls}">{rowStatus(m, rec).label}</span></td>
                  <td class="num small qual" title={rec?.resolution ? t("live.qualityHint") : ""}>
                    {#if rec?.resolution}<span class="res">{rec.resolution}</span>{:else}<span class="muted">—</span>{/if}
                  </td>
                  <td class="num small" title={t("live.viewersHint")}>
                    {#if m.viewers != null}<span class="res">{formatViewers(m.viewers, !!e.viewers_exact)}</span>{:else}<span class="muted">—</span>{/if}
                  </td>
                  <td class="small">{priorityLabel(m)}</td>
                  <td class="muted small det ellipsis" title={rec ? `${rec.media} · ${mbStr(rec.mb)}` : ""}>
                    {#if rec}<span class="age {ageLevel(rec.age)} num">{age(rec.age)}</span> · {rec.media} · {mbStr(rec.mb)}{:else if m.state === "No grabable"}{m.reason ?? t("live.cannotRecord")}{:else if m.state === "En espera (límite)"}{t("live.waitingLimit", { n: e.recording.limit })}{:else if m.paused && m.reason}{m.reason}{:else}{lastOf(m)}{/if}
                  </td>
                  <td class="num muted small">{lastOf(m)}</td>
                  <td class="n">
                    <div class="racts">
                      {#if rec}<button class="sm primary" onclick={() => watchLive(rec.name)} title={t("live.watchLiveTitle")}><Icon name="eye" size={13} />{t("live.watch")}</button>{/if}
                      <button class="ghost sm" onclick={() => openSheet(m.key)} title={t("player.profileTitle", { user: m.user })}><Icon name="user" size={14} /></button>
                      <ModelMenu {m} />
                    </div>
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
        {#if !tableRows.length}
          <div class="none">{!e.active.length ? (e.recording.enabled ? t("live.noneNow") : t("live.watchStoppedHint")) : t("models.noMatch")}</div>
        {/if}
      {:else}
        <h2 class="sec">{t("live.recording")} <span class="c">{recList.length}</span><span class="line"></span></h2>
        {#if recList.length}
          {#each recGroups as g (g.platform)}
            {#if g.platform}<h3 class="sec plat-sec">{g.platform} <span class="c">{g.items.length}</span><span class="line"></span></h3>{/if}
            <div class="rec-grid">
            {#each g.items as { r, s, m } (r.name)}
              <article class="rc">
                <button class="shot" onclick={() => watchLive(r.name)} title={t("live.watchLiveTitle")}>
                  {#if r.thumb}<img src={url(r.thumb)} alt="" />{:else}<span class="nothumb">{t("live.noThumb")}</span>{/if}
                  <span class="lt">{t("live.liveBadge")}</span>
                  <span class="hov"><span class="vbtn"><Icon name="eye" size={15} />{t("live.watch")}</span></span>
                </button>
                <div class="info">
                  <div class="row">
                    <button class="link ellipsis nm" onclick={() => s.platform && openSheet(m?.key ?? `${s.platform}::${s.user}`)} title={t("player.profileTitle", { user: m?.user ?? s.user })}>{m?.user ?? s.user}</button>
                    {#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{s.platform}</span>{/if}
                    {#if m?.priority === 2}<span class="prio-hi" title={t("live.highPriority")}><Icon name="prio-high" size={14} /></span>{/if}
                    <span class="grow"></span>
                    {#if m}<ModelMenu {m} />{/if}
                  </div>
                  <div class="st num">
                    {#if r.resolution}<span class="res" title={t("live.qualityHint")}>{r.resolution}</span>{/if}
                    <span title={t("live.segmentsHint")}>{r.media}</span>
                    <span>{mbStr(r.mb)}</span>
                    <span class="age {ageLevel(r.age)}" title={t("live.lastSegment")}>{age(r.age)}</span>
                  </div>
                </div>
              </article>
            {/each}
            </div>
          {/each}
        {:else if !onlineList.length}
          <div class="none">{e.active.length ? t("models.noMatch") : (e.recording.enabled ? t("live.noneNow") : t("live.watchStoppedHint"))}</div>
        {/if}

        {#if onlineList.length}
          <h2 class="sec">{t("live.onlineNotRecording")} <span class="c">{onlineList.length}</span><span class="line"></span></h2>
          {#each onlineGroups as g (g.platform)}
            {#if g.platform}<h3 class="sec plat-sec">{g.platform} <span class="c">{g.items.length}</span><span class="line"></span></h3>{/if}
            <div class="rows">
            {#each g.items as m (m.key)}
              <div class="orow">
                {#if selecting}<button class="pick" class:on={picked.has(m.key)} onclick={() => togglePick(m.key)} aria-label={t("live.select")}>{#if picked.has(m.key)}<Icon name="check" size={12} />{/if}</button>{/if}
                {#if avatars.has(m.key.toLowerCase())}<img class="av" src={avatarUrl(m)} alt="" loading="lazy" />{:else}<span class="av" style:--h={hue(m.user)}>{initials(m.user)}</span>{/if}
                <div class="grow">
                  <div class="row"><button class="link nm ellipsis" onclick={() => openSheet(m.key)}>{m.user}</button><span class="plat-tag {m.platform.toLowerCase()}">{platformName(m.platform)}</span></div>
                  <div class="why">{m.state === "No grabable" ? (m.reason ?? t("live.cannotRecord")) : t("live.waitingLimit", { n: e.recording.limit })}</div>
                </div>
                {#if m.state === "En espera (límite)" && (m.priority ?? 1) < 2}
                  <button class="sm" title={t("live.priorityHint")} onclick={() => setPriority(m, 2)}><Icon name="prio-high" size={14} />{t("live.givePriority")}</button>
                {/if}
                <ModelMenu {m} />
              </div>
            {/each}
            </div>
          {/each}
        {/if}
      {/if}
    </div>
  </div>
</div>

<style>
  .liveview { height: 100%; display: flex; flex-direction: column; min-height: 0; }
  .top { padding: 18px 22px 0; }
  .body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); }
  .list { overflow: auto; padding: 0 22px 36px; min-height: 0; }

  .add { display: flex; align-items: center; gap: 8px; padding: 8px 10px; margin-bottom: 14px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--accent); color: var(--muted); }
  .add input[type="text"] { background: transparent; border: 0; padding: 6px 2px; }
  .transfer { display: flex; flex-direction: column; gap: 8px; padding: 10px 12px; margin-bottom: 14px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); }
  .transfer .trow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .transfer textarea { width: 100%; min-height: 150px; resize: vertical; padding: 9px 11px; border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; line-height: 1.45; }
  .transfer textarea:focus { outline: none; border-color: var(--accent); }
  .banner { display: flex; gap: 10px; align-items: center; padding: 9px 14px; border-radius: var(--radius); margin-bottom: 14px; font-size: 13.5px; }
  .banner.focus { background: var(--info-bg); border: 1px solid var(--accent-line); color: var(--info-text); }
  .banner.focus :global(svg) { color: var(--accent); flex-shrink: 0; }
  .banner.warn { background: var(--warn-bg); border: 1px solid var(--warn-line); color: var(--warn-text); }
  .banner.pause { background: var(--warn-bg); border: 1px solid var(--warn-line); color: var(--warn-text); }
  .banner.pause :global(svg) { color: var(--amber); flex-shrink: 0; }

  .none { color: var(--muted); padding: 4px 2px 6px; font-size: 13.5px; }
  .plat-sec { margin: 14px 0 8px; font-size: 12.5px; text-transform: uppercase; letter-spacing: .04em; }
  .plat-sec:first-child { margin-top: 0; }
  .nm { font-weight: 600; }
  .prio-hi { color: var(--amber); display: inline-flex; }

  .rec-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }
  .rc { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }
  .shot { all: unset; cursor: pointer; display: block; position: relative; aspect-ratio: 16/9; width: 100%; background: var(--thumb-bg); }
  .shot img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .nothumb { position: absolute; inset: 0; display: grid; place-items: center; color: #8b95a3; font-size: 12px; }
  .lt { position: absolute; top: 9px; left: 9px; display: flex; align-items: center; gap: 6px; font-size: 10px; font-weight: 700; letter-spacing: .05em; padding: 2px 7px; border-radius: 5px; background: rgba(0,0,0,.62); color: #fff; }
  .lt::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--live); }
  .hov { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(0,0,0,.35); opacity: 0; transition: opacity .15s; }
  .shot:hover .hov, .shot:focus-visible .hov { opacity: 1; }
  .vbtn { display: inline-flex; align-items: center; gap: 7px; padding: 7px 14px; border-radius: 8px; background: rgba(255,255,255,.93); color: #111; font-weight: 600; }
  .info { padding: 8px 8px 10px 12px; }
  .st { display: flex; gap: 12px; color: var(--muted); font-size: 12.5px; white-space: nowrap; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: var(--danger-text); font-weight: 600; }
  .rows { display: flex; flex-direction: column; gap: 6px; }
  .orow { display: flex; align-items: center; gap: 12px; padding: 9px 10px 9px 12px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); }
  .why { color: var(--muted); font-size: 13px; }
  .av { width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; font-size: 11.5px; font-weight: 700; letter-spacing: .02em; color: hsl(var(--h) 45% 82%); background: hsl(var(--h) 28% 22%); }
  img.av { object-fit: cover; background: var(--thumb-bg); }
.bulkbar { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-top: 10px; padding: 8px 10px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--accent); }
.bulkbar b { font-size: 13px; }
.pick { width: 18px; height: 18px; flex-shrink: 0; padding: 0; border-radius: 5px; border: 1px solid var(--border); background: transparent; color: #fff; display: grid; place-items: center; }
.pick.on { background: var(--accent-2); border-color: var(--accent-2); }
  .viewseg button { gap: 5px; padding: 4px 8px; font-size: 11.5px; }
  .det { max-width: 260px; }
  .qual { white-space: nowrap; }
  .res { color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; letter-spacing: .01em; }
  .racts { display: inline-flex; align-items: center; gap: 2px; justify-content: flex-end; }
  .tbox { margin-bottom: 10px; }
  .tbox td { vertical-align: middle; }
  .thbtn { all: unset; cursor: pointer; display: inline-flex; align-items: center; gap: 4px; color: var(--faint); font-size: 11px; font-weight: 600; }
  .thbtn:hover, .thbtn.on { color: var(--text); }
  .thbtn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 3px; }
  .arw { font-size: 9px; opacity: .65; }
  @media (max-width: 1100px) { .vlbl { display: none; } }
</style>
