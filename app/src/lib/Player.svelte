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
      Escape: () => { if (!document.fullscreenElement) close(); },
    };
    const fn = keys[e.key] ?? keys[e.key.toLowerCase()];
    if (fn) { e.preventDefault(); fn(); }
  }
</script>

<svelte:window onkeydown={onKey} />

{#if app.player && current}
  <div class="overlay" role="presentation" onclick={(e) => e.target === e.currentTarget && close()}>
    <div class="box">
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
          onended={() => { try { localStorage.removeItem(posKey(current.p)); } catch {} }}></video>
        {#if error}
          <div class="err">
            <p>No se puede reproducir dentro de la app (probablemente es H.265 y Windows no tiene las <i>Extensiones de vídeo HEVC</i>).</p>
            <button class="primary" onclick={() => action("play")}><Icon name="external" />Abrir en el reproductor de Windows</button>
          </div>
        {/if}
      </div>
      <div class="foot faint small">Espacio: pausa · ←/→: ±10 s · ↑/↓: volumen · F: pantalla completa · N/P: siguiente/anterior · Esc: cerrar</div>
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
  .foot { padding: 6px 16px; border-top: 1px solid var(--border); }
</style>
