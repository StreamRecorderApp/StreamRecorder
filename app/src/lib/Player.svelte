<script lang="ts">
  // Reproductor de la Biblioteca, dentro de la zona principal. El vídeo lo dibuja mpv (ventana nativa
  // colocada encima del hueco); la barra de controles es de la app y va debajo, porque el HTML no
  // puede dibujarse encima de mpv. En pantalla completa se enciende la skin de mpv (suji).
  import { onMount, untrack } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { listen } from "@tauri-apps/api/event";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import { app, confirmDialog, covered, openSheet, toast } from "./store.svelte";
  import { get, post, url } from "./api";
  import Icon from "./Icon.svelte";
  import PlaylistMenu from "./PlaylistMenu.svelte";

  // ---------- motor: el mismo reproductor web en todas las plataformas
  // mpv solo existe incrustado en Windows; para que la app sea igual en Mac y Windows se usa
  // siempre el <video> de la web (WKWebView en Mac, WebView2 en Windows).
  let mpvReady = $state<boolean | null>(null);
  let mpvFailed = $state(false);
  const useMpv = false;
  let outputDir = "";

  let video: HTMLVideoElement | undefined = $state();
  let stage: HTMLDivElement | undefined = $state();
  let speed = $state(1);
  let error = $state(false);
  let paused = $state(false);
  let full = $state(false);
  let volume = $state(100);
  let muted = $state(false);
  let saveTimer: ReturnType<typeof setInterval> | null = null;
  let tab = $state<"next" | "info">("next");

  const current = $derived(app.player ? app.player.list[app.player.idx] : null);

  // Reproducción continua: al acabar un vídeo pasa al siguiente de la lista
  let autoNext = $state((() => { try { return localStorage.getItem("sr_autonext") !== "0"; } catch { return true; } })());
  function toggleAutoNext() {
    autoNext = !autoNext;
    try { localStorage.setItem("sr_autonext", autoNext ? "1" : "0"); } catch {}
  }
  function onEnded() {
    if (!current) return;
    forgetPos(current.p);
    if (autoNext && app.player && app.player.idx < app.player.list.length - 1) go(1);
  }

  async function toggleFav() {
    if (!current) return;
    const on = !current.fav;
    const res = await post<{ ok: boolean; msg?: string }>("/library/favorite", { p: current.p, on }).catch(() => ({ ok: false }));
    if (!res.ok) { toast("No se pudo cambiar el favorito.", "warn"); return; }
    current.fav = on;
    app.player?.onChange?.();
  }

  const mpv = (args: unknown[]) => invoke("mpv_command", { args }).catch(() => null);
  /** suji (la skin de mpv) solo en pantalla completa: en la ventana manda la barra de la app */
  const suji = (on: boolean) => mpv(["change-list", "script-opts", "append", `suji-enabled=${on ? "yes" : "no"}`]);

  // ---------- tiempo y recorte
  let trim = $state(false);
  let tIn = $state<number | null>(null);
  let tOut = $state<number | null>(null);
  let total = $state(0);
  let now = $state(0);
  let saving = $state(false);
  const clock = (t: number | null) => {
    if (t == null || !isFinite(t)) return "--:--";
    const s = Math.floor(t), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + ":" + String(sec).padStart(2, "0");
  };
  const trimLen = $derived(tIn != null && tOut != null && tOut > tIn ? tOut - tIn : null);

  const position = () => (useMpv ? now : (video?.currentTime ?? 0));
  function seekTo(t: number) {
    t = Math.max(0, Math.min(total || t, t));
    now = t;
    if (useMpv) mpv(["seek", t, "absolute+exact"]);
    else if (video) video.currentTime = t;
  }
  function seekBy(d: number) {
    if (useMpv) mpv(["seek", d, "relative"]);
    else if (video) video.currentTime = Math.max(0, Math.min(video.duration || 0, video.currentTime + d));
  }
  function togglePause() {
    if (useMpv) mpv(["cycle", "pause"]);
    else if (video) video.paused ? video.play() : video.pause();
  }
  function setPaused(p: boolean) {
    if (useMpv) mpv(["set_property", "pause", p]);
    else if (video) p ? video.pause() : video.play().catch(() => {});
  }
  function setVolume(v: number) {
    volume = v;
    muted = false;
    if (video) { video.volume = v / 100; video.muted = false; }
    if (useMpv) { mpv(["set_property", "volume", v]); mpv(["set_property", "mute", false]); }
  }
  function toggleMute() {
    muted = !muted;
    if (video) video.muted = muted;
    if (useMpv) mpv(["set_property", "mute", muted]);
  }
  const SPEEDS = [1, 1.25, 1.5, 2, 0.5, 0.75];
  function nextSpeed() {
    speed = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length] ?? 1;
    if (useMpv) mpv(["set_property", "speed", speed]);
    else if (video) video.playbackRate = speed;
  }

  function markIn() {
    tIn = position();
    if (tOut != null && tOut <= tIn) tOut = null;
  }
  function markOut() {
    tOut = position();
    if (tIn == null) tIn = 0;
    if (tOut <= tIn) tIn = 0;
  }
  function previewTrim() {
    if (tIn == null) return;
    seekTo(tIn);
    setPaused(false);
  }
  async function saveTrim() {
    if (!current || trimLen == null || tIn == null || tOut == null) return;
    saving = true;
    const res = await post("/library/trim", { p: current.p, start: tIn, end: tOut }).catch(() => ({ ok: false, msg: "No se pudo contactar con el motor." }));
    saving = false;
    if (!res.ok) { toast(res.msg || "No se pudo recortar.", "warn"); return; }
    toast(`${res.msg} Aparece en la Biblioteca como «${current.user ?? ""} … recorte».`, "ok", 6000);
    trim = false; tIn = null; tOut = null;
    app.player?.onChange?.();
  }
  function resetTrim() { trim = false; tIn = null; tOut = null; }

  // ---------- barra de tiempo: clic/arrastre para saltar; al pasar el ratón, miniatura de thumbfast
  let bar: HTMLDivElement | undefined = $state();
  let hoverT = $state<number | null>(null);
  let dragging = $state(false);
  let thumbInfo: { width: number; height: number; disabled?: boolean; available?: boolean } | null = null;
  const timeAt = (clientX: number) => {
    const r = bar!.getBoundingClientRect();
    return Math.max(0, Math.min(1, (clientX - r.left) / r.width)) * total;
  };
  function barDown(e: PointerEvent) {
    if (!total) return;
    dragging = true;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    seekTo(timeAt(e.clientX));
  }
  function barMove(e: PointerEvent) {
    if (!total) return;
    const t = timeAt(e.clientX);
    hoverT = t;
    if (dragging) { now = t; if (useMpv) mpv(["seek", t, "absolute+keyframes"]); }
    showThumb(t, e.clientX);
  }
  function barUp(e: PointerEvent) {
    if (dragging) { dragging = false; seekTo(timeAt(e.clientX)); }
  }
  function barLeave() {
    hoverT = null;
    thumbUrl = null;
    thumbBucket = -1;
    if (thumbTimer) { clearTimeout(thumbTimer); thumbTimer = null; }
    if (useMpv) mpv(["script-message", "clear"]);
  }
  // Miniatura del segundo sobre el que está el ratón: la genera el motor con ffmpeg y se
  // guarda en caché, así no hay que decodificar el vídeo dos veces en el reproductor.
  let thumbUrl = $state<string | null>(null);
  let thumbX = $state(0);
  let thumbBucket = -1;
  let thumbTimer: ReturnType<typeof setTimeout> | null = null;
  function showThumb(t: number, clientX: number) {
    if (!current || covered() || !bar) return;
    const r = bar.getBoundingClientRect();
    thumbX = Math.max(48, Math.min(r.width - 48, clientX - r.left));
    const bucket = Math.max(0, Math.round(t));
    if (bucket === thumbBucket) return;
    thumbBucket = bucket;
    if (thumbTimer) clearTimeout(thumbTimer);
    const p = current.p;
    thumbTimer = setTimeout(() => {
      if (hoverT == null) return;
      thumbUrl = url(`/library/frame?p=${encodeURIComponent(p)}&t=${bucket}`);
    }, 120);
  }

  // ---------- posición guardada por vídeo
  const posKey = (p: string) => "sr_pos:" + p;
  function forgetPos(p: string) {
    try {
      localStorage.removeItem(posKey(p));
      localStorage.removeItem("sr_dur:" + p);
      localStorage.removeItem("sr_seen:" + p);
    } catch {}
  }
  // Visto: cuando se ha visto un rato (30 s o el 10 %), se marca en el motor (filtro «Sin ver»)
  const markedSeen = new Set<string>();
  function savePos() {
    if (!current || !total) return;
    const t = position();
    if (!markedSeen.has(current.p) && t > Math.min(Math.max(30, total * 0.1), total - 1)) {
      markedSeen.add(current.p);
      post("/library/watched", { ps: [current.p], on: true }).catch(() => markedSeen.delete(current!.p));
    }
    try {
      if (t > 5 && t < total - 10) {
        localStorage.setItem(posKey(current.p), String(Math.floor(t)));
        localStorage.setItem("sr_dur:" + current.p, String(Math.floor(total)));
        localStorage.setItem("sr_seen:" + current.p, String(Date.now()));
      } else forgetPos(current.p);
    } catch {}
  }
  const savedVolume = () => { try { return Number(localStorage.getItem("sr_volume") ?? 1); } catch { return 1; } };

  // ---------- zona de mpv: se coloca encima del hueco del vídeo
  function rect(hidden = false) {
    if (!stage || hidden) return { x: 0, y: 0, w: 0, h: 0 };
    const r = stage.getBoundingClientRect();
    const k = window.devicePixelRatio || 1;
    return { x: Math.round(r.left * k), y: Math.round(r.top * k), w: Math.round(r.width * k), h: Math.round(r.height * k) };
  }
  const coverHidden = $derived(covered());
  function syncRect() {
    if (useMpv && app.player) invoke("mpv_rect", { rect: rect(coverHidden) }).catch(() => {});
  }
  $effect(() => {
    void coverHidden; void trim; void full; void tab;
    if (!useMpv || !stage) return;
    requestAnimationFrame(() => requestAnimationFrame(syncRect));
  });
  $effect(() => {
    if (!useMpv || !stage) return;
    const ro = new ResizeObserver(() => syncRect());
    ro.observe(stage);
    window.addEventListener("resize", syncRect);
    return () => { ro.disconnect(); window.removeEventListener("resize", syncRect); };
  });

  async function setFull(on: boolean) {
    if (full === on) return;
    full = on;
    if (useMpv) suji(on);
    try { await getCurrentWindow().setFullscreen(on); } catch {}
    requestAnimationFrame(() => requestAnimationFrame(syncRect));
  }

  function pathOf(p: string) {
    return outputDir.replace(/[\\/]+$/, "") + "\\" + p.replace(/\//g, "\\");
  }

  onMount(() => {
    volume = Math.round(savedVolume() * 100);
    invoke<boolean>("mpv_available").then((ok) => (mpvReady = ok)).catch(() => (mpvReady = false));
    const un = listen<Record<string, unknown>>("mpv", (e) => {
      const ev = e.payload;
      if (ev.event === "closed") {
        if (app.player && useMpv) { mpvFailed = true; toast("mpv se cerró: se usa el reproductor básico.", "warn"); }
        return;
      }
      if (ev.event === "client-message") {
        const args = ev.args as string[];
        if (args?.[0] === "sr-key") key(args[1]);
        else if (args?.[0] === "thumbfast-info") { try { thumbInfo = JSON.parse(args[1]); } catch {} }
        return;
      }
      if (ev.event !== "property-change") return;
      const v = ev.data;
      switch (ev.name) {
        case "time-pos": if (typeof v === "number" && !dragging) now = v; break;
        case "duration": if (typeof v === "number") total = v; break;
        case "pause": paused = !!v; break;
        case "fullscreen": if (app.player) setFull(!!v); break;
        case "volume": if (typeof v === "number") { volume = Math.round(v); try { localStorage.setItem("sr_volume", String(v / 100)); } catch {} } break;
        case "mute": muted = !!v; break;
        case "speed": if (typeof v === "number") speed = v; break;
        case "eof-reached": if (v) onEnded(); break;
      }
    });
    return () => {
      un.then((f) => f());
      savePos();
      if (saveTimer) clearInterval(saveTimer);
      if (full) getCurrentWindow().setFullscreen(false).catch(() => {});
      if (useMpv) { mpv(["script-message", "clear"]); suji(true); }
      release();
    };
  });

  // ---------- cargar el vídeo cuando cambia el elemento actual
  $effect(() => {
    if (!current) return;
    const item = current;
    thumbBucket = -1;
    thumbUrl = null;
    untrack(() => {
      error = false;
      resetTrim();
      now = 0;
      total = 0;
      const resume = Number(localStorage.getItem(posKey(item.p)) ?? 0);
      if (saveTimer) clearInterval(saveTimer);
      saveTimer = setInterval(savePos, 5000);
      if (useMpv) {
        requestAnimationFrame(async () => {
          // Se pregunta al abrir: la carpeta puede haber cambiado en Ajustes
          try { outputDir = (await get<{ paths: { output_dir: string } }>("/api/settings")).paths.output_dir; } catch {}
          invoke("mpv_open", {
            path: pathOf(item.p),
            start: resume > 0 ? resume : 0,
            rect: rect(coverHidden),
            volume: savedVolume() * 100,
            userAgent: null,
            referrer: null,
          })
            .then(() => { suji(full); mpv(["set_property", "speed", speed]); })
            .catch((err) => { mpvFailed = true; toast(`mpv no pudo abrir el vídeo (${err}); se usa el reproductor básico.`, "warn", 7000); });
        });
      } else if (video) {
        video.src = url("/library/video?p=" + encodeURIComponent(item.p));
        video.playbackRate = speed;
        video.volume = savedVolume();
        video.onloadedmetadata = () => { if (resume > 0 && video && resume < video.duration - 10) video.currentTime = resume; };
        video.play().catch(() => {});
      }
    });
  });

  // Si mpv falla a mitad, el vídeo pasa al reproductor básico
  $effect(() => {
    if (mpvFailed && video && current && !video.getAttribute("src")) {
      untrack(() => {
        video!.src = url("/library/video?p=" + encodeURIComponent(current!.p));
        video!.play().catch(() => {});
      });
    }
  });

  function go(delta: number) {
    if (!app.player) return;
    savePos();
    const n = app.player.list.length;
    app.player.idx = (app.player.idx + delta + n) % n;
  }
  function playAt(i: number) {
    if (!app.player || i === app.player.idx) return;
    savePos();
    app.player.idx = i;
  }

  async function release() {
    if (useMpv) await invoke("mpv_stop").catch(() => {});
    if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
  }

  function close() {
    app.player = null; // al desmontarse guarda la posición y suelta el vídeo
  }

  async function action(a: "play" | "folder") {
    if (!current) return;
    if (a === "play") setPaused(true);
    const res = await post("/library/action", { p: current.p, action: a });
    if (!res.ok) toast(res.msg || "No se pudo.", "warn");
  }

  async function remove() {
    if (!current || !app.player) return;
    if (!(await confirmDialog("¿Borrar este vídeo?", current.name, { ok: "Borrar", danger: true }))) return;
    await release(); // soltar el archivo antes de borrarlo
    const res = await post("/library/action", { p: current.p, action: "delete" });
    if (!res.ok) { toast(res.msg || "No se pudo borrar.", "warn"); return; }
    toast("Vídeo borrado.");
    app.player.onChange?.();
    app.player.list.splice(app.player.idx, 1);
    if (!app.player.list.length) close();
    else app.player.idx = Math.min(app.player.idx, app.player.list.length - 1);
  }

  // Teclas: las que se pulsan con el vídeo (mpv) activo llegan como "sr-key"; las demás, aquí
  function key(k: string) {
    if (!app.player || app.confirm) return;
    if (k === "next") go(1);
    else if (k === "prev") go(-1);
    else if (k === "mark-in" && trim) markIn();
    else if (k === "mark-out" && trim) markOut();
    else if (k === "escape") full ? (useMpv ? mpv(["set_property", "fullscreen", false]) : setFull(false)) : close();
  }

  function onKey(e: KeyboardEvent) {
    if (!app.player || app.confirm || app.palette) return;
    const t = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
    const keys: Record<string, () => void> = {
      " ": togglePause,
      ArrowRight: () => seekBy(10),
      ArrowLeft: () => seekBy(-10),
      ArrowUp: () => (useMpv ? mpv(["add", "volume", 5]) : video && (video.volume = Math.min(1, video.volume + 0.1))),
      ArrowDown: () => (useMpv ? mpv(["add", "volume", -5]) : video && (video.volume = Math.max(0, video.volume - 0.1))),
      f: () => (useMpv ? mpv(["cycle", "fullscreen"]) : document.fullscreenElement ? document.exitFullscreen() : video?.requestFullscreen()),
      m: toggleMute,
      n: () => key("next"),
      p: () => key("prev"),
      i: () => key("mark-in"),
      o: () => key("mark-out"),
      Escape: () => { if (!document.fullscreenElement) key("escape"); },
    };
    const fn = keys[e.key] ?? keys[e.key.toLowerCase()];
    if (fn) { e.preventDefault(); fn(); }
  }

  const thumb = (p: string) => url(`/library/thumb?p=${encodeURIComponent(p)}`);
  const pct = (t: number | null) => (total && t != null ? `${(t / total) * 100}%` : "0%");
</script>

<svelte:window onkeydown={onKey} />

{#if app.player && current}
  <div class="player" class:full>
    <div class="main">
      <div class="top">
        <button class="ghost back" onclick={close} title="Volver (Esc)"><Icon name="back" size={16} />Volver</button>
        <span class="faint">·</span>
        <span class="muted small">{app.player.idx + 1} de {app.player.list.length}</span>
      </div>

      <div class="stage" bind:this={stage} role="presentation" ondblclick={() => setFull(!full)}>
        {#if useMpv}
          {#if coverHidden}<div class="cover muted">El vídeo vuelve al cerrar el menú</div>{/if}
        {:else}
          <!-- svelte-ignore a11y_media_has_caption -->
          <video bind:this={video} controls={full} preload="metadata"
            onerror={() => { if (video?.getAttribute("src")) error = true; }}
            onvolumechange={() => { try { localStorage.setItem("sr_volume", String(video?.volume ?? 1)); } catch {} }}
            ontimeupdate={() => (now = video?.currentTime ?? 0)}
            ondurationchange={() => (total = Number.isFinite(video?.duration) ? video!.duration : 0)}
            onplay={() => (paused = false)} onpause={() => (paused = true)}
            onended={onEnded}></video>
          {#if error}
            <div class="err">
              <p>No se puede reproducir dentro de la app. Si el vídeo se grabó en H.265/AV1, Windows necesita sus extensiones de vídeo; si no, puede que el archivo esté dañado.</p>
              <button class="primary" onclick={() => action("play")}><Icon name="external" />Abrir en el reproductor de Windows</button>
            </div>
          {/if}
        {/if}
      </div>

      {#if !full}
        <div class="pbar">
          <div class="tl" bind:this={bar} role="slider" tabindex="-1" aria-label="Posición" aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)}
            onpointerdown={barDown} onpointermove={barMove} onpointerup={barUp} onpointerleave={barLeave}>
            <div class="track">
              {#if trim && tIn != null}<span class="trange" class:open={tOut == null} style:left={pct(tIn)} style:width={total ? `${(((tOut ?? total) - tIn) / total) * 100}%` : "0"}></span>{/if}
              <span class="done" style:width={pct(now)}></span>
              {#if hoverT != null}<span class="ghostline" style:left={pct(hoverT)}></span>{/if}
              <span class="knob" style:left={pct(now)}></span>
            </div>
            {#if thumbUrl && hoverT != null}
              <div class="thumb-pop" style:left="{thumbX}px"><img src={thumbUrl} alt="" onerror={() => (thumbUrl = null)} /></div>
            {/if}
          </div>
          <div class="ctl">
            <button class="ghost play" title={paused ? "Reproducir (espacio)" : "Pausa (espacio)"} onclick={togglePause}><Icon name={paused ? "play" : "pause"} size={18} /></button>
            <button class="ghost" title="−10 s (←)" onclick={() => seekBy(-10)}><Icon name="rewind" size={17} /></button>
            <button class="ghost" title="+10 s (→)" onclick={() => seekBy(10)}><Icon name="forward" size={17} /></button>
            <button class="ghost" title="Anterior (P)" disabled={app.player.list.length < 2} onclick={() => go(-1)}><Icon name="prev" size={16} /></button>
            <button class="ghost" title="Siguiente (N)" disabled={app.player.list.length < 2} onclick={() => go(1)}><Icon name="next" size={16} /></button>
            <span class="time num"><b>{clock(now)}</b> / {clock(total)}{#if hoverT != null}<span class="to"> · ir a {clock(hoverT)}</span>{/if}</span>
            <span class="grow"></span>
            <button class="ghost" class:on-trim={trim} title="Recortar un trozo" onclick={() => (trim ? resetTrim() : (trim = true))}><Icon name="cut" size={16} /></button>
            <button class="ghost speed num" title="Velocidad (clic para cambiar)" onclick={nextSpeed}>{speed}×</button>
            <button class="ghost" title={muted ? "Activar sonido (M)" : "Silenciar (M)"} onclick={toggleMute}><Icon name={muted || !volume ? "mute" : "volume"} size={17} /></button>
            <input class="vol" type="range" min="0" max="100" value={volume} oninput={(e) => setVolume(Number((e.currentTarget as HTMLInputElement).value))} aria-label="Volumen" />
            <button class="ghost" title="Pantalla completa (F o doble clic en el vídeo)" onclick={() => setFull(!full)}><Icon name="expand" size={17} /></button>
          </div>
        </div>
      {/if}

      {#if trim && !full}
        <div class="trim">
          <button onclick={markIn} title="Marcar el inicio en el punto actual (I)"><Icon name="mark-in" size={16} />Inicio <b class="num">{clock(tIn)}</b></button>
          <button onclick={markOut} title="Marcar el final en el punto actual (O)"><Icon name="mark-out" size={16} />Final <b class="num">{clock(tOut)}</b></button>
          <span class="muted small grow">{trimLen != null ? `Recorte de ${clock(trimLen)}. El original no se toca.` : "Coloca el vídeo y marca inicio (I) y final (O). El original no se toca."}</span>
          <button class="ghost" onclick={previewTrim} disabled={tIn == null}><Icon name="play" size={14} />Ver desde el inicio</button>
          <button class="primary" onclick={saveTrim} disabled={trimLen == null || saving}><Icon name="cut" size={16} />{saving ? "Guardando…" : "Guardar recorte"}</button>
          <button class="ghost" title="Cancelar" onclick={resetTrim}><Icon name="close" size={16} /></button>
        </div>
      {/if}

      {#if !full}
        <div class="meta">
          <div class="grow">
            <div class="title row">
              {#if current.user && current.platform}
                <button class="link ellipsis" title="Ficha de {current.user}" onclick={() => openSheet(`${current.platform}::${current.user}`)}>{current.user}</button>
              {:else}<span class="ellipsis">{current.user ?? current.name}</span>{/if}
              {#if current.platform}<span class="plat-tag {current.platform.toLowerCase()}">{current.platform}</span>{/if}
            </div>
            <div class="muted small">{[current.date, current.duration, current.size].filter(Boolean).join(" · ")}</div>
          </div>
          <div class="acts">
            <button class="sm" class:fav-on={current.fav} title={current.fav ? "Quitar de favoritos" : "Favorito (no se borra en la limpieza automática)"} onclick={toggleFav}><Icon name={current.fav ? "star-fill" : "star"} size={15} />Favorito</button>
            <PlaylistMenu ps={() => (current ? [current.p] : [])} label="A una lista" up />
            <button class="sm ghost" title="Mostrar en la carpeta" onclick={() => action("folder")}><Icon name="folder" size={15} />Carpeta</button>
            <button class="sm ghost" title="Abrir en el reproductor de Windows" onclick={() => action("play")}><Icon name="external" size={15} /></button>
            <button class="sm ghost danger-hover" title="Borrar el vídeo" onclick={remove}><Icon name="trash" size={15} /></button>
          </div>
        </div>
      {/if}
    </div>

    {#if !full}
      <aside class="side">
        <div class="tabs">
          <button class:on={tab === "next"} onclick={() => (tab = "next")}>A continuación</button>
          <button class:on={tab === "info"} onclick={() => (tab = "info")}>Detalles</button>
        </div>
        {#if tab === "next"}
          <div class="auto">
            <span>Reproducción continua</span>
            <button class="sw" class:on={autoNext} role="switch" aria-checked={autoNext} aria-label="Reproducción continua" onclick={toggleAutoNext}></button>
          </div>
          <div class="upn">
            {#each app.player.list as it, i (it.p)}
              <button class="un" class:cur={i === app.player.idx} onclick={() => playAt(i)}>
                <span class="im"><img loading="lazy" src={thumb(it.p)} alt="" />{#if it.duration}<span class="dur num">{it.duration}</span>{/if}</span>
                <span class="tx">
                  {#if i === app.player.idx}<span class="now">Reproduciendo</span>{/if}
                  <b class="ellipsis">{it.user ?? it.name}</b>
                  <small>{[it.platform, it.date].filter(Boolean).join(" · ")}</small>
                  {#if it.size}<small>{it.size}</small>{/if}
                </span>
              </button>
            {/each}
          </div>
        {:else}
          <dl class="kv">
            <dt>Archivo</dt><dd class="mono">{current.name}</dd>
            {#if current.date}<dt>Fecha</dt><dd>{current.date}</dd>{/if}
            {#if current.duration}<dt>Duración</dt><dd class="num">{current.duration}</dd>{/if}
            {#if current.size}<dt>Tamaño</dt><dd class="num">{current.size}</dd>{/if}
            <dt>Reproductor</dt><dd>{useMpv ? "mpv integrado" : "básico (sin mpv)"}</dd>
          </dl>
          <div class="keys">
            <h4>Teclas</h4>
            <p>Espacio pausa · ←/→ ±10 s · ↑/↓ volumen · M silenciar · F pantalla completa · N/P siguiente/anterior · I/O inicio/final del recorte · Esc volver{#if useMpv} · , y . fotograma a fotograma · S captura{/if}</p>
          </div>
        {/if}
      </aside>
    {/if}
  </div>
{/if}

<style>
  .player { height: 100%; display: grid; grid-template-columns: minmax(0, 1fr) 340px; min-height: 0; }
  .player.full { position: fixed; inset: 0; z-index: 150; background: #000; grid-template-columns: 1fr; }
  .main { display: flex; flex-direction: column; min-height: 0; padding: 14px 18px 16px 20px; }
  .full .main { padding: 0; }
  .top { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
  .full .top { display: none; }
  .back { color: var(--muted); padding: 4px 8px 4px 4px; }
  .stage { flex: 1; min-height: 0; position: relative; background: #000; border-radius: 10px 10px 0 0; display: grid; place-items: center; overflow: hidden; }
  .full .stage { border-radius: 0; }
  .cover { padding: 20px; text-align: center; }
  video { width: 100%; height: 100%; display: block; background: #000; }
  .err { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; text-align: center; padding: 30px; background: #0b0e13; color: #ffd38a; }

  .pbar { background: var(--panel); border: 1px solid var(--border); border-top: 0; border-radius: 0 0 10px 10px; padding: 4px 10px 6px; }
  .tl { position: relative; height: 20px; display: flex; align-items: center; cursor: pointer; touch-action: none; }
  .track { position: relative; width: 100%; height: 5px; border-radius: 9px; background: #2a303a; transition: height .1s; }
  .tl:hover .track { height: 7px; }
  .done { position: absolute; inset: 0 auto 0 0; background: var(--live); border-radius: 9px; }
  .trange { position: absolute; top: -3px; bottom: -3px; background: rgba(242, 178, 69, .35); border-left: 2px solid var(--amber); border-right: 2px solid var(--amber); }
  .trange.open { border-right: 0; }
  .ghostline { position: absolute; top: -4px; bottom: -4px; width: 2px; margin-left: -1px; background: rgba(255,255,255,.7); }
  .knob { position: absolute; top: 50%; width: 13px; height: 13px; margin: -6.5px 0 0 -6.5px; border-radius: 50%; background: #fff; box-shadow: 0 1px 4px rgba(0,0,0,.5); opacity: 0; transition: opacity .1s; }
  .tl:hover .knob, .tl:active .knob { opacity: 1; }
  .thumb-pop { position: absolute; bottom: 26px; transform: translateX(-50%); pointer-events: none; border: 1px solid var(--border); border-radius: 6px; overflow: hidden; background: #000; box-shadow: 0 6px 18px rgba(0,0,0,.55); z-index: 3; }
  .thumb-pop img { display: block; width: 160px; height: auto; }
  .ctl { display: flex; align-items: center; gap: 2px; }
  .ctl .ghost { padding: 7px; }
  .ctl .play { color: var(--text); }
  .time { font-size: 13px; color: var(--muted); margin-left: 8px; white-space: nowrap; }
  .time b { color: var(--text); font-weight: 500; }
  .time .to { color: var(--faint); }
  .speed { font-size: 13px; font-weight: 600; min-width: 46px; }
  .vol { width: 90px; accent-color: var(--text); margin: 0 6px 0 2px; }
  .on-trim { color: var(--amber) !important; background: var(--hover) !important; }

  .trim { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 10px; padding: 8px 10px; border-radius: 10px; background: #221b0c; border: 1px solid rgba(242, 178, 69, .4); }
  .trim b { font-weight: 600; }

  .meta { display: flex; align-items: flex-start; gap: 14px; margin-top: 12px; }
  .title { font-size: 19px; font-weight: 650; gap: 10px; }
  .acts { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
  .fav-on { color: #fbbf24 !important; border-color: rgba(251, 191, 36, .45) !important; }

  .side { border-left: 1px solid var(--border); background: var(--panel); display: flex; flex-direction: column; min-height: 0; }
  .tabs { display: flex; padding: 0 10px; border-bottom: 1px solid var(--border); }
  .tabs button { background: transparent; border: 0; border-radius: 0; padding: 12px 10px; color: var(--muted); border-bottom: 2px solid transparent; font-size: 13.5px; }
  .tabs button:hover { color: var(--text); background: transparent; }
  .tabs button.on { color: var(--text); border-bottom-color: var(--accent); }
  .auto { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px 6px; font-size: 13px; color: var(--muted); }
  .upn { overflow: auto; padding: 4px 8px 14px; }
  .un { width: 100%; display: grid; grid-template-columns: 124px minmax(0, 1fr); gap: 10px; padding: 6px; border-radius: 8px; background: transparent; border: 0; text-align: left; justify-items: start; align-items: start; font-weight: 400; }
  .un:hover { background: var(--panel-2); }
  .un.cur { background: var(--panel-2); }
  .im { position: relative; width: 124px; aspect-ratio: 16/9; border-radius: 6px; overflow: hidden; background: #07090d; }
  .im img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .dur { position: absolute; right: 4px; bottom: 4px; font-size: 11px; font-weight: 600; padding: 0 4px; border-radius: 4px; background: rgba(0,0,0,.75); }
  .tx { display: flex; flex-direction: column; min-width: 0; width: 100%; }
  .tx b { font-size: 13.5px; font-weight: 600; }
  .tx small { color: var(--faint); font-size: 12px; }
  .now { color: var(--accent); font-size: 12px; font-weight: 600; }
  .kv { display: grid; grid-template-columns: auto 1fr; gap: 8px 14px; padding: 14px; margin: 0; font-size: 13px; }
  .kv dt { color: var(--faint); } .kv dd { margin: 0; word-break: break-all; }
  .keys { padding: 0 14px 14px; }
  .keys h4 { margin: 0 0 4px; font-size: 12px; color: var(--faint); font-weight: 600; }
  .keys p { margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.6; }
</style>
