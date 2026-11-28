<script lang="ts">
  // Mosaico: varios directos a la vez. Cada casilla es un mpv aparte (sin skin) colocado encima de
  // su hueco; el audio solo suena en la casilla elegida (clic en el altavoz o teclas 1-4).
  import { onDestroy, untrack } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import { app, openPlayer, toast, type MosaicTile } from "./store.svelte";
  import { get } from "./api";
  import Icon from "./Icon.svelte";

  type Live = { ok: boolean; msg?: string; url?: string; user_agent?: string; referrer?: string };
  type Cell = MosaicTile & { status: "loading" | "playing" | "ended" | "error" | "closed"; msg?: string; live?: Live };

  let cells = $state<Cell[]>([]);
  let audio = $state<number | null>(0);
  let full = $state(false);
  let stages: HTMLDivElement[] = $state([]);
  let poll: ReturnType<typeof setInterval> | null = null;
  let opened = false;

  const firstOk = () => { const i = cells.findIndex((c) => c.status !== "error"); return i >= 0 ? i : null; };
  const volume = () => { try { return Number(localStorage.getItem("sr_volume") ?? 1) * 100; } catch { return 100; } };
  const cols = $derived(cells.length <= 2 ? cells.length : 2);

  function rectOf(el: HTMLDivElement | undefined, hidden: boolean) {
    if (!el || hidden) return { x: 0, y: 0, w: 0, h: 0 };
    const r = el.getBoundingClientRect();
    const k = window.devicePixelRatio || 1;
    return { x: Math.round(r.left * k), y: Math.round(r.top * k), w: Math.round(r.width * k), h: Math.round(r.height * k) };
  }
  const hiddenAll = $derived(!!app.confirm);
  const rects = () => cells.map((c, i) => rectOf(stages[i], hiddenAll || c.status === "closed"));
  function sync() {
    if (opened) invoke("mosaic_rects", { rects: rects() }).catch(() => {});
  }

  async function start(tiles: MosaicTile[]) {
    cells = tiles.map((t) => ({ ...t, status: "loading" }));
    audio = 0;
    // Un enlace nuevo por casilla (Chaturbate los da de un solo uso); se piden de uno en uno
    for (const c of cells) {
      const res: Live = await get<Live>(`/api/live?name=${encodeURIComponent(c.name)}`).catch(() => ({ ok: false, msg: "Sin conexión con el motor." }));
      c.live = res;
      if (!res.ok || !res.url) { c.status = "error"; c.msg = res.msg || "Ya no está en directo."; }
    }
    if (!app.mosaic) return; // se cerró mientras tanto
    await new Promise((r) => requestAnimationFrame(r));
    const specs = cells.map((c, i) => ({
      url: c.live?.url ?? "", user_agent: c.live?.user_agent ?? null, referrer: c.live?.referrer ?? null,
      rect: c.status === "error" ? { x: 0, y: 0, w: 0, h: 0 } : rectOf(stages[i], hiddenAll),
    }));
    // Las que fallaron no se abren: se manda la casilla vacía para conservar las posiciones
    const errors = await invoke<(string | null)[]>("mosaic_open", {
      tiles: specs.map((s, i) => (cells[i].status === "error" ? { ...s, url: "" } : s)),
      audio: firstOk() ?? null,
      volume: volume(),
    }).catch((e) => { toast(`No se pudo abrir el mosaico: ${e}`, "warn"); return null; });
    if (!errors) return;
    opened = true;
    audio = firstOk();
    cells.forEach((c, i) => {
      if (c.status === "error") return;
      if (errors[i]) { c.status = "error"; c.msg = errors[i]!; }
      else c.status = "playing";
    });
    sync();
    poll = setInterval(async () => {
      const alive = await invoke<boolean[]>("mosaic_status").catch(() => null);
      if (!alive) return;
      alive.forEach((ok, i) => { if (!ok && cells[i]?.status === "playing") cells[i].status = "ended"; });
    }, 2000);
  }

  $effect(() => {
    const tiles = app.mosaic;
    if (tiles) untrack(() => start(tiles));
  });
  $effect(() => {
    void hiddenAll; void full; void cols;
    requestAnimationFrame(sync);
  });
  $effect(() => {
    if (!app.mosaic) return;
    const ro = new ResizeObserver(() => sync());
    stages.forEach((s) => s && ro.observe(s));
    window.addEventListener("resize", sync);
    return () => { ro.disconnect(); window.removeEventListener("resize", sync); };
  });

  function setAudio(i: number | null) {
    audio = audio === i ? null : i;
    invoke("mosaic_audio", { index: audio, volume: volume() }).catch(() => {});
  }

  function closeCell(i: number) {
    cells[i].status = "closed";
    invoke("mosaic_close_tile", { index: i }).catch(() => {});
    if (audio === i) audio = null;
    if (cells.every((c) => c.status === "closed" || c.status === "error" || c.status === "ended")) close();
    else requestAnimationFrame(sync);
  }

  /** Ver una casilla en grande, en el reproductor normal (con la skin). */
  function enlarge(c: Cell) {
    const name = c.name;
    close();
    get<Live>(`/api/live?name=${encodeURIComponent(name)}`).then((res) => {
      if (!res.ok || !res.url) { toast(res.msg || "Ya no está en directo.", "warn"); return; }
      openPlayer([{ p: "live:" + name, name, user: c.user, platform: c.platform,
                    live: { url: res.url, user_agent: res.user_agent, referrer: res.referrer } }], 0);
    }).catch(() => toast("No se pudo contactar con el motor.", "warn"));
  }

  async function setFull(on: boolean) {
    full = on;
    try { await getCurrentWindow().setFullscreen(on); } catch {}
    requestAnimationFrame(() => requestAnimationFrame(sync));
  }

  function close() {
    if (poll) clearInterval(poll);
    poll = null;
    opened = false;
    invoke("mosaic_close").catch(() => {});
    if (full) setFull(false);
    app.mosaic = null;
    cells = [];
  }
  onDestroy(() => { if (opened) invoke("mosaic_close").catch(() => {}); });

  function onKey(e: KeyboardEvent) {
    if (!app.mosaic || app.confirm) return;
    if (e.key === "Escape") { e.preventDefault(); full ? setFull(false) : close(); }
    else if (e.key.toLowerCase() === "f") { e.preventDefault(); setFull(!full); }
    else if (e.key.toLowerCase() === "m") { e.preventDefault(); setAudio(null); }
    else if (/^[1-4]$/.test(e.key)) { const i = Number(e.key) - 1; if (cells[i]?.status === "playing") setAudio(i); }
  }

  const statusText = (c: Cell) =>
    c.status === "loading" ? "Conectando…" : c.status === "ended" ? "El directo ha terminado" : c.status === "error" ? (c.msg ?? "No se pudo abrir") : "";
</script>

<svelte:window onkeydown={onKey} />

{#if app.mosaic}
  <div class="overlay" class:full role="presentation">
    <div class="box">
      <div class="top">
        <Icon name="grid" />
        <div class="grow"><b>Mosaico</b> <span class="muted small">· {cells.filter((c) => c.status === "playing").length} directos · teclas 1-{cells.length}: elegir audio · M: silenciar · F: pantalla completa · Esc: cerrar</span></div>
        <button class="ghost" title="Pantalla completa (F)" onclick={() => setFull(!full)}><Icon name="expand" /></button>
        <button class="ghost" title="Cerrar (Esc)" onclick={close}><Icon name="close" /></button>
      </div>
      <div class="grid" style:grid-template-columns="repeat({cols}, 1fr)" style:grid-template-rows="repeat({Math.ceil(cells.length / cols) || 1}, 1fr)">
        {#each cells as c, i (c.name)}
          <div class="cell" class:audio={audio === i && c.status === "playing"} class:gone={c.status === "closed"}>
            <div class="chead">
              <span class="n">{i + 1}</span>
              <span class="ellipsis name">{c.user}</span>
              <span class="plat-tag {c.platform.toLowerCase()}">{c.platform}</span>
              <span class="grow"></span>
              {#if c.status === "playing"}
                <button class="ghost" class:on={audio === i} title={audio === i ? "Silenciar" : "Escuchar esta"} onclick={() => setAudio(i)}><Icon name={audio === i ? "volume" : "mute"} size={16} /></button>
                <button class="ghost" title="Ver en grande (con controles)" onclick={() => enlarge(c)}><Icon name="expand" size={16} /></button>
              {/if}
              <button class="ghost" title="Quitar del mosaico" onclick={() => closeCell(i)}><Icon name="close" size={16} /></button>
            </div>
            <div class="stage" bind:this={stages[i]}>
              {#if c.status !== "playing"}<div class="state muted">{statusText(c)}</div>{/if}
            </div>
          </div>
        {/each}
      </div>
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; z-index: 60; background: rgba(3, 5, 9, .92); display: flex; padding: 12px; }
  .overlay.full { padding: 0; }
  .box { flex: 1; display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; min-width: 0; }
  .full .box { border-radius: 0; border: 0; }
  .top { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid var(--border); }
  .small { font-size: .8rem; }
  .grid { flex: 1; display: grid; gap: 4px; padding: 4px; background: #000; min-height: 0; }
  .cell { display: flex; flex-direction: column; min-width: 0; min-height: 0; border: 2px solid transparent; border-radius: 6px; overflow: hidden; background: #07090d; }
  .cell.audio { border-color: var(--accent); }
  .cell.gone { opacity: .35; }
  .chead { display: flex; align-items: center; gap: 8px; padding: 3px 6px; background: #0d1118; font-size: .85rem; }
  .chead .n { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; font-size: .72rem; font-weight: 800; background: #1f2937; }
  .cell.audio .n { background: var(--accent); }
  .chead .name { font-weight: 650; min-width: 0; }
  .chead button { padding: 3px; }
  .chead button.on { color: #93c5fd; }
  .stage { flex: 1; position: relative; min-height: 0; background: #000; }
  .state { position: absolute; inset: 0; display: grid; place-items: center; text-align: center; padding: 10px; }
</style>
