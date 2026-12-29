<script lang="ts">
  import { onMount, tick } from "svelte";
  import { app, modelKey, openSheet, parseSession, report, toast, watchLive } from "../store.svelte";
  import { get, post, url, type Model, type StatsResponse } from "../api";
  import { comparePlatforms, platformName, since } from "../format";
  import { i18n, stateLabel, t } from "../i18n.svelte";
  import { localeTag } from "../locales";
  import { modelMatchesLink, parseModelLink } from "../modelSearch";
  import Icon from "../Icon.svelte";
  import ModelMenu from "../ModelMenu.svelte";

  const e = $derived(app.engine!);
  const ONLINE = ["En espera (límite)", "No grabable"];

  type F = "all" | "rec" | "online" | "offline" | "paused";
  let q = $state("");
  let filter = $state<F>("all");
  let plat = $state("");
  let sort = $state<"az" | "za">((() => { try { return localStorage.getItem("sr_models_sort") === "za" ? "za" : "az"; } catch { return "az"; } })());
  $effect(() => { try { localStorage.setItem("sr_models_sort", sort); } catch { /* sin almacenamiento */ } });

  const activeMap = $derived(new Map(e.active.map((r) => {
    const s = parseSession(r.name);
    return [modelKey(s.platform, s.user), r] as const;
  })));
  const recOf = (m: Model) => activeMap.get(modelKey(m.platform, m.user)) ?? null;
  const isRec = (m: Model) => !!recOf(m) || m.state === "Grabando";
  const isOnline = (m: Model) => ONLINE.includes(m.state);
  const isOffline = (m: Model) => !m.paused && !isRec(m) && !isOnline(m);

  const counts = $derived({
    all: e.models.length,
    rec: e.models.filter(isRec).length,
    online: e.models.filter(isOnline).length,
    offline: e.models.filter(isOffline).length,
    paused: e.models.filter((m) => m.paused).length,
  });

  const match = (m: Model) => {
    const link = parseModelLink(q);
    if (link) return modelMatchesLink(m, link);
    const name = q.trim().toLowerCase();
    if (name && !m.user.toLowerCase().includes(name)) return false;
    if (plat && m.platform.toLowerCase() !== plat) return false;
    if (filter === "rec" && !isRec(m)) return false;
    if (filter === "online" && !isOnline(m)) return false;
    if (filter === "offline" && !isOffline(m)) return false;
    if (filter === "paused" && !m.paused) return false;
    return true;
  };

  type Group = { platform: string; items: Model[] };
  const groups = $derived.by(() => {
    const map = new Map<string, Model[]>();
    for (const m of e.models) {
      if (!match(m)) continue;
      const name = platformName(m.platform);
      const arr = map.get(name);
      if (arr) arr.push(m);
      else map.set(name, [m]);
    }
    const dir = sort === "az" ? 1 : -1;
    return [...map.entries()]
      .sort((a, b) => comparePlatforms(a[0], b[0]))
      .map(([platform, items]) => ({
        platform,
        items: items.sort((a, b) => dir * a.user.localeCompare(b.user, localeTag(i18n.lang), { sensitivity: "base" })),
      }));
  });
  const shown = $derived(groups.reduce((n, g) => n + g.items.length, 0));
  const filtered = $derived(!!q.trim() || !!plat || filter !== "all");
  function clearFilters() {
    q = ""; plat = ""; filter = "all";
  }

  // ---------- avatares y última grabación
  let avatars = $state(new Set<string>());
  let lastSeen = $state<Record<string, number>>({});
  onMount(() => {
    const loadAvatars = () =>
      get<{ keys: string[] }>("/api/profile/avatars")
        .then((d) => (avatars = new Set(d.keys)))
        .catch(() => {});
    loadAvatars();
    const timer = setInterval(loadAvatars, 30_000);
    window.addEventListener("focus", loadAvatars);
    get<StatsResponse>("/library/stats").then((d) => {
      const map: Record<string, number> = {};
      for (const m of d.models) map[m.key.toLowerCase()] = m.last_epoch;
      lastSeen = map;
    }).catch(() => {});
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", loadAvatars);
    };
  });
  const avatarUrl = (m: Model) => url(`/api/profile/avatar?model=${encodeURIComponent(m.key.toLowerCase())}&user=${encodeURIComponent(m.user)}`);
  const lastOf = (m: Model) => {
    const when = lastSeen[m.key.toLowerCase()];
    return when ? t("live.recordedAgo", { when: since(when) }) : t("live.noVideosYet");
  };
  const stateCls = (s: string) => ({ Grabando: "live", "En espera (límite)": "online", "No grabable": "blocked", Pausado: "paused" })[s] ?? "";
  const initials = (u: string) => u.replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?";
  const hue = (u: string) => [...u].reduce((a, c) => a + c.charCodeAt(0) * 7, 0) % 360;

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

  // ---------- importar / exportar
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
</script>

<div class="page">
  <div class="ph">
    <h1>{t("models.title")}</h1>
    <span class="sub">{t("models.sub", { n: e.models.length, live: counts.rec })}</span>
    <div class="r">
      <label class="search"><Icon name="search" size={15} /><input type="search" placeholder={t("live.searchPlaceholder")} bind:value={q} /></label>
      <select bind:value={sort} aria-label={t("models.title")}>
        <option value="az">{t("models.sortAz")}</option>
        <option value="za">{t("models.sortZa")}</option>
      </select>
      <button type="button" class:on={showTransfer} onclick={() => (showTransfer = !showTransfer)} title={t("live.importExport")}><Icon name="download" size={15} />{t("live.importExport")}</button>
      <button class="primary" type="button" onclick={openAdd}><Icon name="plus" size={15} />{t("live.addModel")}</button>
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
      <button class="ghost" type="button" title={t("common.cancel")} onclick={() => (showAdd = false)}><Icon name="close" size={16} /></button>
    </form>
  {/if}

  {#if showTransfer}
    <div class="transfer">
      <div class="trow">
        <span class="grow muted small">{t("live.transferHint")}</span>
        <button class="ghost sm" type="button" onclick={exportModels}><Icon name="download" size={14} />{t("live.exportModels")}</button>
        <button class="primary sm" type="button" onclick={importModels} disabled={importing || !transferText.trim()}>{importing ? t("live.importing") : t("live.importModels")}</button>
        <button class="ghost" type="button" title={t("common.cancel")} onclick={() => (showTransfer = false)}><Icon name="close" size={16} /></button>
      </div>
      <textarea bind:value={transferText} placeholder={t("live.transferPlaceholder")} spellcheck="false" aria-label={t("live.importExport")}></textarea>
    </div>
  {/if}

  <div class="chips">
    <button class="chip" class:on={filter === "all"} onclick={() => (filter = "all")}>{t("live.all")} <span class="c">{counts.all}</span></button>
    <button class="chip" class:on={filter === "rec"} onclick={() => (filter = "rec")}><span class="sd" style:background="var(--live)"></span>{t("live.recording")} <span class="c">{counts.rec}</span></button>
    <button class="chip" class:on={filter === "online"} onclick={() => (filter = "online")}><span class="sd" style:background="var(--green)"></span>{t("live.onlineNotRecording")} <span class="c">{counts.online}</span></button>
    <button class="chip" class:on={filter === "offline"} onclick={() => (filter = "offline")}><span class="sd" style:background="var(--faint)"></span>{t("live.offline")} <span class="c">{counts.offline}</span></button>
    <button class="chip" class:on={filter === "paused"} onclick={() => (filter = "paused")}>{t("live.paused")} <span class="c">{counts.paused}</span></button>
    <span class="vs"></span>
    <select bind:value={plat} class:on={plat} aria-label={t("live.platformAria")}>
      <option value="">{t("live.allPlatforms")}</option>
      {#each ["chaturbate", "stripchat", "amateurtv", "camsoda"] as p}<option value={p}>{platformName(p)}</option>{/each}
    </select>
    {#if filtered}
      <button class="chip" type="button" onclick={clearFilters}><Icon name="close" size={12} />{t("models.resetFilters")}</button>
    {/if}
    <span class="count num">{shown} / {e.models.length}</span>
  </div>

  {#if groups.length}
    {#each groups as g (g.platform)}
      <h2 class="sec plat-head">{g.platform} <span class="c">{g.items.length}</span><span class="line"></span></h2>
      <div class="mgrid">
        {#each g.items as m (m.key)}
          {@const rec = recOf(m)}
          <article class="mcard" class:live={!!rec}>
            <button class="mthumb" type="button" onclick={() => openSheet(m.key)} title={t("modelMenu.profile")}>
              {#if rec?.thumb}<img src={url(rec.thumb)} alt="" />
              {:else if avatars.has(m.key.toLowerCase())}<img src={avatarUrl(m)} alt="" loading="lazy" />
              {:else}<span class="av" style:--h={hue(m.user)}>{initials(m.user)}</span>{/if}
              {#if rec}<span class="lt"></span>{/if}
            </button>
            <div class="mbody">
              <div class="row">
                <button class="link ellipsis nm" type="button" onclick={() => openSheet(m.key)}>{m.user}</button>
                <span class="grow"></span>
                {#if m.priority === 2}<span class="prio-hi" title={t("live.highPriority")}><Icon name="prio-high" size={13} /></span>{/if}
                {#if m.notify}<span class="bel" title={t("live.notifies")}><Icon name="bell" size={12} /></span>{/if}
              </div>
              <div class="row mmeta">
                <span class="pill {rec ? 'live' : stateCls(m.state)}">{stateLabel(m.state)}</span>
                <span class="ellipsis faint small">{rec ? `${rec.media} · ${rec.mb >= 1024 ? (rec.mb / 1024).toFixed(2) + " GB" : rec.mb.toFixed(0) + " MB"}` : lastOf(m)}</span>
              </div>
            </div>
            <div class="macts">
              {#if rec}<button class="sm primary watchbtn" type="button" onclick={() => watchLive(rec.name)} title={t("live.watchLiveTitle")} aria-label={t("live.watchLiveTitle")}><Icon name="eye" size={14} /></button>{/if}
              <ModelMenu {m} />
            </div>
          </article>
        {/each}
      </div>
    {/each}
  {:else}
    <div class="empty">{e.models.length ? t("models.noMatch") : t("live.noModels")}{#if filtered} <button class="ghost sm" type="button" onclick={clearFilters}>{t("models.resetFilters")}</button>{/if}</div>
  {/if}
</div>

<style>
  .add { display: flex; align-items: center; gap: 8px; padding: 8px 10px; margin-bottom: 12px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--accent); color: var(--muted); }
  .add input[type="text"] { background: transparent; border: 0; padding: 6px 2px; }
  .transfer { display: flex; flex-direction: column; gap: 8px; padding: 10px 12px; margin-bottom: 12px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); }
  .transfer .trow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .transfer textarea { width: 100%; min-height: 150px; resize: vertical; padding: 9px 11px; border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; line-height: 1.45; }
  .transfer textarea:focus { outline: none; border-color: var(--accent); }
  .chips .count { margin-left: auto; font-size: 11px; color: var(--faint); }
  .plat-head { margin: 14px 0 8px; font-size: 11px; text-transform: uppercase; letter-spacing: .05em; }
  .plat-head:first-of-type { margin-top: 0; }
  .mgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(292px, 1fr)); gap: 8px; }
  .mcard { display: flex; align-items: center; gap: 9px; padding: 7px 8px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); min-width: 0; }
  .mcard.live { border-color: var(--accent-line); }
  .mthumb { all: unset; position: relative; width: 68px; height: 40px; border-radius: 6px; overflow: hidden; background: var(--thumb-bg); flex-shrink: 0; cursor: pointer; display: grid; place-items: center; }
  .mthumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .mthumb .av { width: 100%; height: 100%; border-radius: 0; display: grid; place-items: center; font-size: 12px; font-weight: 700; color: hsl(var(--h) 45% 82%); background: hsl(var(--h) 28% 22%); }
  .mthumb .lt { position: absolute; top: 4px; left: 4px; width: 6px; height: 6px; border-radius: 50%; background: var(--live); box-shadow: 0 0 0 2px rgba(0, 0, 0, .35); }
  .mbody { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
  .nm { font-weight: 600; font-size: 12.5px; }
  .mmeta { gap: 6px; min-width: 0; }
  .mmeta .pill { font-size: 9.5px; padding: 0 6px; flex-shrink: 0; }
  .mmeta .pill::before { width: 5px; height: 5px; }
  .mmeta .small { font-size: 10.5px; min-width: 0; }
  .prio-hi { color: var(--amber); display: inline-flex; }
  .bel { color: var(--amber); display: inline-flex; }
  .macts { display: flex; align-items: center; gap: 2px; flex-shrink: 0; }
  .macts .watchbtn { padding: 4px 6px; }
  .macts :global(.more) { padding: 4px; }
</style>
