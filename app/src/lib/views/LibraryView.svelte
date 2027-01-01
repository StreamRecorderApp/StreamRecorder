<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { SvelteSet } from "svelte/reactivity";
  import { app, confirmDialog, openPlayer, openSheet, toast, type PlayItem } from "../store.svelte";
  import { platformName } from "../format";
  import { get, post, url } from "../api";
  import Icon from "../Icon.svelte";
  import PlaylistMenu from "../PlaylistMenu.svelte";
  import { t, tp } from "../i18n.svelte";
  import { parseModelLink } from "../modelSearch";

  type LibItem = Required<Omit<PlayItem, "live" | "seen">> & { dur_s: number | null; bytes: number; seen?: boolean | null; reasons?: string[] };
  type ContItem = LibItem & { pos: number; left: number };

  // ---------- opciones de orden y filtros
  const sorts = [
    { id: "date_desc", label: t("lib.sortDateDesc") },
    { id: "date_asc", label: t("lib.sortDateAsc") },
    { id: "dur_desc", label: t("lib.sortDurDesc") },
    { id: "dur_asc", label: t("lib.sortDurAsc") },
    { id: "size_desc", label: t("lib.sortSizeDesc") },
    { id: "size_asc", label: t("lib.sortSizeAsc") },
    { id: "name", label: t("lib.sortName") },
    { id: "model", label: t("lib.sortModel") },
    { id: "random", label: t("lib.sortRandom") },
  ];
  const seens = [
    { id: "", label: t("lib.seenAll") },
    { id: "0", label: t("lib.unseen") },
    { id: "1", label: t("lib.seen") },
  ];
  let seed = $state(String(Math.floor(Math.random() * 1e9)));
  const platforms = [
    { id: "", label: t("lib.allPlatforms") },
    { id: "chaturbate", label: "Chaturbate" },
    { id: "stripchat", label: "Stripchat" },
    { id: "amateurtv", label: "AmateurTV" },
    { id: "camsoda", label: "CamSoda" },
  ];
  // [mín, máx) en segundos
  const durations: { id: string; label: string; range: [number | null, number | null] }[] = [
    { id: "", label: t("lib.anyDuration"), range: [null, null] },
    { id: "lt5", label: t("lib.lt5"), range: [null, 300] },
    { id: "5to30", label: t("lib.m5to30"), range: [300, 1800] },
    { id: "30to60", label: t("lib.m30to60"), range: [1800, 3600] },
    { id: "gt60", label: t("lib.gt60"), range: [3600, null] },
  ];
  const MB = 1024 * 1024;
  const sizes: { id: string; label: string; range: [number | null, number | null] }[] = [
    { id: "", label: t("lib.anySize"), range: [null, null] },
    { id: "lt100", label: t("lib.lt100"), range: [null, 100 * MB] },
    { id: "100to1g", label: t("lib.size100to1g"), range: [100 * MB, 1024 * MB] },
    { id: "1to5g", label: t("lib.size1to5g"), range: [1024 * MB, 5 * 1024 * MB] },
    { id: "gt5g", label: t("lib.gt5g"), range: [5 * 1024 * MB, null] },
  ];
  const dates: { id: string; label: string; days: number | null }[] = [
    { id: "", label: t("lib.anyDate"), days: null },
    { id: "1", label: t("lib.last24h"), days: 1 },
    { id: "7", label: t("lib.last7"), days: 7 },
    { id: "30", label: t("lib.last30"), days: 30 },
  ];

  const saved = (() => {
    try { return JSON.parse(localStorage.getItem("sr_lib_filters") ?? "{}"); } catch { return {}; }
  })();
  let f = $state({
    q: app.libraryQuery ?? "",
    sort: saved.sort ?? "date_desc",
    platform: saved.platform ?? "",
    dur: saved.dur ?? "",
    size: saved.size ?? "",
    date: saved.date ?? "",
    fav: saved.fav ?? false,
    seen: saved.seen ?? "",
    tag: saved.tag ?? "",
  });
  app.libraryQuery = null;
  let tagOptions = $state<string[]>([]);
  const activeFilters = $derived([f.platform, f.dur, f.size, f.date, f.fav, f.seen, f.tag].filter(Boolean).length + (f.q.trim() ? 1 : 0));

  // ---------- modo: toda la biblioteca, una lista de reproducción o la revisión de vídeos basura
  let mode = $state<"all" | "list" | "junk" | "cont">("all");
  type PL = { name: string; count: number };
  let lists = $state<PL[]>([]);
  let listName = $state("");
  let showLists = $state(false);

  async function loadLists() {
    try { lists = (await get<{ lists: PL[] }>("/library/playlists")).lists; } catch { lists = []; }
  }
  let reqSeq = 0;
  let junkSeq = 0;
  let junkPoll: ReturnType<typeof setInterval> | null = null;
  let destroyed = false;

  function clearJunkPoll() {
    if (junkPoll) { clearInterval(junkPoll); junkPoll = null; }
  }
  function stopJunkPoll() {
    clearJunkPoll();
    junkSeq++;
  }

  async function openList(name: string) {
    stopJunkPoll();
    const seq = ++reqSeq;
    mode = "list";
    listName = name;
    showLists = false;
    selected.clear();
    loading = true;
    try {
      const d = await get<{ lists: (PL & { items?: LibItem[] })[] }>(`/library/playlists?name=${encodeURIComponent(name)}`);
      if (seq !== reqSeq) return;
      lists = d.lists.map(({ name, count }) => ({ name, count }));
      items = d.lists.find((l) => l.name === name)?.items ?? [];
    } catch {
      if (seq === reqSeq) toast(t("lib.loadListError"), "warn");
    }
    if (seq === reqSeq) loading = false;
  }
  async function listAction(body: Record<string, unknown>, reload = true) {
    const res = await post("/library/playlist", { name: listName, ...body }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
    if (res.msg) toast(res.msg, res.ok ? "ok" : "warn");
    if (res.ok && reload) await openList(listName);
    return res.ok;
  }
  async function moveInList(i: number, delta: number) {
    const [it] = items.splice(i, 1);
    items.splice(Math.max(0, Math.min(items.length, i + delta)), 0, it);
    await listAction({ action: "move", index: i, delta }, false);
  }
  let renaming = $state<string | null>(null);
  async function renameList(e: SubmitEvent) {
    e.preventDefault();
    const n = renaming?.trim();
    renaming = null;
    if (!n || n === listName) return;
    if (await listAction({ action: "rename", new_name: n }, false)) { listName = n; openList(n); }
  }
  async function deleteList() {
    if (!(await confirmDialog(t("lib.deleteListTitle", { name: listName }), t("lib.deleteListText"), { ok: t("lib.deleteListOk"), danger: true }))) return;
    if (await listAction({ action: "delete" }, false)) backToAll();
  }
  function backToAll() {
    stopJunkPoll();
    mode = "all";
    listName = "";
    selected.clear();
    load();
  }

  // ---------- vídeos basura
  let junk = $state<{ running: boolean; done: number; total: number } | null>(null);
  async function junkFetch(startScan = false) {
    type J = { running: boolean; done: number; total: number; found: LibItem[]; finished_at: number | null };
    const seq = ++junkSeq;
    const d = startScan ? await post<J>("/library/junk", {}) : await get<J>("/library/junk");
    if (destroyed || seq !== junkSeq || mode !== "junk") return;
    junk = { running: d.running, done: d.done, total: d.total };
    if (!d.running) {
      clearJunkPoll();
      items = d.found;
      loading = false;
    }
  }
  async function openJunk() {
    stopJunkPoll();
    mode = "junk";
    showLists = false;
    selected.clear();
    items = [];
    loading = true;
    const pending = junkFetch(true);
    const seq = junkSeq;
    await pending.catch(() => {
      if (!destroyed && mode === "junk" && seq === junkSeq) {
        toast(t("lib.junkStartError"), "warn");
        loading = false;
      }
    });
    if (destroyed || seq !== junkSeq || mode !== "junk" || !junk?.running || junkPoll) return;
    junkPoll = setInterval(() => junkFetch().catch(() => {}), 1000);
  }

  let items = $state<LibItem[]>([]);
  let total = $state(0);
  let totalSize = $state("");
  let matched = $state(0);
  let matchedSize = $state("");
  let limit = $state(60);
  let loading = $state(true);
  let timer: ReturnType<typeof setTimeout> | null = null;

  function query(): string {
    const p = new URLSearchParams({ limit: String(limit), sort: f.sort });
    const link = parseModelLink(f.q);
    if (link) {
      // Enlace pegado: filtra por esa modelo y esa plataforma exactas
      p.set("q", link.user.toLowerCase());
      p.set("platform", link.platform);
    } else {
      if (f.q.trim()) p.set("q", f.q.trim());
      if (f.platform) p.set("platform", f.platform);
    }
    if (f.fav) p.set("fav", "1");
    if (f.seen) p.set("seen", f.seen);
    if (f.tag) p.set("tag", f.tag);
    if (f.sort === "random") p.set("seed", seed);
    const d = durations.find((x) => x.id === f.dur)?.range ?? [null, null];
    if (d[0] != null) p.set("dur_min", String(d[0]));
    if (d[1] != null) p.set("dur_max", String(d[1]));
    const s = sizes.find((x) => x.id === f.size)?.range ?? [null, null];
    if (s[0] != null) p.set("size_min", String(s[0]));
    if (s[1] != null) p.set("size_max", String(s[1]));
    const days = dates.find((x) => x.id === f.date)?.days;
    if (days) p.set("since", String(Math.floor(Date.now() / 1000 - days * 86400)));
    return p.toString();
  }

  async function load() {
    if (mode === "list") return openList(listName);
    if (mode === "junk") return junkFetch().catch(() => {});
    const seq = ++reqSeq;
    loading = true;
    try {
      const d = await get<{ items: LibItem[]; total: number; total_size: string; matched: number; matched_size: string; tags?: string[] }>(
        `/library/list?${query()}`,
      );
      if (seq !== reqSeq) return;
      items = d.items;
      tagOptions = d.tags ?? [];
      for (const p of [...selected]) if (!d.items.some((it) => it.p === p)) selected.delete(p);
      total = d.total;
      totalSize = d.total_size;
      matched = d.matched;
      matchedSize = d.matched_size;
    } catch {
      if (seq === reqSeq) toast(t("lib.loadError"), "warn");
    } finally {
      if (seq === reqSeq) loading = false;
    }
    if (seq === reqSeq) loadContinue();
  }

  // ---------- seguir viendo: vídeos que dejaste a medias (el reproductor guarda dónde te quedaste)
  let cont = $state<ContItem[]>([]);
  async function loadContinue() {
    const seen: [string, number][] = [];
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) ?? "";
        if (k.startsWith("sr_seen:")) seen.push([k.slice(8), Number(localStorage.getItem(k)) || 0]);
      }
    } catch { return; }
    seen.sort((a, b) => b[1] - a[1]);
    const ps = seen.slice(0, 12).map(([p]) => p);
    if (!ps.length) { cont = []; return; }
    try {
      const qs = ps.map((p) => "p=" + encodeURIComponent(p)).join("&");
      const d = await get<{ items: LibItem[] }>(`/library/items?${qs}`);
      cont = d.items.map((it) => {
        const pos = Number(localStorage.getItem("sr_pos:" + it.p)) || 0;
        const dur = it.dur_s || Number(localStorage.getItem("sr_dur:" + it.p)) || 0;
        return { ...it, pos, left: Math.max(0, dur - pos) };
      }).filter((it) => it.pos > 0);
    } catch { /* sin motor: se deja como estaba */ }
  }
  function forgetCont(it: ContItem) {
    try { for (const k of ["sr_pos:", "sr_dur:", "sr_seen:"]) localStorage.removeItem(k + it.p); } catch {}
    cont = cont.filter((c) => c.p !== it.p);
  }
  const mins = (s: number) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : `${Math.max(1, Math.round(s / 60))} min`);

  // ---------- favoritos
  async function toggleFav(it: LibItem) {
    const on = !it.fav;
    const res = await post<{ ok: boolean; msg?: string }>("/library/favorite", { p: it.p, on }).catch(() => ({ ok: false, msg: "" }));
    if (!res.ok) { toast(res.msg || t("lib.favError"), "warn"); return; }
    it.fav = on;
    for (const c of cont) if (c.p === it.p) c.fav = on;
    if (f.fav && !on) load();
  }

  function changed() {
    const { q, ...keep } = f;
    try { localStorage.setItem("sr_lib_filters", JSON.stringify(keep)); } catch {}
    limit = 60;
    load();
  }

  function onQuery() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(changed, 300);
  }

  function clearFilters() {
    f.q = ""; f.platform = ""; f.dur = ""; f.size = ""; f.date = ""; f.fav = false; f.seen = ""; f.tag = "";
    changed();
  }

  // ---------- selección múltiple
  const selected = new SvelteSet<string>();
  let lastClicked = -1;
  const selecting = $derived(selected.size > 0);
  const selItems = $derived(items.filter((it) => selected.has(it.p)));
  const selBytes = $derived(selItems.reduce((a, it) => a + it.bytes, 0));
  const fmtBytes = (n: number) => (n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GB` : `${Math.round(n / 1024 ** 2)} MB`);

  function toggleSel(i: number, shift = false) {
    const it = items[i];
    if (shift && lastClicked >= 0) {
      const [a, b] = [Math.min(lastClicked, i), Math.max(lastClicked, i)];
      const on = !selected.has(it.p);
      for (let k = a; k <= b; k++) {
        if (on) selected.add(items[k].p);
        else selected.delete(items[k].p);
      }
    } else if (selected.has(it.p)) selected.delete(it.p);
    else selected.add(it.p);
    lastClicked = i;
  }
  function selectAll() { items.forEach((it) => selected.add(it.p)); }
  function clearSel() { selected.clear(); lastClicked = -1; }

  async function deleteSelected() {
    const list = selItems;
    if (!list.length) return;
    const ok = await confirmDialog(
      t(list.length === 1 ? "lib.deleteManyTitle.one" : "lib.deleteManyTitle.other", { n: list.length }),
      t("lib.deleteManyText", { size: fmtBytes(selBytes) }),
      { ok: t("common.delete"), danger: true },
    );
    if (!ok) return;
    let done = 0;
    let failed = 0;
    for (const it of list) {
      const res = await post("/library/action", { p: it.p, action: "delete" }).catch(() => ({ ok: false, msg: "" }));
      if (res.ok) { done++; selected.delete(it.p); } else failed++;
    }
    toast(
      failed ? t("lib.deletedSome", { done, failed }) : t("lib.deletedMany", { n: done }),
      failed ? "warn" : "ok",
    );
    load();
  }

  // ---------- comprimir (recodificar a HEVC para ocupar menos)
  type CompState = {
    running: boolean; done: number; total: number; saved: string; current: string | null;
    codec: string | null; errors: string[];
  };
  let comp = $state<CompState | null>(null);
  let compTimer: ReturnType<typeof setInterval> | null = null;
  let compSeq = 0;

  function clearCompPoll() {
    if (compTimer) { clearInterval(compTimer); compTimer = null; }
  }
  function stopCompPoll() {
    clearCompPoll();
    compSeq++;
  }
  function startCompPoll(seq: number) {
    if (destroyed || seq !== compSeq) return;
    clearCompPoll();
    compTimer = setInterval(() => { pollCompress(seq).catch(() => {}); }, 2500);
  }

  async function compressSelected() {
    const list = selItems;
    if (!list.length) return;
    const ok = await confirmDialog(
      t("lib.compressTitle"),
      t("lib.compressConfirm", { n: list.length, gb: fmtBytes(selBytes) }),
      { ok: t("lib.compressOk") },
    );
    if (!ok || destroyed) return;
    const res = await post<{ ok: boolean; msg: string }>("/library/compress", {
      ps: list.map((it) => it.p),
      codec: "hevc",
    }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
    if (destroyed) return;
    toast(res.msg, res.ok ? "ok" : "warn");
    if (!res.ok) return;
    clearSel();
    const seq = ++compSeq;
    // Arranca el seguimiento aunque el primer poll falle: el intervalo lo reintenta.
    startCompPoll(seq);
    await pollCompress(seq);
  }

  async function pollCompress(seq: number) {
    const st = await get<CompState>("/library/compress").catch(() => null);
    if (destroyed || seq !== compSeq) return;
    if (!st) return;
    comp = st;
    if (st.running) return;
    clearCompPoll();
    toast(t("lib.compressDone", { saved: st.saved }), st.errors.length ? "warn" : "ok");
    load();
  }

  function onThumb(e: MouseEvent, i: number) {
    if (selecting || e.ctrlKey || e.shiftKey) toggleSel(i, e.shiftKey);
    else openPlayer(items, i, load);
  }

  // ---------- vista previa al pasar el ratón (tira de 10 fotogramas)
  const FRAMES = 10;
  let pv = $state<{ p: string; idx: number; ready: boolean } | null>(null);
  const pvLoaded = new Set<string>();
  const pvFailed = new Set<string>();
  let pvTimer: ReturnType<typeof setTimeout> | null = null;
  const pvUrl = (p: string) => url(`/library/preview?p=${encodeURIComponent(p)}`);

  function pvEnter(it: LibItem) {
    if (pvTimer) clearTimeout(pvTimer);
    if (pvFailed.has(it.p)) { pv = null; return; }
    pv = { p: it.p, idx: -1, ready: pvLoaded.has(it.p) };
    if (pv.ready) return;
    pvTimer = setTimeout(() => {
      const img = new Image();
      img.onload = () => { pvLoaded.add(it.p); if (pv?.p === it.p) pv.ready = true; };
      img.onerror = () => pvFailed.add(it.p);
      img.src = pvUrl(it.p);
    }, 350);
  }
  function pvMove(e: MouseEvent, it: LibItem) {
    if (pv?.p !== it.p) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    pv.idx = Math.min(FRAMES - 1, Math.max(0, Math.floor(((e.clientX - r.left) / r.width) * FRAMES)));
  }
  function pvLeave() {
    if (pvTimer) clearTimeout(pvTimer);
    pv = null;
  }

  async function action(it: LibItem, a: "play" | "folder" | "delete") {
    if (a === "delete" && !(await confirmDialog(t("lib.deleteVideoTitle"), it.name, { ok: t("lib.deleteOk"), danger: true }))) return;
    const res = await post("/library/action", { p: it.p, action: a }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
    if (!res.ok) toast(res.msg || t("lib.cannotChange"), "warn");
    else if (a === "delete") { toast(t("lib.videoDeleted")); load(); }
  }

  onMount(() => { load(); loadLists(); migrateSeen(); loadModels(); });
  onDestroy(() => {
    destroyed = true;
    stopJunkPoll();
    stopCompPoll();
    if (timer) { clearTimeout(timer); timer = null; }
    if (pvTimer) { clearTimeout(pvTimer); pvTimer = null; }
  });

  // Los vídeos que ya se vieron antes de existir el filtro «Sin ver» se pasan al motor una vez
  function migrateSeen() {
    try {
      if (localStorage.getItem("sr_seen_migrated")) return;
      const ps: string[] = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) ?? "";
        if (k.startsWith("sr_seen:")) ps.push(k.slice(8));
      }
      const done = () => { try { localStorage.setItem("sr_seen_migrated", "1"); } catch {} };
      if (!ps.length) { done(); return; }
      post("/library/watched", { ps, on: true }).then((r) => r.ok && done()).catch(() => {});
    } catch {}
  }

  async function markSeen(on: boolean) {
    const done = selItems.map((it) => it);
    const ps = done.map((it) => it.p);
    const res = await post("/library/watched", { ps, on }).catch(() => ({ ok: false }));
    if (!res.ok) { toast(t("lib.cannotChange"), "warn"); return; }
    for (const it of done) it.seen = on;
    toast(on ? t("lib.markedSeen", { n: ps.length }) : t("lib.markedUnseen", { n: ps.length }));
    if (f.seen) load();
  }

  async function removeFromList() {
    const ps = selItems.map((it) => it.p);
    if (await listAction({ action: "remove", ps })) selected.clear();
  }

  function onKey(e: KeyboardEvent) {
    if (e.defaultPrevented) return;
    if (e.key === "Escape" && selecting && !app.player && !app.confirm) clearSel();
  }

  // ---------- columna izquierda: vistas, listas y modelos
  type MS = { key: string; user: string; platform: string; count: number };
  let modelList = $state<MS[]>([]);
  let allModels = $state(false);
  async function loadModels() {
    try {
      const d = await get<{ models: MS[] }>("/library/stats");
      modelList = d.models.map(({ key, user, platform, count }) => ({ key, user, platform, count })).sort((a, b) => b.count - a.count);
    } catch {}
  }
  type View = "all" | "cont" | "unseen" | "fav" | "junk";
  const view = $derived<View | null>(
    mode === "junk" ? "junk" : mode === "cont" ? "cont" : mode === "list" ? null
      : f.fav && !f.seen ? "fav" : f.seen === "0" && !f.fav ? "unseen" : !f.fav && !f.seen ? "all" : null,
  );
  function setView(v: View) {
    stopJunkPoll();
    selected.clear();
    if (v === "junk") { openJunk(); return; }
    if (v === "cont") { mode = "cont"; listName = ""; loadContinue(); return; }
    mode = "all";
    listName = "";
    f.fav = v === "fav";
    f.seen = v === "unseen" ? "0" : "";
    changed();
  }
  function pickModel(u: string) {
    if (mode !== "all") { stopJunkPoll(); mode = "all"; listName = ""; }
    f.q = f.q.trim().toLowerCase() === u.toLowerCase() ? "" : u;
    selected.clear();
    changed();
  }

  // ---------- agrupar por día (si se ordena por fecha)
  const DAYS = $derived(t("lib.weekdays").split(","));
  function dayLabel(d: string): string {
    const m = d.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
    if (!m) return t("lib.noDate");
    const date = new Date(+m[3], +m[2] - 1, +m[1]);
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const diff = Math.round((today.getTime() - date.getTime()) / 86400000);
    if (diff === 0) return t("lib.today");
    if (diff === 1) return t("lib.yesterday");
    const txt = `${DAYS[date.getDay()]} ${+m[1]}/${+m[2]}${date.getFullYear() !== today.getFullYear() ? "/" + m[3] : ""}`;
    return diff < 7 ? txt[0].toUpperCase() + txt.slice(1) : `${+m[1]}/${+m[2]}/${m[3]}`;
  }
  const grouped = $derived(f.sort === "date_desc" || f.sort === "date_asc");
  const groups = $derived.by(() => {
    const out: { label: string; rows: { it: LibItem; i: number }[] }[] = [];
    items.forEach((it, i) => {
      const label = grouped && mode !== "list" ? dayLabel(it.date) : "";
      const last = out[out.length - 1];
      if (last && last.label === label) last.rows.push({ it, i });
      else out.push({ label, rows: [{ it, i }] });
    });
    return out;
  });
  const thumbUrl = (p: string) => url(`/library/thumb?p=${encodeURIComponent(p)}`);
</script>

<svelte:window onkeydown={onKey} />

<div class="lib">
  <nav class="lside" aria-label={t("lib.sideAria")}>
    <h4>{t("lib.views")}</h4>
    <button class="li" class:on={view === "all"} onclick={() => setView("all")}><Icon name="library" size={15} /><span class="grow ellipsis">{t("lib.all")}</span><span class="c">{total}</span></button>
    <button class="li" class:on={view === "cont"} onclick={() => setView("cont")}><Icon name="play" size={15} /><span class="grow ellipsis">{t("lib.continueWatching")}</span>{#if cont.length}<span class="c">{cont.length}</span>{/if}</button>
    <button class="li" class:on={view === "unseen"} onclick={() => setView("unseen")}><Icon name="eye" size={15} /><span class="grow ellipsis">{t("lib.unseen")}</span></button>
    <button class="li" class:on={view === "fav"} onclick={() => setView("fav")}><Icon name="star" size={15} /><span class="grow ellipsis">{t("lib.favorites")}</span></button>
    <button class="li" class:on={view === "junk"} onclick={() => setView("junk")} title={t("lib.junkHint")}><Icon name="broom" size={15} /><span class="grow ellipsis">{t("lib.junkVideos")}</span></button>

    <h4>{t("lib.playlists")}</h4>
    {#each lists as l (l.name)}
      <button class="li" class:on={mode === "list" && listName === l.name} onclick={() => openList(l.name)}><Icon name="playlist" size={15} /><span class="grow ellipsis">{l.name}</span><span class="c">{l.count}</span></button>
    {:else}
      <p class="hint">{t("lib.playlistsHint")}</p>
    {/each}

    {#if modelList.length}
      <h4>{t("lib.models")}</h4>
      {#each allModels ? modelList : modelList.slice(0, 12) as m (m.key)}
        <button class="li" class:on={mode === "all" && f.q.trim().toLowerCase() === m.user.toLowerCase()} onclick={() => pickModel(m.user)} title="{m.user} · {platformName(m.platform)}">
          <span class="ellipsis grow">{m.user}</span><span class="c">{m.count}</span>
        </button>
      {/each}
      {#if modelList.length > 12}
        <button class="li more" onclick={() => (allModels = !allModels)}>{allModels ? t("lib.more") : t("lib.showAll", { n: modelList.length })}</button>
      {/if}
    {/if}
  </nav>

  <div class="page">
    <div class="ph">
      <h1>{mode === "list" ? listName : mode === "junk" ? t("lib.junkVideos") : mode === "cont" ? t("lib.continueWatching") : t("lib.library")}</h1>
      <span class="sub">
        {#if mode === "list"}{tp("lib.videoCount", items.length)}
        {:else if mode === "cont"}{t("lib.contCount", { n: cont.length })}
        {:else if mode === "all"}{#if activeFilters}{t("lib.filteredCount", { matched, total, size: matchedSize })}{:else}{tp("lib.videoCount", total)} · {totalSize}{/if}{/if}
      </span>
      <div class="r">
        {#if mode === "all"}
          <label class="search"><Icon name="search" size={15} /><input type="search" placeholder={t("lib.searchPlaceholder")} bind:value={f.q} oninput={onQuery} /></label>
        {/if}
        {#if items.length && mode !== "cont"}<button onclick={selectAll} title={t("lib.selectHint")}><Icon name="check" size={15} />{t("lib.select")}</button>{/if}
        <button class="ghost" onclick={load} title={t("lib.refresh")}><Icon name="refresh" size={16} /></button>
      </div>
    </div>

    {#if mode === "list"}
      <div class="modebar">
        <Icon name="playlist" />
        {#if renaming != null}
          <form class="row grow" onsubmit={renameList}>
            <!-- svelte-ignore a11y_autofocus -->
            <input class="grow" type="text" maxlength="60" bind:value={renaming} autofocus />
            <button class="primary" type="submit">{t("lib.save")}</button>
            <button class="ghost" type="button" onclick={() => (renaming = null)}>{t("lib.cancel")}</button>
          </form>
        {:else}
          <span class="grow muted">{t("lib.listOrder")}</span>
          <button class="primary" disabled={!items.length} onclick={() => openPlayer(items, 0, load)}><Icon name="play" size={14} />{t("lib.playList")}</button>
          <button class="ghost" title={t("lib.exportList")} onclick={() => listAction({ action: "export" }, false)}><Icon name="download" size={16} /></button>
          <button class="ghost" title={t("lib.rename")} onclick={() => (renaming = listName)}><Icon name="edit" size={16} /></button>
          <button class="ghost danger-hover" title={t("lib.deleteListHint")} onclick={deleteList}><Icon name="trash" size={16} /></button>
        {/if}
      </div>
    {:else if mode === "junk"}
      <div class="modebar junk">
        <Icon name="broom" />
        <div class="grow">
          {#if junk?.running}
            <b>{t("lib.reviewing")}</b> <span class="muted small">{t("lib.reviewingHint", { done: junk.done, total: junk.total || "?" })}</span>
            <div class="prog"><span style:width="{junk.total ? (junk.done / junk.total) * 100 : 0}%"></span></div>
          {:else}
            <b>{items.length ? tp("lib.junkFound", items.length) : t("lib.junkNone")}</b>
            <span class="muted small">{t("lib.junkCriteria")}</span>
          {/if}
        </div>
      </div>
    {/if}

    {#if mode === "all"}
      <div class="chips">
        <select bind:value={f.sort} onchange={changed} aria-label={t("lib.orderAria")}>{#each sorts as o}<option value={o.id}>{t("lib.sortLabel", { label: o.label.toLowerCase() })}</option>{/each}</select>
        <select bind:value={f.platform} onchange={changed} class:on={f.platform} aria-label={t("lib.platformAria")}>{#each platforms as o}<option value={o.id}>{o.label}</option>{/each}</select>
        <select bind:value={f.dur} onchange={changed} class:on={f.dur} aria-label={t("lib.durationAria")}>{#each durations as o}<option value={o.id}>{o.label}</option>{/each}</select>
        <select bind:value={f.size} onchange={changed} class:on={f.size} aria-label={t("lib.sizeAria")}>{#each sizes as o}<option value={o.id}>{o.label}</option>{/each}</select>
        <select bind:value={f.date} onchange={changed} class:on={f.date} aria-label={t("lib.dateAria")}>{#each dates as o}<option value={o.id}>{o.label}</option>{/each}</select>
        <select bind:value={f.seen} onchange={changed} class:on={f.seen} aria-label={t("lib.seenAria")}>{#each seens as o}<option value={o.id}>{o.label}</option>{/each}</select>
        {#if tagOptions.length}
          <select bind:value={f.tag} onchange={changed} class:on={f.tag} aria-label={t("lib.tagAria")}>
            <option value="">{t("lib.tagAll")}</option>
            {#each tagOptions as tg}<option value={tg}>{tg}</option>{/each}
          </select>
        {/if}
        <button class="chip" class:on={f.fav} onclick={() => { f.fav = !f.fav; changed(); }}><Icon name={f.fav ? "star-fill" : "star"} size={14} />{t("lib.favorites")}</button>
        {#if f.sort === "random"}
          <button class="ghost sm" onclick={() => { seed = String(Math.floor(Math.random() * 1e9)); changed(); }} title={t("lib.shuffleHint")}><Icon name="refresh" size={14} />{t("lib.shuffle")}</button>
        {/if}
        {#if activeFilters}
          <button class="ghost sm clear" onclick={clearFilters}><Icon name="close" size={14} />{t("lib.clearFiltersN", { n: activeFilters })}</button>
        {/if}
      </div>
    {/if}

    {#if selecting}
      <div class="selbar">
        <Icon name="check" size={16} />
        <b>{tp("lib.selected", selected.size)}</b>
        <span class="muted">· {fmtBytes(selBytes)}</span>
        <span class="grow"></span>
        {#if selected.size < items.length}<button class="ghost sm" onclick={selectAll}>{t("lib.allVisible", { n: items.length })}</button>{/if}
        <button class="sm" onclick={() => openPlayer(selItems, 0, load)}><Icon name="play" size={14} />{t("lib.play")}</button>
        {#if mode === "list"}
          <button class="sm" onclick={removeFromList}><Icon name="close" size={14} />{t("lib.removeFromList")}</button>
        {:else}
          <PlaylistMenu ps={() => selItems.map((it) => it.p)} label={t("lib.addToList")} onDone={() => { clearSel(); loadLists(); }} />
        {/if}
        <button class="ghost" title={t("lib.markSeen")} onclick={() => markSeen(true)}><Icon name="eye" size={16} /></button>
        <button class="ghost" title={t("lib.markUnseen")} onclick={() => markSeen(false)}><Icon name="refresh" size={16} /></button>
        <button class="sm" title={t("lib.compressHint")} onclick={compressSelected}><Icon name="download" size={14} />{t("lib.compress")}</button>
        <button class="danger sm" onclick={deleteSelected}><Icon name="trash" size={14} />{t("lib.delete")}</button>
        <button class="ghost" title={t("lib.clearSel")} onclick={clearSel}><Icon name="close" size={16} /></button>
      </div>
    {/if}

    {#if comp?.running}
      <div class="selbar compress">
        <Icon name="refresh" size={15} />
        <b>{t("lib.compressProgress", { done: comp.done, total: comp.total, saved: comp.saved })}</b>
        {#if comp.current}<span class="muted ellipsis">· {comp.current}</span>{/if}
      </div>
    {/if}

    {#if mode === "cont"}
      {#if cont.length}
        <div class="grid">
          {#each cont as c, i (c.p)}
            <article class="vc">
              <button class="im" onclick={() => openPlayer(cont, i, load)} title={t("lib.continueTitle")}>
                <img loading="lazy" src={thumbUrl(c.p)} alt="" />
                <span class="play"><span><Icon name="play" size={18} /></span></span>
                <span class="dur num">{c.duration}</span>
                <span class="pb"><span style:width="{c.dur_s ? Math.min(100, (c.pos / c.dur_s) * 100) : 0}%"></span></span>
              </button>
              <div class="info">
                <div class="row"><button class="link ellipsis nm" onclick={() => openSheet(`${c.platform}::${c.user}`)}>{c.user}</button><span class="plat-tag {c.platform.toLowerCase()}">{c.platform}</span></div>
                <div class="m">{t("lib.left", { time: mins(c.left) })} · {c.date}</div>
              </div>
              <div class="acts"><button class="ghost" title={t("lib.forgetCont")} onclick={() => forgetCont(c)}><Icon name="close" size={15} /></button></div>
            </article>
          {/each}
        </div>
      {:else}
        <div class="empty">{t("lib.noHalf")}</div>
      {/if}
    {:else}
      {#if cont.length && !activeFilters && mode === "all"}
        <h2 class="sec">{t("lib.continueWatching")}<span class="line"></span></h2>
        <div class="crow">
          {#each cont.slice(0, 4) as c, i (c.p)}
            <button class="cc" onclick={() => openPlayer(cont, i, load)} title={t("lib.continueHint")}>
              <span class="im"><img loading="lazy" src={thumbUrl(c.p)} alt="" /><span class="play"><span><Icon name="play" size={18} /></span></span><span class="pb"><span style:width="{c.dur_s ? Math.min(100, (c.pos / c.dur_s) * 100) : 0}%"></span></span></span>
              <span class="ct"><b class="ellipsis">{c.user}</b><small>{t("lib.left", { time: mins(c.left) })}</small></span>
            </button>
          {/each}
          {#if cont.length > 4}<button class="ghost sm allc" onclick={() => setView("cont")}>{t("lib.showAll", { n: cont.length })}</button>{/if}
        </div>
      {/if}

      {#if loading && !items.length}
        <div class="empty">{t("lib.loading")}</div>
      {:else if !items.length}
        {#if mode === "list"}
          <div class="empty">{t("lib.emptyList")}</div>
        {:else if mode === "junk"}
          {#if !junk?.running}<div class="empty">{t("lib.allClean")}</div>{/if}
        {:else}
          <div class="empty">{t("lib.noVideos", { extra: activeFilters ? t("lib.noVideosFiltered") : "" })} {#if activeFilters}<button class="ghost sm" onclick={clearFilters}>{t("lib.clearFilters")}</button>{/if}</div>
        {/if}
      {:else}
        <div class:dim={loading}>
          {#each groups as g, gi (g.label + gi)}
            {#if g.label}<h2 class="sec">{g.label} <span class="c">{g.rows.length}</span><span class="line"></span></h2>{:else if gi === 0 && cont.length && !activeFilters && mode === "all"}<div class="gap"></div>{/if}
            <div class="grid">
              {#each g.rows as { it, i } (it.p)}
                {@const sel = selected.has(it.p)}
                <article class="vc" class:sel class:selecting>
                  <button class="im" onclick={(e) => onThumb(e, i)} title={selecting ? t("lib.select") : t("lib.playHint")}
                    onmouseenter={() => pvEnter(it)} onmousemove={(e) => pvMove(e, it)} onmouseleave={pvLeave}>
                    <img loading="lazy" src={thumbUrl(it.p)} alt="" />
                    {#if pv?.p === it.p && pv.ready && pv.idx >= 0}
                      <span class="strip" style:background-image="url('{pvUrl(it.p)}')" style:background-position="{(pv.idx * 100) / (FRAMES - 1)}% 0"></span>
                      <span class="scrub"><span style:width="{((pv.idx + 1) / FRAMES) * 100}%"></span></span>
                    {:else if !selecting}
                      <span class="play"><span><Icon name="play" size={18} /></span></span>
                    {/if}
                    {#if it.seen === false && mode !== "junk"}<span class="new">{t("lib.new")}</span>{/if}
                    <span class="dur num">{it.duration}</span>
                  </button>
                  <button class="check" class:on={sel} title={sel ? t("lib.selectRemove") : t("lib.selectRange")} onclick={(e) => toggleSel(i, e.shiftKey)}>
                    {#if sel}<Icon name="check" size={14} />{/if}
                  </button>
                  <div class="info">
                    <div class="row">
                      <button class="link ellipsis nm" title={t("player.profileTitle", { user: it.user })} onclick={() => openSheet(`${it.platform}::${it.user}`)}>{it.user}</button>
                      {#if it.fav}<span class="fav" title={t("lib.favorite")}><Icon name="star-fill" size={13} /></span>{/if}
                    </div>
                    <div class="m ellipsis"><span class="plat-tag {it.platform.toLowerCase()}">{it.platform}</span> {it.date} · {it.size}{#if it.seen} · <span class="seen">{t("lib.seenTag")}</span>{/if}</div>
                    {#if it.tags?.length}
                      <div class="tgs">{#each it.tags as tg}<button class="tg" title={t("lib.tagFilter")} onclick={() => { f.tag = tg; changed(); }}>{tg}</button>{/each}</div>
                    {/if}
                    {#if mode === "junk" && it.reasons?.length}
                      <div class="reasons">{#each it.reasons as r}<span>{r}</span>{/each}</div>
                    {/if}
                  </div>
                  <div class="acts">
                    <button class="ghost" class:fav-on={it.fav} title={it.fav ? t("lib.favRemove") : t("lib.favAdd")} onclick={() => toggleFav(it)}><Icon name={it.fav ? "star-fill" : "star"} size={15} /></button>
                    {#if mode === "list"}
                      <button class="ghost" title={t("lib.up")} disabled={i === 0} onclick={() => moveInList(i, -1)}><Icon name="up" size={15} /></button>
                      <button class="ghost" title={t("lib.down")} disabled={i === items.length - 1} onclick={() => moveInList(i, 1)}><Icon name="down" size={15} /></button>
                    {/if}
                    <span class="grow"></span>
                    <button class="ghost" title={t("lib.showFolder")} onclick={() => action(it, "folder")}><Icon name="folder" size={15} /></button>
                    <button class="ghost" title={t("lib.openSystem")} onclick={() => action(it, "play")}><Icon name="external" size={15} /></button>
                    <button class="ghost danger-hover" title={t("lib.delete")} onclick={() => action(it, "delete")}><Icon name="trash" size={15} /></button>
                  </div>
                </article>
              {/each}
            </div>
          {/each}
        </div>
        {#if mode === "all" && items.length < matched}
          <div class="moreb"><button onclick={() => { limit += 60; load(); }}>{t("lib.showMoreRemaining", { n: matched - items.length })}</button></div>
        {/if}
      {/if}
    {/if}
  </div>
</div>

<style>
  .lib { display: grid; grid-template-columns: 210px minmax(0, 1fr); min-height: 100%; }
  .lside { border-right: 1px solid var(--line); padding: 22px 10px 30px; display: flex; flex-direction: column; gap: 1px; position: sticky; top: 0; align-self: start; max-height: 100vh; overflow: auto; }
  .lside h4 { margin: 16px 10px 4px; font-size: 12px; color: var(--faint); font-weight: 600; }
  .lside h4:first-child { margin-top: 0; }
  .li { display: flex; justify-content: flex-start; gap: 9px; width: 100%; text-align: left; padding: 6px 10px; border-radius: 7px; color: var(--muted); font-size: 13.5px; font-weight: 500; background: transparent; border: 0; }
  .li:hover { background: var(--panel); color: var(--text); }
  .li.on { background: var(--panel-2); color: var(--text); }
  .li.on :global(svg) { color: var(--accent); }
  .li .c { color: var(--faint); font-size: 12px; font-variant-numeric: tabular-nums; }
  .li.more { color: var(--faint); }
  .hint { margin: 2px 10px 0; font-size: 12.5px; color: var(--faint); line-height: 1.4; }

  .modebar { display: flex; align-items: center; gap: 10px; padding: 9px 14px; margin-bottom: 16px; border-radius: var(--radius); border: 1px solid var(--accent-line); background: var(--info-bg); }
  .modebar.junk { border-color: rgba(242, 178, 69, .4); background: var(--warn-bg); }
  .prog { height: 4px; background: var(--bar-bg); border-radius: 3px; margin-top: 6px; overflow: hidden; }
  .prog span { display: block; height: 100%; background: var(--amber); transition: width .3s; }
  .clear { color: var(--accent); }
  .selbar { position: sticky; top: 0; z-index: 20; display: flex; align-items: center; gap: 8px; padding: 8px 12px; margin-bottom: 14px; border-radius: var(--radius); border: 1px solid var(--accent); background: var(--info-bg); box-shadow: 0 8px 24px rgba(0,0,0,.35); }

  .crow { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 12px; align-items: center; }
  .cc { display: flex; justify-content: flex-start; align-items: center; gap: 10px; padding: 6px; border-radius: var(--radius); background: var(--panel); border: 1px solid var(--border); text-align: left; font-weight: 400; min-width: 0; }
  .cc:hover { background: var(--panel-2); }
  .cc .im { width: 110px; flex-shrink: 0; border-radius: 6px; }
  .ct { display: flex; flex-direction: column; min-width: 0; }
  .ct b { font-weight: 600; font-size: 13.5px; }
  .ct small { color: var(--faint); font-size: 12px; }
  .allc { justify-self: start; }
  .gap { height: 22px; }

  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(236px, 1fr)); gap: 18px 14px; }
  .dim { opacity: .55; transition: opacity .15s; }
  .vc { position: relative; display: flex; flex-direction: column; min-width: 0; }
  .im { all: unset; cursor: pointer; display: block; position: relative; aspect-ratio: 16/9; width: 100%; border-radius: 9px; overflow: hidden; background: var(--thumb-bg); outline: 1px solid rgba(255,255,255,.04); }
  .im:hover, .im:focus-visible { outline: 2px solid var(--accent); }
  .im img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .strip { position: absolute; inset: 0; background-size: 1000% 100%; background-repeat: no-repeat; background-color: var(--thumb-bg); }
  .scrub { position: absolute; left: 0; right: 0; bottom: 0; height: 3px; background: rgba(255,255,255,.15); }
  .scrub span { display: block; height: 100%; background: var(--live); }
  .play { position: absolute; inset: 0; display: grid; place-items: center; opacity: 0; transition: opacity .15s; background: rgba(0,0,0,.28); }
  .play > span { width: 42px; height: 42px; border-radius: 50%; background: rgba(255,255,255,.93); color: #111; display: grid; place-items: center; }
  .im:hover .play, .cc:hover .play { opacity: 1; }
  .dur { position: absolute; right: 7px; bottom: 7px; font-size: 11.5px; font-weight: 600; padding: 0 6px; border-radius: 5px; background: rgba(0,0,0,.75); z-index: 1; }
  .new { position: absolute; left: 7px; bottom: 7px; font-size: 11px; font-weight: 700; padding: 0 6px; border-radius: 5px; background: var(--accent); color: var(--accent-ink); }
  .pb { position: absolute; left: 0; right: 0; bottom: 0; height: 3px; background: rgba(255,255,255,.18); }
  .pb span { display: block; height: 100%; background: var(--live); }
  .check { position: absolute; top: 8px; left: 8px; width: 24px; height: 24px; padding: 0; border-radius: 6px; background: rgba(0,0,0,.55); border: 2px solid rgba(255,255,255,.75); color: #fff; opacity: 0; transition: opacity .12s; z-index: 2; }
  .vc:hover .check, .vc.selecting .check, .check:focus-visible { opacity: 1; }
  .check.on { background: var(--accent-2); border-color: var(--accent); opacity: 1; }
  .vc.sel .im { outline: 2px solid var(--accent); }
  .info { padding: 8px 2px 0; min-width: 0; }
  .nm { font-weight: 600; font-size: 13.5px; }
  .fav { color: var(--amber); display: inline-flex; }
  .m { color: var(--faint); font-size: 12.5px; display: flex; align-items: center; gap: 5px; }
  .seen { color: var(--green); }
  .tgs { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 3px; }
  .tg { padding: 0 7px; border-radius: 99px; border: 1px solid var(--border); background: var(--hover); color: var(--muted); font-size: 11.5px; line-height: 18px; }
  .tg:hover { border-color: var(--accent); color: var(--text); }
  .acts { display: flex; align-items: center; padding-top: 2px; opacity: 0; transition: opacity .12s; }
  .vc:hover .acts, .vc:focus-within .acts, .vc.sel .acts { opacity: 1; }
  .acts .ghost { padding: 5px; }
  .fav-on { color: var(--amber) !important; }
  .reasons { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
  .reasons span { font-size: 11.5px; padding: 1px 6px; border-radius: 5px; background: rgba(242,178,69,.12); color: var(--warn-text); border: 1px solid rgba(242,178,69,.35); }
  .moreb { display: flex; justify-content: center; margin-top: 20px; }
</style>
