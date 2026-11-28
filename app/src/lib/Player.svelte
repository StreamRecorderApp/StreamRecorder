<script lang="ts">
  import { onMount, untrack } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { listen } from "@tauri-apps/api/event";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import { app, confirmDialog, toast } from "./store.svelte";
  import { get, post, url } from "./api";
  import Icon from "./Icon.svelte";
  import PlaylistMenu from "./PlaylistMenu.svelte";

  // ---------- motor de reproducción: mpv integrado (si está) o el reproductor de la web (respaldo)
  let mpvReady = $state<boolean | null>(null);
  let mpvFailed = $state(false);
  const useMpv = $derived(mpvReady === true && !mpvFailed);
  let outputDir = "";

  let video: HTMLVideoElement | undefined = $state();
  let stage: HTMLDivElement | undefined = $state();
  let speed = $state(1);
  let error = $state(false);
  let paused = $state(false);
  let full = $state(false);
  let saveTimer: ReturnType<typeof setInterval> | null = null;

  const current = $derived(app.player ? app.player.list[app.player.idx] : null);
  const isLive = $derived(!!current?.live);

  // Reproducción continua: al acabar un vídeo pasa al siguiente de la lista
  let autoNext = $state((() => { try { return localStorage.getItem("sr_autonext") !== "0"; } catch { return true; } })());
  function toggleAutoNext() {
    autoNext = !autoNext;
    try { localStorage.setItem("sr_autonext", autoNext ? "1" : "0"); } catch {}
    toast(autoNext ? "Reproducción continua activada." : "Reproducción continua desactivada.");
  }
  function onEnded() {
    if (!current || isLive) return;
    forgetPos(current.p);
    if (autoNext && app.player && app.player.idx < app.player.list.length - 1) go(1);
  }

  async function toggleFav() {
    if (!current || isLive) return;
    const on = !current.fav;
    const res = await post<{ ok: boolean; msg?: string }>("/library/favorite", { p: current.p, on }).catch(() => ({ ok: false }));
    if (!res.ok) { toast("No se pudo cambiar el favorito.", "warn"); return; }
    current.fav = on;
    app.player?.onChange?.();
  }

  const mpv = (args: unknown[]) => invoke("mpv_command", { args }).catch(() => null);

  // ---------- recorte
  let trim = $state(false);
  let tIn = $state<number | null>(null);
  let tOut = $state<number | null>(null);
  let total = $state(0);
  let now = $state(0);
  let saving = $state(false);
  const clock = (t: number | null) => {
    if (t == null) return "--:--";
    const s = Math.floor(t), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + ":" + String(sec).padStart(2, "0");
  };
  const trimLen = $derived(tIn != null && tOut != null && tOut > tIn ? tOut - tIn : null);

  const position = () => (useMpv ? now : (video?.currentTime ?? 0));
  function seekTo(t: number) {
    t = Math.max(0, Math.min(total || t, t));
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

  function markIn() {
    tIn = position();
    if (tOut != null && tOut <= tIn) tOut = null;
  }
  function markOut() {
    tOut = position();
    if (tIn == null) tIn = 0;
    if (tOut <= tIn) tIn = 0;
  }
  function seekBar(e: MouseEvent) {
    if (!total) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    seekTo(((e.clientX - r.left) / r.width) * total);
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
    if (!current || !total || isLive) return;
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

  // ---------- zona de mpv: se coloca encima del hueco del reproductor
  function rect(hidden = false) {
    if (!stage || hidden) return { x: 0, y: 0, w: 0, h: 0 };
    const r = stage.getBoundingClientRect();
    const k = window.devicePixelRatio || 1;
    return { x: Math.round(r.left * k), y: Math.round(r.top * k), w: Math.round(r.width * k), h: Math.round(r.height * k) };
  }
  const coverHidden = $derived(!!app.confirm || app.popup); // los diálogos de la app no se verían debajo de mpv
  function syncRect() {
    if (useMpv && app.player) invoke("mpv_rect", { rect: rect(coverHidden) }).catch(() => {});
  }
  $effect(() => {
    void coverHidden; void trim; void full;
    if (!useMpv || !stage) return;
    requestAnimationFrame(syncRect);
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
    try { await getCurrentWindow().setFullscreen(on); } catch {}
    requestAnimationFrame(() => requestAnimationFrame(syncRect));
  }

  function pathOf(p: string) {
    return outputDir.replace(/[\\/]+$/, "") + "\\" + p.replace(/\//g, "\\");
  }

  onMount(() => {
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
        return;
      }
      if (ev.event !== "property-change") return;
      const v = ev.data;
      switch (ev.name) {
        case "time-pos": if (typeof v === "number") now = v; break;
        case "duration": if (typeof v === "number") total = v; break;
        case "pause": paused = !!v; break;
        case "fullscreen": if (app.player) setFull(!!v); break;
        case "volume": if (typeof v === "number") try { localStorage.setItem("sr_volume", String(v / 100)); } catch {} break;
        case "speed": if (typeof v === "number") speed = v; break;
        case "eof-reached": if (v) onEnded(); break;
      }
    });
    return () => { un.then((f) => f()); };
  });

  // ---------- cargar el vídeo cuando cambia el elemento actual
  $effect(() => {
    if (!current || mpvReady === null) return;
    const item = current;
    untrack(() => {
      error = false;
      resetTrim();
      now = 0;
      total = 0;
      const resume = item.live ? 0 : Number(localStorage.getItem(posKey(item.p)) ?? 0);
      if (saveTimer) clearInterval(saveTimer);
      saveTimer = setInterval(savePos, 5000);
      if (useMpv) {
        requestAnimationFrame(async () => {
          // Se pregunta al abrir (no al arrancar la app: entonces aún no se sabe a qué motor conectarse,
          // y la carpeta puede haber cambiado en Ajustes)
          if (!item.live) {
            try { outputDir = (await get<{ paths: { output_dir: string } }>("/api/settings")).paths.output_dir; } catch {}
          }
          invoke("mpv_open", {
            path: item.live ? item.live.url : pathOf(item.p),
            start: resume > 0 ? resume : 0,
            rect: rect(coverHidden),
            volume: savedVolume() * 100,
            userAgent: item.live?.user_agent ?? null,
            referrer: item.live?.referrer ?? null,
          })
            .then(() => mpv(["set_property", "speed", speed]))
            .catch((err) => { mpvFailed = true; toast(`mpv no pudo abrir el vídeo (${err}); se usa el reproductor básico.`, "warn", 7000); });
        });
      } else if (item.live) {
        toast("Para ver en directo hace falta el reproductor mpv.", "warn");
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

  function changeSpeed() {
    if (useMpv) mpv(["set_property", "speed", speed]);
    else if (video) video.playbackRate = speed;
  }

  function go(delta: number) {
    if (!app.player) return;
    savePos();
    const n = app.player.list.length;
    app.player.idx = (app.player.idx + delta + n) % n;
  }

  async function release() {
    if (useMpv) await invoke("mpv_stop").catch(() => {});
    if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
  }

  function close() {
    savePos();
    if (saveTimer) clearInterval(saveTimer);
    if (full) setFull(false);
    release();
    app.player = null;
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
    else if (isLive && (k === "next" || k === "prev")) return;
    else if (k === "mark-in" && trim) markIn();
    else if (k === "mark-out" && trim) markOut();
    else if (k === "escape") full ? (useMpv ? mpv(["set_property", "fullscreen", false]) : setFull(false)) : close();
  }

  function onKey(e: KeyboardEvent) {
    if (!app.player || app.confirm) return;
    const t = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
    const keys: Record<string, () => void> = {
      " ": togglePause,
      ArrowRight: () => seekBy(10),
      ArrowLeft: () => seekBy(-10),
      ArrowUp: () => (useMpv ? mpv(["add", "volume", 5]) : video && (video.volume = Math.min(1, video.volume + 0.1))),
      ArrowDown: () => (useMpv ? mpv(["add", "volume", -5]) : video && (video.volume = Math.max(0, video.volume - 0.1))),
      f: () => (useMpv ? mpv(["cycle", "fullscreen"]) : document.fullscreenElement ? document.exitFullscreen() : video?.requestFullscreen()),
      n: () => key("next"),
      p: () => key("prev"),
      i: () => key("mark-in"),
      o: () => key("mark-out"),
      Escape: () => { if (!document.fullscreenElement) key("escape"); },
    };
    const fn = keys[e.key] ?? keys[e.key.toLowerCase()];
    if (fn) { e.preventDefault(); fn(); }
  }
</script>

<svelte:window onkeydown={onKey} />

{#if app.player && current}
  <div class="overlay" class:full role="presentation" onclick={(e) => e.target === e.currentTarget && close()}>
    <div class="box" class:mpv={useMpv} style:--trim-h={trim ? "110px" : "0px"}>
      <div class="top">
        <div class="grow">
          <div class="title ellipsis row">{#if isLive}<span class="live-pill"><span class="dot"></span>EN DIRECTO</span>{/if}{current.user ?? current.name}</div>
          <div class="muted small ellipsis">
            {#if isLive}{current.platform} · lo que se ve ahora en la emisión (la grabación sigue aparte){:else}
            {[current.platform, current.date, current.duration, current.size, `${app.player.idx + 1} de ${app.player.list.length}`].filter(Boolean).join(" · ")}{/if}
          </div>
        </div>
        {#if !useMpv}
          <select bind:value={speed} onchange={changeSpeed} title="Velocidad">
            {#each [0.5, 1, 1.25, 1.5, 2, 3] as s}<option value={s}>{s}x</option>{/each}
          </select>
        {/if}
        {#if !isLive}
          <button class="ghost" class:fav-on={current.fav} title={current.fav ? "Quitar de favoritos" : "Añadir a favoritos (no se borra en la limpieza automática)"} onclick={toggleFav}><Icon name={current.fav ? "star-fill" : "star"} /></button>
          <PlaylistMenu ps={() => (current ? [current.p] : [])} />
          <button class="ghost" class:on-next={autoNext} title={autoNext ? "Reproducción continua: activada (al acabar pasa al siguiente)" : "Reproducción continua: desactivada"} onclick={toggleAutoNext}><Icon name="autonext" /></button>
          <button class="ghost" title="Anterior (P)" onclick={() => go(-1)} disabled={app.player.list.length < 2}><Icon name="prev" /></button>
          <button class="ghost" title="Siguiente (N)" onclick={() => go(1)} disabled={app.player.list.length < 2}><Icon name="next" /></button>
          <button class="ghost" class:on-trim={trim} title="Recortar un trozo" onclick={() => (trim ? resetTrim() : (trim = true))}><Icon name="cut" /></button>
          <button class="ghost" title="Mostrar en la carpeta" onclick={() => action("folder")}><Icon name="folder" /></button>
          <button class="ghost" title="Abrir en el reproductor de Windows" onclick={() => action("play")}><Icon name="external" /></button>
          <button class="ghost danger-hover" title="Borrar vídeo" onclick={remove}><Icon name="trash" /></button>
        {/if}
        <button class="ghost" title="Cerrar (Esc)" onclick={close}><Icon name="close" /></button>
      </div>
      <div class="stage" bind:this={stage}>
        {#if useMpv}
          {#if coverHidden}<div class="cover muted">Vídeo en pausa mientras hay un aviso abierto</div>{/if}
        {:else}
          <!-- svelte-ignore a11y_media_has_caption -->
          <video bind:this={video} controls preload="metadata"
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
      {#if trim}
        <div class="trim">
          <div class="tbar" role="presentation" onclick={seekBar} title="Clic para ir a ese punto">
            {#if total}
              {#if tIn != null}<span class="range" style:left="{(tIn / total) * 100}%" style:width="{(((tOut ?? total) - tIn) / total) * 100}%" class:open={tOut == null}></span>{/if}
              <span class="head" style:left="{(now / total) * 100}%"></span>
            {/if}
          </div>
          <div class="tctl">
            <button onclick={markIn} title="Marcar el inicio en el punto actual (I)"><Icon name="mark-in" size={16} />Inicio <b class="mono">{clock(tIn)}</b></button>
            <button onclick={markOut} title="Marcar el final en el punto actual (O)"><Icon name="mark-out" size={16} />Final <b class="mono">{clock(tOut)}</b></button>
            <span class="muted small">{trimLen != null ? `Duración del recorte: ${clock(trimLen)}` : "Coloca el vídeo donde quieras y marca inicio y final"}</span>
            <span class="grow"></span>
            <button class="ghost" onclick={previewTrim} disabled={tIn == null}><Icon name="play" size={14} />Ver desde el inicio</button>
            <button class="primary" onclick={saveTrim} disabled={trimLen == null || saving}><Icon name="cut" size={16} />{saving ? "Guardando…" : "Guardar recorte"}</button>
            <button class="ghost" title="Cancelar" onclick={resetTrim}><Icon name="close" size={16} /></button>
          </div>
          <div class="faint small">El original no se toca. Se guarda sin recodificar (es instantáneo), así que puede empezar uno o dos segundos antes de lo marcado.</div>
        </div>
      {/if}
      <div class="foot faint small">{#if trim}I/O: marcar inicio/final · {/if}Espacio: pausa · ←/→: ±10 s · ↑/↓: volumen · F o doble clic: pantalla completa · N/P: siguiente/anterior · Esc: cerrar{#if useMpv} · , y .: fotograma a fotograma · S: captura{/if}</div>
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; background: rgba(4,5,8,.9); z-index: 150; display: grid; place-items: center; padding: 12px; }
  .box { width: 100%; max-height: 100%; display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
  .top { display: flex; align-items: center; gap: 4px; padding: 10px 12px 10px 16px; border-bottom: 1px solid var(--border); }
  .title { font-weight: 650; }
  .small { font-size: .8rem; }
  select { margin-right: 6px; padding: 4px 6px; }
  .stage { position: relative; background: #000; display: grid; place-items: center; min-height: 200px; }
  /* con mpv el hueco tiene tamaño fijo: mpv dibuja encima (ventana nativa) */
  .box.mpv { width: 100%; height: 100%; }
  .box.mpv .stage { flex: 1; min-height: 0; }
  .cover { padding: 20px; text-align: center; }
  video { width: 100%; max-height: calc(100vh - 140px); display: block; background: #000; }
  .err { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; text-align: center; padding: 30px; background: #0b0e13; color: #fcd34d; }
  .on-trim { color: var(--amber) !important; background: var(--hover) !important; }
  .on-next { color: #93c5fd !important; }
  .fav-on { color: #fbbf24 !important; }
  .title.row { gap: 8px; }
  .live-pill { display: inline-flex; align-items: center; gap: 6px; font-size: .68rem; font-weight: 800; letter-spacing: .06em; padding: 2px 8px; border-radius: 6px; background: rgba(239, 68, 68, .16); color: #fca5a5; border: 1px solid rgba(239, 68, 68, .45); }
  .live-pill .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--red); animation: pulse 1.6s infinite; }
  @keyframes pulse { 50% { box-shadow: 0 0 0 4px rgba(239, 68, 68, .2); } }
  .trim { padding: 10px 14px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; background: var(--panel-2); }
  .tbar { position: relative; height: 14px; border-radius: 7px; background: #0b0e13; border: 1px solid var(--border); cursor: pointer; }
  .range { position: absolute; top: 0; bottom: 0; background: rgba(245, 158, 11, .45); border-left: 2px solid var(--amber); border-right: 2px solid var(--amber); }
  .range.open { border-right: 0; background: linear-gradient(90deg, rgba(245,158,11,.45), rgba(245,158,11,.08)); }
  .head { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: #fff; border-radius: 1px; }
  .tctl { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .tctl b { font-weight: 600; }
  video { max-height: calc(100vh - 140px - var(--trim-h, 0px)); }
  .foot { padding: 6px 16px; border-top: 1px solid var(--border); }
  /* pantalla completa (mpv): solo el vídeo */
  .overlay.full { padding: 0; background: #000; }
  .overlay.full .box { width: 100%; height: 100%; max-height: none; border: 0; border-radius: 0; }
  .overlay.full .top, .overlay.full .foot, .overlay.full .trim { display: none; }
</style>
