<script lang="ts">
  import { untrack } from "svelte";
  import { app, confirmDialog, toast } from "./store.svelte";
  import { post, url } from "./api";
  import Icon from "./Icon.svelte";

  let video: HTMLVideoElement | undefined = $state();
  let speed = $state(1);
  let error = $state(false);
  let saveTimer: ReturnType<typeof setInterval> | null = null;

  const current = $derived(app.player ? app.player.list[app.player.idx] : null);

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

  function markIn() {
    if (!video) return;
    tIn = video.currentTime;
    if (tOut != null && tOut <= tIn) tOut = null;
  }
  function markOut() {
    if (!video) return;
    tOut = video.currentTime;
    if (tIn == null) tIn = 0;
    if (tOut <= tIn) tIn = 0;
  }
  function seekBar(e: MouseEvent) {
    if (!video || !total) return;
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    video.currentTime = Math.max(0, Math.min(total, ((e.clientX - r.left) / r.width) * total));
  }
  function previewTrim() {
    if (!video || tIn == null) return;
    video.currentTime = tIn;
    video.play().catch(() => {});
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
  const posKey = (p: string) => "sr_pos:" + p;

  function savePos() {
    if (!video || !current || !video.duration) return;
    try {
      if (video.currentTime > 5 && video.currentTime < video.duration - 10) localStorage.setItem(posKey(current.p), String(Math.floor(video.currentTime)));
      else localStorage.removeItem(posKey(current.p));
    } catch {}
  }

  // Cargar el vídeo cuando cambia el elemento actual
  $effect(() => {
    if (!current || !video) return;
    error = false;
    untrack(resetTrim);
    video.src = url("/library/video?p=" + encodeURIComponent(current.p));
    video.playbackRate = untrack(() => speed);
    try { video.volume = Number(localStorage.getItem("sr_volume") ?? 1); } catch {}
    const resume = Number(localStorage.getItem(posKey(current.p)) ?? 0);
    video.onloadedmetadata = () => { if (resume > 0 && video && resume < video.duration - 10) video.currentTime = resume; };
    video.play().catch(() => {});
    if (saveTimer) clearInterval(saveTimer);
    saveTimer = setInterval(savePos, 5000);
  });

  $effect(() => { if (video) video.playbackRate = speed; });

  function go(delta: number) {
    if (!app.player) return;
    savePos();
    const n = app.player.list.length;
    app.player.idx = (app.player.idx + delta + n) % n;
  }

  function close() {
    savePos();
    if (saveTimer) clearInterval(saveTimer);
    if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    app.player = null;
  }

  async function action(a: "play" | "folder") {
    if (!current) return;
    if (a === "play") video?.pause();
    const res = await post("/library/action", { p: current.p, action: a });
    if (!res.ok) toast(res.msg || "No se pudo.", "warn");
  }

  async function remove() {
    if (!current || !app.player) return;
    if (!(await confirmDialog("¿Borrar este vídeo?", current.name, { ok: "Borrar", danger: true }))) return;
    if (video) { video.pause(); video.removeAttribute("src"); video.load(); } // soltar el archivo
    const res = await post("/library/action", { p: current.p, action: "delete" });
    if (!res.ok) { toast(res.msg || "No se pudo borrar.", "warn"); return; }
    toast("Vídeo borrado.");
    app.player.onChange?.();
    app.player.list.splice(app.player.idx, 1);
    if (!app.player.list.length) close();
    else app.player.idx = Math.min(app.player.idx, app.player.list.length - 1);
  }

  function onKey(e: KeyboardEvent) {
    if (!app.player || app.confirm || !video) return;
    const t = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
    const v = video;
    const keys: Record<string, () => void> = {
      " ": () => (v.paused ? v.play() : v.pause()),
      ArrowRight: () => (v.currentTime = Math.min(v.duration || 0, v.currentTime + 10)),
      ArrowLeft: () => (v.currentTime = Math.max(0, v.currentTime - 10)),
      ArrowUp: () => (v.volume = Math.min(1, v.volume + 0.1)),
      ArrowDown: () => (v.volume = Math.max(0, v.volume - 0.1)),
      f: () => (document.fullscreenElement ? document.exitFullscreen() : v.requestFullscreen()),
      n: () => go(1),
      p: () => go(-1),
      i: () => { if (trim) markIn(); },
      o: () => { if (trim) markOut(); },
      Escape: () => { if (!document.fullscreenElement) close(); },
    };
    const fn = keys[e.key] ?? keys[e.key.toLowerCase()];
    if (fn) { e.preventDefault(); fn(); }
  }
</script>

<svelte:window onkeydown={onKey} />

{#if app.player && current}
  <div class="overlay" role="presentation" onclick={(e) => e.target === e.currentTarget && close()}>
    <div class="box" style:--trim-h={trim ? "110px" : "0px"}>
      <div class="top">
        <div class="grow">
          <div class="title ellipsis">{current.user ?? current.name}</div>
          <div class="muted small ellipsis">
            {[current.platform, current.date, current.duration, current.size, `${app.player.idx + 1} de ${app.player.list.length}`].filter(Boolean).join(" · ")}
          </div>
        </div>
        <select bind:value={speed} title="Velocidad">
          {#each [0.5, 1, 1.25, 1.5, 2, 3] as s}<option value={s}>{s}x</option>{/each}
        </select>
        <button class="ghost" title="Anterior (P)" onclick={() => go(-1)} disabled={app.player.list.length < 2}><Icon name="prev" /></button>
        <button class="ghost" title="Siguiente (N)" onclick={() => go(1)} disabled={app.player.list.length < 2}><Icon name="next" /></button>
        <button class="ghost" class:on-trim={trim} title="Recortar un trozo" onclick={() => (trim ? resetTrim() : (trim = true))}><Icon name="cut" /></button>
        <button class="ghost" title="Mostrar en la carpeta" onclick={() => action("folder")}><Icon name="folder" /></button>
        <button class="ghost" title="Abrir en el reproductor de Windows" onclick={() => action("play")}><Icon name="external" /></button>
        <button class="ghost danger-hover" title="Borrar vídeo" onclick={remove}><Icon name="trash" /></button>
        <button class="ghost" title="Cerrar (Esc)" onclick={close}><Icon name="close" /></button>
      </div>
      <div class="stage">
        <!-- svelte-ignore a11y_media_has_caption -->
        <video bind:this={video} controls preload="metadata"
          onerror={() => { if (video?.getAttribute("src")) error = true; }}
          onvolumechange={() => { try { localStorage.setItem("sr_volume", String(video?.volume ?? 1)); } catch {} }}
          ontimeupdate={() => (now = video?.currentTime ?? 0)}
          ondurationchange={() => (total = Number.isFinite(video?.duration) ? video!.duration : 0)}
          onended={() => { try { localStorage.removeItem(posKey(current.p)); } catch {} }}></video>
        {#if error}
          <div class="err">
            <p>No se puede reproducir dentro de la app. Si el vídeo se grabó en H.265/AV1, Windows necesita sus extensiones de vídeo; si no, puede que el archivo esté dañado.</p>
            <button class="primary" onclick={() => action("play")}><Icon name="external" />Abrir en el reproductor de Windows</button>
          </div>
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
      <div class="foot faint small">{#if trim}I/O: marcar inicio/final · {/if}Espacio: pausa · ←/→: ±10 s · ↑/↓: volumen · F: pantalla completa · N/P: siguiente/anterior · Esc: cerrar</div>
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; background: rgba(4,5,8,.9); z-index: 150; display: grid; place-items: center; padding: 2vh 2vw; }
  .box { width: min(1600px, 100%); max-height: 100%; display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
  .top { display: flex; align-items: center; gap: 4px; padding: 10px 12px 10px 16px; border-bottom: 1px solid var(--border); }
  .title { font-weight: 650; }
  .small { font-size: .8rem; }
  select { margin-right: 6px; padding: 4px 6px; }
  .stage { position: relative; background: #000; display: grid; place-items: center; min-height: 200px; }
  video { width: 100%; max-height: calc(96vh - 120px); display: block; background: #000; }
  .err { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; text-align: center; padding: 30px; background: #0b0e13; color: #fcd34d; }
  .on-trim { color: var(--amber) !important; background: var(--hover) !important; }
  .trim { padding: 10px 14px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; background: var(--panel-2); }
  .tbar { position: relative; height: 14px; border-radius: 7px; background: #0b0e13; border: 1px solid var(--border); cursor: pointer; }
  .range { position: absolute; top: 0; bottom: 0; background: rgba(245, 158, 11, .45); border-left: 2px solid var(--amber); border-right: 2px solid var(--amber); }
  .range.open { border-right: 0; background: linear-gradient(90deg, rgba(245,158,11,.45), rgba(245,158,11,.08)); }
  .head { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: #fff; border-radius: 1px; }
  .tctl { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .tctl b { font-weight: 600; }
  video { max-height: calc(96vh - 120px - var(--trim-h, 0px)); }
  .foot { padding: 6px 16px; border-top: 1px solid var(--border); }
</style>
