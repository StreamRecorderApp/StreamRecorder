<script lang="ts">
  // Visor de Directo: hasta 4 emisiones a la vez con el mismo reproductor web en todas las
  // plataformas. HLS: nativo si el navegador lo soporta (WKWebView en macOS); si no, hls.js
  // (WebView2 en Windows). El audio suena solo en la casilla elegida.
  import { onDestroy, tick } from "svelte";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import Hls from "hls.js";
  import { app, openSheet, parseSession, toast } from "./store.svelte";
  import { get } from "./api";
  import { age, ageLevel } from "./format";
  import Icon from "./Icon.svelte";

  let { watching = $bindable([]) }: { watching?: string[] } = $props();

  type Live = { ok: boolean; msg?: string; url?: string };
  type Cell = { name: string; user: string; platform: string; status: "loading" | "playing" | "ended" | "error" | "closed"; msg?: string };

  const MAX = 4;
  let cells = $state<Cell[]>([]);
  let cur = $state<string | null>(null);
  let muted = $state(false);
  let volume = $state((() => { try { return Math.round(Number(localStorage.getItem("sr_volume") ?? 1) * 100); } catch { return 100; } })());
  let full = $state(false);
  let poll: ReturnType<typeof setInterval> | null = null;
  const videos: Record<string, HTMLVideoElement | undefined> = $state({});
  const urls: Record<string, string> = $state({});
  const players: Record<string, Hls | undefined> = {};

  const visible = $derived(cells.filter((c) => c.status !== "closed"));
  $effect(() => { watching = visible.map((c) => c.name); });
  const curCell = $derived(visible.find((c) => c.name === cur) ?? visible[0] ?? null);
  const rec = $derived(curCell ? app.engine?.active.find((a) => a.name === curCell.name) ?? null : null);

  const isClosed = (c: Cell) => c.status === "closed";

  function applyAudio() {
    for (const c of cells) {
      const v = videos[c.name];
      if (!v) continue;
      v.muted = muted || c.name !== curCell?.name;
      v.volume = volume / 100;
    }
  }
  function onVolume() {
    muted = false;
    try { localStorage.setItem("sr_volume", String(volume / 100)); } catch {}
    applyAudio();
  }

  function fail(c: Cell, msg: string) {
    c.status = "error";
    c.msg = msg;
  }

  /** Abre la emisión en el <video> de su casilla: HLS nativo o hls.js si el navegador no puede. */
  function attach(c: Cell, video: HTMLVideoElement, url: string) {
    const isHls = url.includes(".m3u8");
    if (isHls && !video.canPlayType("application/vnd.apple.mpegurl") && Hls.isSupported()) {
      const hls = new Hls({ enableWorker: true });
      hls.on(Hls.Events.ERROR, (_event, data) => { if (data.fatal) fail(c, "No se pudo abrir el directo."); });
      hls.loadSource(url);
      hls.attachMedia(video);
      players[c.name] = hls;
    } else {
      video.src = url;
    }
    video.play().catch(() => {});
  }

  /** Abre (o enfoca) un directo en el visor. */
  export async function add(name: string) {
    const open = visible.find((c) => c.name === name);
    if (open) { cur = name; applyAudio(); return; }
    if (visible.length >= MAX) { toast(`Como máximo ${MAX} directos a la vez: cierra uno antes.`, "warn"); return; }
    const info = parseSession(name);
    const cell: Cell = { name, user: info.user, platform: info.platform, status: "loading" };
    cells.push(cell);
    cur = name;
    const c = cells[cells.length - 1];
    opening = opening.then(() => openCell(c, name));
    return opening;
  }
  let opening: Promise<void> = Promise.resolve();

  async function openCell(c: Cell, name: string) {
    if (isClosed(c)) return;
    // Enlace nuevo cada vez: Chaturbate los da de un solo uso
    const res: Live = await get<Live>(`/api/live?name=${encodeURIComponent(name)}`).catch(() => ({ ok: false, msg: "Sin conexión con el motor." }));
    if (isClosed(c)) return;
    if (!res.ok || !res.url) { fail(c, res.msg || "Ya no está en directo."); return; }
    urls[name] = res.url;
    c.status = "playing";
    await tick();
    applyAudio(); // silencio antes de reproducir: los navegadores no dejan autoplay con sonido
    const v = videos[name];
    if (v) attach(c, v, res.url);
    if (!poll) poll = setInterval(checkAlive, 2000);
  }

  function checkAlive() {
    for (const c of cells) {
      if (c.status !== "playing") continue;
      const v = videos[c.name];
      if (v && v.error) fail(c, "El reproductor no pudo abrir el directo.");
      else if (v && v.ended) c.status = "ended";
    }
  }

  function dropVideo(name: string) {
    players[name]?.destroy();
    delete players[name];
    const v = videos[name];
    if (v) {
      v.pause();
      v.removeAttribute("src");
      v.load();
      delete videos[name];
    }
    delete urls[name];
  }

  export function close(name: string) {
    const c = cells.find((x) => x.name === name && x.status !== "closed");
    if (!c) return;
    dropVideo(name);
    c.status = "closed";
    if (cur === name) cur = visible[0]?.name ?? null;
    if (!visible.length) closeAll();
    else applyAudio();
  }

  export function closeAll() {
    if (poll) clearInterval(poll);
    poll = null;
    for (const c of cells) dropVideo(c.name);
    cells = [];
    cur = null;
    if (full) setFull(false);
  }
  onDestroy(() => {
    if (poll) clearInterval(poll);
    for (const c of cells) dropVideo(c.name);
    if (full) getCurrentWindow().setFullscreen(false).catch(() => {});
  });

  function pick(name: string) {
    cur = name;
    applyAudio();
  }

  async function setFull(on: boolean) {
    full = on;
    try { await getCurrentWindow().setFullscreen(on); } catch {}
  }

  function onKey(e: KeyboardEvent) {
    if (!visible.length || app.confirm || app.palette) return;
    const t = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
    if (e.key === "Escape" && full) { e.preventDefault(); setFull(false); }
    else if (e.key.toLowerCase() === "f") { e.preventDefault(); setFull(!full); }
    else if (e.key.toLowerCase() === "m") { e.preventDefault(); muted = !muted; applyAudio(); }
    else if (/^[1-4]$/.test(e.key) && visible[Number(e.key) - 1]) { e.preventDefault(); pick(visible[Number(e.key) - 1].name); }
  }

  const statusText = (c: Cell) =>
    c.status === "loading" ? "Conectando…" : c.status === "ended" ? "El directo ha terminado" : c.status === "error" ? (c.msg ?? "No se pudo abrir") : "";
</script>

<svelte:window onkeydown={onKey} />

{#if visible.length}
  <section class="viewer" class:full>
    <div class="stage n{visible.length}">
      {#each visible as c (c.name)}
        <div class="cell" class:cur={visible.length > 1 && c.name === curCell?.name} role="presentation" onclick={() => pick(c.name)}>
          <div class="mpv">
            {#if c.status === "playing"}
              <video
                bind:this={videos[c.name]}
                playsinline
                muted={muted || c.name !== curCell?.name}
                onended={() => (c.status = "ended")}
                onerror={() => fail(c, "El reproductor no pudo abrir el directo.")}
              ></video>
            {:else}
              <span class="state">{statusText(c)}</span>
            {/if}
          </div>
        </div>
      {/each}
      {#if visible.length === 3}<div class="cell empty-slot">Pulsa «Ver» en otra modelo para llenar este hueco</div>{/if}
    </div>

    {#if curCell}
      <div class="ctrl">
        <div class="who grow">
          <div class="row"><b class="ellipsis">{curCell.user}</b>{#if curCell.platform}<span class="plat-tag {curCell.platform.toLowerCase()}">{curCell.platform}</span>{/if}</div>
          <small class="muted num">
            {#if rec}Grabando · {rec.media} · {rec.mb >= 1024 ? (rec.mb / 1024).toFixed(2) + " GB" : rec.mb.toFixed(0) + " MB"} · <span class="age {ageLevel(rec.age)}">último dato hace {age(rec.age)}</span>
            {:else}{statusText(curCell) || "Ya no se está grabando"}{/if}
          </small>
        </div>
        <div class="vol">
          <button class="ghost" title={muted ? "Activar el sonido (M)" : "Silenciar (M)"} onclick={() => { muted = !muted; applyAudio(); }}><Icon name={muted ? "mute" : "volume"} size={17} /></button>
          <input type="range" min="0" max="100" bind:value={volume} oninput={onVolume} aria-label="Volumen" />
        </div>
        <button class="ghost" title="Ficha de {curCell.user}" onclick={() => curCell?.platform && openSheet(`${curCell.platform}::${curCell.user}`)}><Icon name="user" size={17} />Ficha</button>
        <button class="ghost" title={full ? "Salir de pantalla completa (Esc)" : "Pantalla completa (F)"} onclick={() => setFull(!full)}><Icon name="expand" size={17} /></button>
        <button class="ghost" title="Cerrar el visor" onclick={closeAll}><Icon name="close" size={17} /></button>
      </div>
    {/if}

    {#if !full}
      <div class="tabs">
        {#each visible as c, i (c.name)}
          <span class="tab" class:on={c.name === curCell?.name}>
            <button class="tl" onclick={() => pick(c.name)} title="Escuchar esta ({i + 1})"><b>{i + 1}</b>{c.user}</button>
            <button class="x" title="Quitar del visor" onclick={() => close(c.name)}><Icon name="close" size={13} /></button>
          </span>
        {/each}
        <span class="hint">{visible.length < MAX ? "Pulsa «Ver» en otra para verlas a la vez · " : ""}1–4 audio · M silenciar · F pantalla completa</span>
      </div>
    {/if}
  </section>
{/if}

<style>
  .viewer { display: flex; flex-direction: column; min-height: 0; height: 100%; }
  .viewer.full { position: fixed; inset: 0; z-index: 120; background: #000; }
  .stage { flex: 1; min-height: 0; display: grid; gap: 4px; background: #000; border-radius: var(--radius) var(--radius) 0 0; overflow: hidden; }
  .full .stage { border-radius: 0; }
  .stage.n2 { grid-template-columns: 1fr 1fr; }
  .stage.n3, .stage.n4 { grid-template-columns: 1fr 1fr; grid-template-rows: 1fr 1fr; }
  .cell { position: relative; min-height: 0; min-width: 0; display: flex; }
  .cell.cur { box-shadow: inset 0 0 0 2px var(--accent); }
  .mpv { flex: 1; min-height: 0; position: relative; margin: 2px; display: flex; }
  .mpv video { width: 100%; height: 100%; object-fit: contain; background: #000; display: block; }
  .state { position: absolute; inset: 0; display: grid; place-items: center; text-align: center; padding: 10px; color: var(--muted); }
  .empty-slot { display: grid; place-items: center; color: var(--faint); font-size: 13px; text-align: center; padding: 10px; background: #07080a; }
  .ctrl { display: flex; align-items: center; gap: 6px; padding: 9px 12px; background: var(--panel); border: 1px solid var(--border); border-top: 0; border-radius: 0 0 var(--radius) var(--radius); }
  .full .ctrl { border-radius: 0; border: 0; border-top: 1px solid var(--border); }
  .who b { font-weight: 650; }
  .who small { display: block; font-size: 12.5px; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: #ffb3bb; font-weight: 600; }
  .vol { display: flex; align-items: center; gap: 4px; margin-right: 4px; }
  .vol input { width: 96px; accent-color: var(--text); }
  .tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; align-items: center; }
  .tab { display: inline-flex; align-items: center; border-radius: 8px; background: var(--panel); border: 1px solid var(--border); overflow: hidden; }
  .tab.on { border-color: var(--accent); }
  .tab button { background: transparent; border: 0; border-radius: 0; font-size: 13px; font-weight: 500; }
  .tab .tl { padding: 5px 4px 5px 8px; gap: 7px; }
  .tab .tl b { font-size: 11px; width: 17px; height: 17px; border-radius: 50%; display: grid; place-items: center; background: var(--hover); }
  .tab.on .tl b { background: var(--accent-2); color: #fff; }
  .tab .x { padding: 5px 7px; color: var(--faint); }
  .tab .x:hover { color: var(--text); }
  .hint { color: var(--faint); font-size: 12.5px; margin-left: 4px; }
</style>
