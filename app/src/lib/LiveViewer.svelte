<script lang="ts">
  // Visor de Directo: hasta 9 emisiones a la vez con el mismo reproductor web en todas las
  // plataformas. HLS: nativo si el navegador lo soporta (WKWebView en macOS); si no, hls.js
  // (WebView2 en Windows). El audio suena solo en la casilla elegida.
  import { onDestroy, tick } from "svelte";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import Hls from "hls.js";
  import { app, openSheet, parseSession, samePlatform, sameUser, toast } from "./store.svelte";
  import { get } from "./api";
  import { age, ageLevel } from "./format";
  import { t } from "./i18n.svelte";
  import Icon from "./Icon.svelte";

  let { watching = $bindable([]) }: { watching?: string[] } = $props();

  type Variant = { height: number | null; bandwidth: number | null };
  type Live = { ok: boolean; msg?: string; url?: string; variants?: Variant[] };
  type Cell = { name: string; user: string; platform: string; status: "loading" | "playing" | "ended" | "error" | "closed"; msg?: string; variants?: Variant[]; quality?: string };

  const MAX = 9;
  const MAX_TRIES = 4;
  let cells = $state<Cell[]>([]);
  let cur = $state<string | null>(null);
  let muted = $state(false);
  let volume = $state((() => { try { return Math.round(Number(localStorage.getItem("sr_volume") ?? 1) * 100); } catch { return 100; } })());
  let full = $state(false);
  let poll: ReturnType<typeof setInterval> | null = null;
  let liveGen = 0;
  let destroyed = false;
  const videos: Record<string, HTMLVideoElement | undefined> = $state({});
  const urls: Record<string, string> = $state({});
  const players: Record<string, Hls | undefined> = {};
  const tries: Record<string, number> = {};
  const retryTimers: Record<string, ReturnType<typeof setTimeout>> = {};
  const mediaRecovered: Record<string, boolean> = {};
  const playedAt: Record<string, number> = {};
  // Orden de las casillas elegido por el usuario. En el escenario se aplica con `order` de CSS:
  // mover el nodo del DOM recargaría el <video> y cortaría la reproducción.
  let order = $state<string[]>([]);
  const visible = $derived(cells.filter((c) => c.status !== "closed"));
  // Secuencia saneada: primero lo que el usuario ordenó y sigue abierto, después las casillas
  // nuevas. Así el orden nunca se queda vacío o desfasado (y arrastrar siempre funciona).
  const seq = $derived.by(() => {
    const names = visible.map((c) => c.name);
    const base = order.filter((n) => names.includes(n));
    return [...base, ...names.filter((n) => !base.includes(n))];
  });
  const ordered = $derived(seq.map((n) => visible.find((c) => c.name === n)!));
  const pos = $derived(new Map(seq.map((n, i) => [n, i])));
  $effect(() => { watching = ordered.map((c) => c.name); });
  const curCell = $derived(ordered.find((c) => c.name === cur) ?? ordered[0] ?? null);
  const rec = $derived(curCell ? app.engine?.active.find((a) => a.name === curCell.name) ?? null : null);

  const isClosed = (c: Cell) => c.status === "closed";

  /** Intercambia dos casillas de sitio (soltar una encima de otra). */
  function swap(a: string, b: string) {
    if (a === b) return;
    const next = [...seq];
    const ia = next.indexOf(a);
    const ib = next.indexOf(b);
    if (ia < 0 || ib < 0) return;
    [next[ia], next[ib]] = [next[ib], next[ia]];
    order = next;
  }

  // Arrastrar con punteros (ratón o dedo). El arrastrar y soltar de HTML5 no funciona en el
  // WebView2 de Windows: Tauri intercepta los eventos nativos para soltar archivos.
  let drag = $state<{ name: string; x: number; y: number; active: boolean } | null>(null);
  let overName = $state<string | null>(null);
  let suppressClick = false;

  function cellAt(x: number, y: number): string | null {
    const el = document.elementFromPoint(x, y) as HTMLElement | null;
    return (el?.closest(".cell") as HTMLElement | null)?.dataset.name ?? null;
  }
  function startDrag(ev: PointerEvent, name: string) {
    if (ordered.length < 2 || ev.button !== 0) return;
    const el = ev.target as HTMLElement;
    if (el.closest("button, select, input, a, textarea")) return;
    drag = { name, x: ev.clientX, y: ev.clientY, active: false };
    overName = null;
    (ev.currentTarget as HTMLElement).setPointerCapture?.(ev.pointerId);
  }
  function moveDrag(ev: PointerEvent) {
    const d = drag;
    if (!d) return;
    if (!d.active) {
      if (Math.hypot(ev.clientX - d.x, ev.clientY - d.y) < 8) return;
      d.active = true;
    }
    ev.preventDefault();
    const name = cellAt(ev.clientX, ev.clientY);
    overName = name && name !== d.name ? name : null;
  }
  function endDrag(ev: PointerEvent) {
    const d = drag;
    if (!d) return;
    drag = null;
    const target = cellAt(ev.clientX, ev.clientY);
    overName = null;
    if (!d.active) return;
    suppressClick = true;
    if (target && target !== d.name) swap(d.name, target);
    setTimeout(() => (suppressClick = false), 0);
  }
  /** Un clic tras arrastrar no debe cambiar de casilla. */
  function pickTile(name: string) {
    if (suppressClick) { suppressClick = false; return; }
    pick(name);
  }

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

  /** Reabre la casilla con un enlace nuevo: el del fallo puede estar gastado o caducado. */
  function retry(c: Cell) {
    if (isClosed(c) || retryTimers[c.name]) return;
    const n = tries[c.name] ?? 0;
    if (n >= MAX_TRIES) { fail(c, t("viewer.playerError")); return; }
    tries[c.name] = n + 1;
    dropVideo(c.name);
    c.status = "loading";
    c.msg = undefined;
    const delay = [400, 1500, 4000, 8000][n] ?? 8000;
    retryTimers[c.name] = setTimeout(() => {
      delete retryTimers[c.name];
      if (!isClosed(c)) opening = opening.then(() => openCell(c, c.name));
    }, delay);
  }

  /** Reintento a mano desde la casilla en error (botón "Reintentar"). */
  function manualRetry(c: Cell) {
    tries[c.name] = 0;
    retry(c);
  }

  /** Abre la emisión en el <video> de su casilla: hls.js con MSE o HLS nativo (Safari). */
  function attach(c: Cell, video: HTMLVideoElement, url: string) {
    const isHls = url.includes(".m3u8");
    players[c.name]?.destroy();
    delete players[c.name];
    mediaRecovered[c.name] = false;
    // Desde Chrome/Edge/WebView2 142, canPlayType('application/vnd.apple.mpegurl')
    // devuelve "maybe" y el navegador usa su reproductor HLS nativo, que no sincroniza
    // bien las pistas de audio y vídeo separadas de Chaturbate ni permite elegir calidad.
    // Se usa hls.js siempre que haya MSE; solo se deja el nativo en Safari (ManagedMediaSource)
    // o cuando hls.js no está disponible.
    const nativeHls = !!video.canPlayType("application/vnd.apple.mpegurl");
    const nativeManaged = nativeHls && ("ManagedMediaSource" in window);
    const useHlsJs = isHls && Hls.isSupported() && !nativeManaged;
    if (useHlsJs) {
      const hls = new Hls({
        enableWorker: true,
        // The proxy serves plain HLS (no LL-HLS blocking) and prefetches fresh segments.
        // Stay close to the live edge: Chaturbate segments expire in ~10 s, and starting
        // 3 target durations (~6 s) behind was requesting them right as they expired.
        lowLatencyMode: false,
        liveSyncDurationCount: 2,
        liveMaxLatencyDurationCount: 5,
        // La red y la plataforma fallan de vez en cuando: dejar que hls.js reintente antes de
        // dar la casilla por perdida (y, si aun así falla, se reabre con un enlace nuevo).
        manifestLoadingMaxRetry: 6,
        manifestLoadingRetryDelay: 800,
        levelLoadingMaxRetry: 6,
        levelLoadingRetryDelay: 800,
        fragLoadingMaxRetry: 8,
        fragLoadingRetryDelay: 800,
      });
      hls.on(Hls.Events.ERROR, (_event, data) => {
        if (!data.fatal) return;
        // Un error de medios (códec, búfer) se puede recuperar sin reabrir la lista.
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !mediaRecovered[c.name]) {
          mediaRecovered[c.name] = true;
          hls.recoverMediaError();
          return;
        }
        retry(c);
      });
      hls.loadSource(url);
      hls.attachMedia(video);
      players[c.name] = hls;
    } else {
      video.src = url;
    }
    video.play().catch(() => {});
  }

  /** Nombre de la sesión que está grabándose ahora para el mismo modelo y plataforma. */
  function liveNameFor(c: Cell): string | null {
    const rec = app.engine?.active.find((a) => {
      const s = parseSession(a.name);
      return sameUser(s.user, c.user) && samePlatform(s.platform, c.platform);
    });
    return rec?.name ?? null;
  }

  /** Abre (o enfoca) un directo en el visor. */
  export async function add(name: string) {
    const open = visible.find((c) => c.name === name);
    if (open) { cur = name; applyAudio(); return; }
    if (visible.length >= MAX) { toast(t("viewer.tooMany", { max: MAX }), "warn"); return; }
    const info = parseSession(name);
    const cell: Cell = { name, user: info.user, platform: info.platform, status: "loading", variants: [], quality: "" };
    cells.push(cell);
    order = [...order, name];
    cur = name;
    const c = cells[cells.length - 1];
    opening = opening.then(() => openCell(c, name));
    return opening;
  }
  let opening: Promise<void> = Promise.resolve();

  // ---------- combinaciones guardadas (en este equipo, localStorage)
  type Layout = { name: string; names: string[] };
  const LAYOUTS_KEY = "sr_viewer_layouts";
  function loadLayouts(): Layout[] {
    try { return JSON.parse(localStorage.getItem(LAYOUTS_KEY) ?? "[]") as Layout[]; } catch { return []; }
  }
  let layouts = $state<Layout[]>(loadLayouts());
  let pickedLayout = $state(-1);
  function persistLayouts() {
    try { localStorage.setItem(LAYOUTS_KEY, JSON.stringify(layouts)); } catch { /* sin almacenamiento */ }
  }
  function saveLayout() {
    const names = [...seq];
    if (!names.length) return;
    if (layouts.some((l) => l.names.join() === names.join())) { toast(t("viewer.layoutExists")); return; }
    layouts = [...layouts, { name: t("viewer.layoutName", { n: layouts.length + 1 }), names }];
    persistLayouts();
    toast(t("viewer.layoutSaved", { n: names.length }));
  }
  async function openLayout(index: number) {
    const layout = layouts[index];
    if (!layout) return;
    closeAll();
    for (const n of layout.names) await add(n);
  }
  function deleteLayout(index: number) {
    layouts = layouts.filter((_, i) => i !== index);
    persistLayouts();
  }

  async function openCell(c: Cell, name: string, depth = 0) {
    const gen = liveGen;
    if (destroyed || gen !== liveGen || isClosed(c)) return;
    // Enlace nuevo cada vez: Chaturbate los da de un solo uso
    const q = c.quality ? `&quality=${encodeURIComponent(c.quality)}` : "";
    const res: Live = await get<Live>(`/api/live?name=${encodeURIComponent(name)}${q}`).catch(() => ({ ok: false, msg: t("viewer.engineDown") }));
    if (destroyed || gen !== liveGen || isClosed(c)) return;
    if (!res.ok || !res.url) {
      // La grabación pudo reiniciarse con otro nombre de sesión: si el modelo sigue en
      // directo, la casilla salta a la sesión nueva en vez de quedarse en error.
      const live = depth < 2 ? liveNameFor(c) : null;
      if (live && live !== name) {
        dropVideo(name);
        delete tries[name];
        if (cur === name) cur = live;
        order = order.map((n) => (n === name ? live : n));
        c.name = live;
        tries[live] = 0;
        return openCell(c, live, depth + 1);
      }
      fail(c, res.msg || t("viewer.offline"));
      return;
    }
    urls[name] = res.url;
    c.variants = res.variants ?? [];
    c.status = "playing";
    await tick();
    if (destroyed || gen !== liveGen || isClosed(c)) return;
    applyAudio(); // silencio antes de reproducir: los navegadores no dejan autoplay con sonido
    const v = videos[name];
    if (v) attach(c, v, res.url);
    if (!poll) poll = setInterval(checkAlive, 2000);
  }

  /** Cambia la calidad de la casilla actual: reabre el directo en esa variante. */
  async function setQuality(quality: string) {
    const c = curCell;
    if (!c || (c.quality ?? "") === quality) return;
    c.quality = quality;
    players[c.name]?.destroy();
    delete players[c.name];
    const v = videos[c.name];
    if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
    delete urls[c.name];
    c.status = "loading";
    opening = opening.then(() => openCell(c, c.name));
  }

  function variantLabel(v: Variant | undefined): string {
    if (!v) return "";
    if (v.height) return `${v.height}p`;
    const kbps = Math.round((v.bandwidth ?? 0) / 1000);
    return kbps > 0 ? `${kbps} kbps` : "";
  }

  function singleVariantLabel(variants: Variant[] | undefined, resolution?: string | null): string {
    const v = variants?.[0];
    if (!v) return "";
    return v.height ? variantLabel(v) : (resolution || variantLabel(v));
  }

  // Detección de emisiones que se cortan (privado, desconexión o red): la imagen se queda
  // congelada sin que el <video> dé error, así que se vigila si el tiempo avanza y si la
  // sesión sigue grabándose en el motor.
  const STALL_MS = 12_000;
  const GONE_MS = 8_000;
  const progress: Record<string, { t: number; at: number }> = {};
  const missingSince: Record<string, number> = {};
  let stalled = $state<Record<string, "frozen" | "gone" | undefined>>({});

  function checkAlive() {
    const now = Date.now();
    const active = new Set((app.engine?.active ?? []).map((a) => a.name));
    for (const c of cells) {
      if (c.status !== "playing") {
        delete progress[c.name];
        delete missingSince[c.name];
        if (stalled[c.name]) stalled[c.name] = undefined;
        continue;
      }
      const v = videos[c.name];
      if (v && v.error) { retry(c); continue; }
      if (v && v.ended) { c.status = "ended"; continue; }
      if (!v) continue;
      const prev = progress[c.name];
      if (!prev || Math.abs(v.currentTime - prev.t) > 0.3) progress[c.name] = { t: v.currentTime, at: now };
      const frozen = !!prev && !v.paused && now - prev.at > STALL_MS;
      // Si la sesión se reinició con otro nombre, la casilla no está desconectada.
      const nextSession = liveNameFor(c);
      if (active.has(c.name) || (nextSession && nextSession !== c.name)) delete missingSince[c.name];
      else if (!missingSince[c.name]) missingSince[c.name] = now;
      const gone = !!missingSince[c.name] && now - missingSince[c.name] > GONE_MS;
      const next = gone ? "gone" : frozen ? "frozen" : undefined;
      if (stalled[c.name] !== next) {
        stalled[c.name] = next;
        // A frozen player (common when LL-HLS segments expire / 410) won't recover on its
        // own; reopen the cell with a fresh URL instead of staying stuck on "stream stopped".
        if (next === "frozen") retry(c);
      }
    }
  }

  function dropVideo(name: string) {
    if (retryTimers[name]) { clearTimeout(retryTimers[name]); delete retryTimers[name]; }
    players[name]?.destroy();
    delete players[name];
    delete mediaRecovered[name];
    delete progress[name];
    delete missingSince[name];
    stalled[name] = undefined;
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
    order = order.filter((n) => n !== name);
    if (cur === name) cur = ordered[0]?.name ?? null;
    if (!ordered.length) closeAll();
    else applyAudio();
  }

  function clearRetryTimers() {
    for (const [name, timer] of Object.entries(retryTimers)) {
      clearTimeout(timer);
      delete retryTimers[name];
    }
  }

  export function closeAll() {
    liveGen++;
    if (poll) clearInterval(poll);
    poll = null;
    for (const c of cells) { c.status = "closed"; dropVideo(c.name); }
    clearRetryTimers();
    cells = [];
    order = [];
    cur = null;
    if (full) setFull(false);
  }
  onDestroy(() => {
    destroyed = true;
    liveGen++;
    if (poll) clearInterval(poll);
    poll = null;
    for (const c of cells) { c.status = "closed"; dropVideo(c.name); }
    clearRetryTimers();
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
    if (e.defaultPrevented) return;
    if (!visible.length || app.confirm || app.palette || e.isComposing) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
    if (e.key === "Escape" && full) { e.preventDefault(); setFull(false); }
    else if (e.key.toLowerCase() === "f") { e.preventDefault(); setFull(!full); }
    else if (e.key.toLowerCase() === "m") { e.preventDefault(); muted = !muted; applyAudio(); }
    else if (/^[1-9]$/.test(e.key) && ordered[Number(e.key) - 1]) { e.preventDefault(); pick(ordered[Number(e.key) - 1].name); }
  }

  const statusText = (c: Cell) =>
    stalled[c.name]
      ? (stalled[c.name] === "gone" ? t("viewer.offline") : t("viewer.frozen"))
      : c.status === "loading" ? t("viewer.connecting") : c.status === "ended" ? t("viewer.ended") : c.status === "error" ? (c.msg ?? t("viewer.openError")) : "";
</script>

<svelte:window onkeydown={onKey} />

{#if ordered.length}
  <section class="viewer" class:full>
    <div class="stage n{ordered.length}" class:multi={ordered.length > 1}>
      <!-- Se itera en orden de inserción (el DOM no se mueve: mover un <video> puede cortar
           la reproducción) y el orden elegido se aplica con `order` de CSS. -->
      {#each visible as c (c.name)}
        <div
          class="cell"
          class:cur={ordered.length > 1 && c.name === curCell?.name}
          class:over={overName === c.name}
          class:dragging={drag?.active && drag.name === c.name}
          style="order: {pos.get(c.name) ?? 0}"
          data-name={c.name}
          role="presentation"
          onpointerdown={(ev) => startDrag(ev, c.name)}
          onpointermove={moveDrag}
          onpointerup={endDrag}
          onpointercancel={endDrag}
          onclick={() => pickTile(c.name)}
          ondragstart={(ev) => ev.preventDefault()}
        >
          {#if ordered.length > 1}
            <span class="grip" title={t("viewer.moveTile")} aria-hidden="true"><Icon name="grip" size={14} /></span>
          {/if}
          <button
            class="tile-x"
            type="button"
            title={t("viewer.removeTile")}
            aria-label={t("viewer.removeTile")}
            onpointerdown={(ev) => ev.stopPropagation()}
            onclick={(ev) => { ev.stopPropagation(); close(c.name); }}
          ><Icon name="close" size={12} /></button>
          <div class="mpv">
            {#if c.status === "playing"}
              <video
                bind:this={videos[c.name]}
                playsinline
                draggable="false"
                muted={muted || c.name !== curCell?.name}
                onended={() => (c.status = "ended")}
                onplaying={() => {
                  // Solo se perdona el contador tras un rato reproduciendo: así una casilla que
                  // arranca y falla en bucle acaba mostrando el error con su botón.
                  const now = Date.now();
                  if (!playedAt[c.name] || now - playedAt[c.name] > 15_000) tries[c.name] = 0;
                  playedAt[c.name] = now;
                  mediaRecovered[c.name] = false;
                }}
                onerror={() => retry(c)}
              ></video>
            {:else}
              <span class="state">
                <span>{statusText(c)}</span>
                {#if c.status === "error"}
                  <button class="again" onclick={(ev) => { ev.stopPropagation(); manualRetry(c); }}>{t("viewer.retry")}</button>
                {/if}
              </span>
            {/if}
            {#if c.status === "playing" && stalled[c.name]}
              <span class="state frozen">
                <span>{statusText(c)}</span>
                <button class="again" onclick={(ev) => { ev.stopPropagation(); manualRetry(c); }}>{t("viewer.retry")}</button>
              </span>
            {/if}
          </div>
        </div>
      {/each}
      {#if ordered.length === 3}<div class="cell empty-slot" style="order: 3">{t("viewer.emptySlot")}</div>{/if}
    </div>

    {#if curCell}
      <div class="ctrl">
        <div class="who grow">
          <div class="row"><b class="ellipsis">{curCell.user}</b>{#if curCell.platform}<span class="plat-tag {curCell.platform.toLowerCase()}">{curCell.platform}</span>{/if}</div>
          <small class="muted num">
            {#if rec}{t("viewer.recording", { media: rec.media, size: rec.mb >= 1024 ? (rec.mb / 1024).toFixed(2) + " GB" : rec.mb.toFixed(0) + " MB" })}<span class="age {ageLevel(rec.age)}">{t("viewer.lastData", { age: age(rec.age) })}</span>
            {:else}{statusText(curCell) || t("viewer.notRecording")}{/if}
          </small>
        </div>
        {#if (curCell.variants?.length ?? 0) > 1}
          <select class="qual" value={curCell.quality ?? ""} onchange={(ev) => setQuality(ev.currentTarget.value)} title={t("viewer.quality")} aria-label={t("viewer.quality")}>
            <option value="">{t("viewer.qualityAuto")}</option>
            {#each curCell.variants as v}
              <option value={v.height ? String(v.height) : String(v.bandwidth)}>{variantLabel(v)}</option>
            {/each}
          </select>
        {:else if (curCell.variants?.length ?? 0) === 1}
          <span class="qual single" title={t("viewer.quality")}>
            {t("viewer.quality")}: {singleVariantLabel(curCell.variants, rec?.resolution)}
          </span>
        {:else if rec?.resolution}
          <span class="qual single" title={t("live.qualityHint")}>
            {t("viewer.quality")}: {rec.resolution}
          </span>
        {/if}
        <div class="vol">
          <button class="ghost" title={muted ? t("viewer.soundOn") : t("viewer.soundOff")} onclick={() => { muted = !muted; applyAudio(); }}><Icon name={muted ? "mute" : "volume"} size={17} /></button>
          <input type="range" min="0" max="100" bind:value={volume} oninput={onVolume} aria-label={t("viewer.volume")} />
        </div>
        <button class="ghost" title={t("player.profileTitle", { user: curCell.user })} onclick={() => curCell?.platform && openSheet(`${curCell.platform}::${curCell.user}`)}><Icon name="user" size={17} />{t("viewer.profile")}</button>
        <button class="ghost" title={full ? t("viewer.fullOff") : t("viewer.fullOn")} onclick={() => setFull(!full)}><Icon name="expand" size={17} /></button>
        <button class="ghost" title={t("viewer.close")} onclick={closeAll}><Icon name="close" size={17} /></button>
      </div>
    {/if}

    {#if !full}
      <div class="tabs">
        {#each ordered as c, i (c.name)}
          <span class="tab" class:on={c.name === curCell?.name}>
            <button class="tl" onclick={() => pick(c.name)} title={t("viewer.listen", { n: i + 1 })}><b>{i + 1}</b>{c.user}</button>
            <button class="x" title={t("viewer.removeTab")} onclick={() => close(c.name)}><Icon name="close" size={13} /></button>
          </span>
        {/each}
        <span class="hint">{ordered.length < MAX ? t("viewer.hintMore") : ""}{t("viewer.hintKeys")}</span>
        <span class="layout-bar">
          <button class="ghost" title={t("viewer.saveLayout")} disabled={!ordered.length} onclick={saveLayout}><Icon name="plus" size={13} />{t("viewer.saveLayoutShort")}</button>
          {#if layouts.length}
            <select class="layout" aria-label={t("viewer.layouts")} value="" onchange={(e) => { const el = e.currentTarget as HTMLSelectElement; const v = el.value; el.value = ""; if (v === "") return; pickedLayout = Number(v); openLayout(Number(v)); }}>
              <option value="">{t("viewer.layouts")}</option>
              {#each layouts as l, i (l.name + i)}<option value={i}>{l.name} ({l.names.length})</option>{/each}
            </select>
            <button class="ghost" title={t("viewer.deleteLayout")} disabled={pickedLayout < 0} onclick={() => { deleteLayout(pickedLayout); pickedLayout = -1; }}><Icon name="trash" size={13} /></button>
          {/if}
        </span>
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
  /* 5-9 casillas: rejilla de 3 columnas (2 filas para 5-6, 3 para 7-9) */
  .stage.n5, .stage.n6, .stage.n7, .stage.n8, .stage.n9 { grid-template-columns: repeat(3, 1fr); grid-auto-rows: 1fr; }
  .cell { position: relative; min-height: 0; min-width: 0; display: flex; touch-action: none; user-select: none; }
  .stage.multi .cell { cursor: grab; }
  .cell.dragging { cursor: grabbing; opacity: 0.7; }
  .cell.cur { box-shadow: inset 0 0 0 2px var(--accent); }
  .cell.over { outline: 2px dashed var(--accent); outline-offset: -4px; }
  .grip { position: absolute; top: 6px; left: 6px; z-index: 3; width: 22px; height: 22px; display: grid; place-items: center; border-radius: 6px; background: rgba(0, 0, 0, 0.55); color: #fff; opacity: 0.45; pointer-events: none; transition: opacity 0.15s; }
  .cell:hover .grip, .cell.dragging .grip { opacity: 0.95; }
  .tile-x { position: absolute; top: 6px; right: 6px; z-index: 4; width: 22px; height: 22px; padding: 0; display: grid; place-items: center; border-radius: 6px; background: rgba(0, 0, 0, .55); border: 1px solid rgba(255, 255, 255, .12); color: #fff; opacity: .5; transition: opacity .15s, background .15s; }
  .cell:hover .tile-x, .tile-x:focus-visible { opacity: 1; }
  .tile-x:hover { background: rgba(0, 0, 0, .8); border-color: rgba(255, 255, 255, .3); }
  .viewer.full .tile-x { display: none; }
  .mpv { flex: 1; min-height: 0; position: relative; margin: 2px; display: flex; }
  .mpv video { width: 100%; height: 100%; object-fit: contain; background: #000; display: block; }
  .state { position: absolute; inset: 0; display: grid; place-items: center; align-content: center; gap: 10px; text-align: center; padding: 10px; color: var(--muted); }
  .state.frozen { background: rgba(0, 0, 0, 0.55); color: #fff; z-index: 2; }
  .again { padding: 5px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel-2); color: var(--text); font-size: 12.5px; }
  .again:hover { border-color: var(--accent); }
  .empty-slot { display: grid; place-items: center; color: var(--faint); font-size: 13px; text-align: center; padding: 10px; background: var(--thumb-bg); }
  .ctrl { display: flex; align-items: center; gap: 6px; padding: 9px 12px; background: var(--panel); border: 1px solid var(--border); border-top: 0; border-radius: 0 0 var(--radius) var(--radius); }
  .full .ctrl { border-radius: 0; border: 0; border-top: 1px solid var(--border); }
  .who b { font-weight: 650; }
  .who small { display: block; font-size: 12.5px; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: var(--danger-text); font-weight: 600; }
  .vol { display: flex; align-items: center; gap: 4px; margin-right: 4px; }
  .qual { padding: 4px 8px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel-2); color: var(--text); font-size: 12.5px; }
  .qual.single { display: inline-flex; align-items: center; white-space: nowrap; font-weight: 550; }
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
  .hint { color: var(--faint); font-size: 12.5px; margin-left: auto; padding-left: 8px; }
  .layout-bar { display: inline-flex; align-items: center; gap: 6px; }
  .layout-bar .ghost { font-size: 12px; padding: 4px 7px; gap: 4px; }
  .layout { padding: 4px 7px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel-2); color: var(--text); font-size: 12.5px; }
</style>
