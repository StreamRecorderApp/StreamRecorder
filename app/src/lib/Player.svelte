<script lang="ts">
  // Reproductor de la Biblioteca, dentro de la zona principal: el mismo <video> web en todas
  // las plataformas (WKWebView en Mac, WebView2 en Windows), con la barra de controles propia
  // debajo y miniaturas al pasar el ratón por la línea de tiempo.
  import { onMount, untrack } from "svelte";
  import { getCurrentWindow } from "@tauri-apps/api/window";
  import { app, confirmDialog, covered, openSheet, toast } from "./store.svelte";
  import { post, url } from "./api";
  import { t } from "./i18n.svelte";
  import Icon from "./Icon.svelte";
  import PlaylistMenu from "./PlaylistMenu.svelte";

  let video: HTMLVideoElement | undefined = $state();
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
    const item = current;
    if (!item) return;
    const on = !item.fav;
    const res = await post<{ ok: boolean; msg?: string }>("/library/favorite", { p: item.p, on }).catch(() => ({ ok: false }));
    if (!res.ok) { toast(t("player.favError"), "warn"); return; }
    item.fav = on;
    app.player?.onChange?.();
  }

  // ---------- etiquetas
  let tagInput = $state("");
  async function saveTags(next: string[]) {
    const item = current;
    if (!item) return;
    const res = await post<{ ok: boolean; tags?: string[]; msg?: string }>("/library/tags", { p: item.p, tags: next }).catch(() => ({ ok: false, tags: undefined as string[] | undefined }));
    if (!res.ok) { toast(t("player.tagError"), "warn"); return; }
    item.tags = res.tags ?? next;
    app.player?.onChange?.();
  }
  function addTag(e: SubmitEvent) {
    e.preventDefault();
    const v = tagInput.trim();
    if (!v || !current) return;
    tagInput = "";
    saveTags([...(current.tags ?? []), v]);
  }
  function removeTag(tg: string) {
    if (current) saveTags((current.tags ?? []).filter((x) => x !== tg));
  }

  // ---------- tiempo y recorte
  let trim = $state(false);
  let tIn = $state<number | null>(null);
  let tOut = $state<number | null>(null);
  let total = $state(0);
  let now = $state(0);
  let resumedAt = $state(0);
  let saving = $state(false);
  const clock = (t: number | null) => {
    if (t == null || !isFinite(t)) return "--:--";
    const s = Math.floor(t), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + ":" + String(sec).padStart(2, "0");
  };
  const trimLen = $derived(tIn != null && tOut != null && tOut > tIn ? tOut - tIn : null);

  const position = () => video?.currentTime ?? 0;
  function seekTo(t: number) {
    t = Math.max(0, Math.min(total || t, t));
    now = t;
    if (video) video.currentTime = t;
  }
  function seekBy(d: number) {
    if (video) video.currentTime = Math.max(0, Math.min(video.duration || 0, video.currentTime + d));
  }
  function togglePause() {
    if (video) video.paused ? video.play() : video.pause();
  }
  function setPaused(p: boolean) {
    if (video) p ? video.pause() : video.play().catch(() => {});
  }
  function setVolume(v: number) {
    volume = v;
    muted = false;
    if (video) { video.volume = v / 100; video.muted = false; }
  }
  function toggleMute() {
    muted = !muted;
    if (video) video.muted = muted;
  }
  const SPEEDS = [1, 1.25, 1.5, 2, 0.5, 0.75];
  function nextSpeed() {
    speed = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length] ?? 1;
    if (video) video.playbackRate = speed;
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
    const item = current;
    if (!item || trimLen == null || tIn == null || tOut == null) return;
    saving = true;
    let res: { ok: boolean; msg?: string };
    try {
      res = await post("/library/trim", { p: item.p, start: tIn, end: tOut }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
    } finally {
      saving = false;
    }
    if (!res!.ok) { toast(res!.msg || t("player.trimError"), "warn"); return; }
    toast(t("player.trimDone", { msg: res!.msg ?? "", user: item.user ?? "" }), "ok", 6000);
    trim = false; tIn = null; tOut = null;
    app.player?.onChange?.();
  }
  function resetTrim() { trim = false; tIn = null; tOut = null; }

  // ---------- barra de tiempo: clic/arrastre para saltar; al pasar el ratón, miniatura de thumbfast
  let bar: HTMLDivElement | undefined = $state();
  let hoverT = $state<number | null>(null);
  let dragging = $state(false);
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
    if (dragging) now = t;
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

  async function setFull(on: boolean) {
    if (full === on) return;
    full = on;
    try { await getCurrentWindow().setFullscreen(on); } catch {}
  }

  onMount(() => {
    volume = Math.round(savedVolume() * 100);
    return () => {
      savePos();
      if (saveTimer) clearInterval(saveTimer);
      if (thumbTimer) { clearTimeout(thumbTimer); thumbTimer = null; }
      if (full) getCurrentWindow().setFullscreen(false).catch(() => {});
      release();
    };
  });

  // ---------- cargar el vídeo cuando cambia el elemento actual
  $effect(() => {
    if (!current) return;
    const item = current;
    thumbBucket = -1;
    thumbUrl = null;
    if (thumbTimer) { clearTimeout(thumbTimer); thumbTimer = null; }
    untrack(() => {
      error = false;
      resetTrim();
      now = 0;
      total = 0;
      resumedAt = 0;
      const resume = Number(localStorage.getItem(posKey(item.p)) ?? 0);
      if (saveTimer) clearInterval(saveTimer);
      saveTimer = setInterval(savePos, 5000);
      if (video) {
        video.src = url("/library/video?p=" + encodeURIComponent(item.p));
        video.playbackRate = speed;
        video.volume = savedVolume();
        video.onloadedmetadata = () => {
          if (resume > 0 && video && resume < video.duration - 10) {
            video.currentTime = resume;
            resumedAt = resume;
          }
        };
        video.play().catch(() => {});
      }
    });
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
    if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
  }

  function close() {
    app.player = null; // al desmontarse guarda la posición y suelta el vídeo
  }

  async function action(a: "play" | "folder") {
    const item = current;
    if (!item) return;
    if (a === "play") setPaused(true);
    const res = await post("/library/action", { p: item.p, action: a }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
    if (!res.ok) toast(res.msg || t("common.couldNot"), "warn");
  }

  async function remove() {
    const item = current;
    const player = app.player;
    if (!item || !player) return;
    if (!(await confirmDialog(t("player.deleteConfirmTitle"), item.name, { ok: t("common.delete"), danger: true }))) return;
    if (app.player !== player) return;
    await release(); // soltar el archivo antes de borrarlo
    const res = await post("/library/action", { p: item.p, action: "delete" }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
    if (!res.ok) { toast(res.msg || t("player.deleteFailed"), "warn"); return; }
    toast(t("player.deleted"));
    player.onChange?.();
    if (app.player !== player) return;
    const idx = player.list.findIndex((x) => x.p === item.p);
    if (idx < 0) return;
    player.list.splice(idx, 1);
    if (!player.list.length) { close(); return; }
    if (idx < player.idx) player.idx -= 1;
    else if (player.idx >= player.list.length) player.idx = player.list.length - 1;
  }

  function key(k: string) {
    if (!app.player || app.confirm) return;
    if (k === "next") go(1);
    else if (k === "prev") go(-1);
    else if (k === "mark-in" && trim) markIn();
    else if (k === "mark-out" && trim) markOut();
    else if (k === "escape") full ? setFull(false) : close();
  }

  function onKey(e: KeyboardEvent) {
    if (e.defaultPrevented) return;
    if (!app.player || app.confirm || app.palette || e.isComposing) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target as HTMLElement;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
    const keys: Record<string, () => void> = {
      " ": togglePause,
      ArrowRight: () => seekBy(10),
      ArrowLeft: () => seekBy(-10),
      ArrowUp: () => video && (video.volume = Math.min(1, video.volume + 0.1)),
      ArrowDown: () => video && (video.volume = Math.max(0, video.volume - 0.1)),
      f: () => (document.fullscreenElement ? document.exitFullscreen() : video?.requestFullscreen()),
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
        <button class="ghost back" onclick={close} title={t("player.backTitle")}><Icon name="back" size={16} />{t("player.back")}</button>
        <span class="faint">·</span>
        <span class="muted small">{t("player.of", { i: app.player.idx + 1, n: app.player.list.length })}</span>
        {#if resumedAt > 0}
          <span class="faint">·</span>
          <button class="ghost sm" onclick={() => { seekTo(0); resumedAt = 0; }}>{t("player.resumedAt", { time: clock(resumedAt) })}</button>
        {/if}
      </div>

      <div class="stage" role="presentation" ondblclick={() => setFull(!full)}>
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
            <p>{t("player.errorText")}</p>
            <button class="primary" onclick={() => action("play")}><Icon name="external" />{t("player.openExternal")}</button>
          </div>
        {/if}
      </div>

      {#if !full}
        <div class="pbar">
          <div class="tl" bind:this={bar} role="slider" tabindex="-1" aria-label={t("player.positionAria")} aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)}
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
            <button class="ghost play" title={paused ? t("player.playTitle") : t("player.pauseTitle")} onclick={togglePause}><Icon name={paused ? "play" : "pause"} size={18} /></button>
            <button class="ghost" title="−10 s (←)" onclick={() => seekBy(-10)}><Icon name="rewind" size={17} /></button>
            <button class="ghost" title="+10 s (→)" onclick={() => seekBy(10)}><Icon name="forward" size={17} /></button>
            <button class="ghost" title={t("player.prevTitle")} disabled={app.player.list.length < 2} onclick={() => go(-1)}><Icon name="prev" size={16} /></button>
            <button class="ghost" title={t("player.nextTitle")} disabled={app.player.list.length < 2} onclick={() => go(1)}><Icon name="next" size={16} /></button>
            <span class="time num"><b>{clock(now)}</b> / {clock(total)}{#if hoverT != null}<span class="to">{t("player.goTo", { time: clock(hoverT) })}</span>{/if}</span>
            <span class="grow"></span>
            <button class="ghost" class:on-trim={trim} title={t("player.trimTitle")} onclick={() => (trim ? resetTrim() : (trim = true))}><Icon name="cut" size={16} /></button>
            <button class="ghost speed num" title={t("player.speedTitle")} onclick={nextSpeed}>{speed}×</button>
            <button class="ghost" title={muted ? t("player.unmuteTitle") : t("player.muteTitle")} onclick={toggleMute}><Icon name={muted || !volume ? "mute" : "volume"} size={17} /></button>
            <input class="vol" type="range" min="0" max="100" value={volume} oninput={(e) => setVolume(Number((e.currentTarget as HTMLInputElement).value))} aria-label={t("player.volumeAria")} />
            <button class="ghost" title={t("player.fullTitle")} onclick={() => setFull(!full)}><Icon name="expand" size={17} /></button>
          </div>
        </div>
      {/if}

      {#if trim && !full}
        <div class="trim">
          <button onclick={markIn} title={t("player.markInTitle")}><Icon name="mark-in" size={16} />{t("player.markIn")} <b class="num">{clock(tIn)}</b></button>
          <button onclick={markOut} title={t("player.markOutTitle")}><Icon name="mark-out" size={16} />{t("player.markOut")} <b class="num">{clock(tOut)}</b></button>
          <span class="muted small grow">{trimLen != null ? t("player.trimRange", { len: clock(trimLen) }) : t("player.trimHint")}</span>
          <button class="ghost" onclick={previewTrim} disabled={tIn == null}><Icon name="play" size={14} />{t("player.preview")}</button>
          <button class="primary" onclick={saveTrim} disabled={trimLen == null || saving}><Icon name="cut" size={16} />{saving ? t("player.saving") : t("player.saveTrim")}</button>
          <button class="ghost" title={t("common.cancel")} onclick={resetTrim}><Icon name="close" size={16} /></button>
        </div>
      {/if}

      {#if !full}
        <div class="meta">
          <div class="grow">
            <div class="title row">
              {#if current.user && current.platform}
                <button class="link ellipsis" title={t("player.profileTitle", { user: current.user })} onclick={() => openSheet(`${current.platform}::${current.user}`)}>{current.user}</button>
              {:else}<span class="ellipsis">{current.user ?? current.name}</span>{/if}
              {#if current.platform}<span class="plat-tag {current.platform.toLowerCase()}">{current.platform}</span>{/if}
            </div>
            <div class="muted small">{[current.date, current.duration, current.size].filter(Boolean).join(" · ")}</div>
            <div class="tags">
              {#each current.tags ?? [] as tg (tg)}
                <span class="tg">{tg}<button title={t("player.tagRemove")} onclick={() => removeTag(tg)}><Icon name="close" size={10} /></button></span>
              {/each}
              <form onsubmit={addTag}>
                <input class="tginput" bind:value={tagInput} maxlength={40} placeholder={t("player.addTag")} aria-label={t("player.addTag")} />
              </form>
            </div>
          </div>
          <div class="acts">
            <button class="sm" class:fav-on={current.fav} title={current.fav ? t("player.favOff") : t("player.favOnTitle")} onclick={toggleFav}><Icon name={current.fav ? "star-fill" : "star"} size={15} />{t("player.favorite")}</button>
            <PlaylistMenu ps={() => (current ? [current.p] : [])} label={t("player.toPlaylist")} up />
            <button class="sm ghost" title={t("player.showFolder")} onclick={() => action("folder")}><Icon name="folder" size={15} />{t("player.folder")}</button>
            <button class="sm ghost" title={t("player.openSystem")} onclick={() => action("play")}><Icon name="external" size={15} /></button>
            <button class="sm ghost danger-hover" title={t("player.deleteTitle")} onclick={remove}><Icon name="trash" size={15} /></button>
          </div>
        </div>
      {/if}
    </div>

    {#if !full}
      <aside class="side">
        <div class="tabs">
          <button class:on={tab === "next"} onclick={() => (tab = "next")}>{t("player.upNext")}</button>
          <button class:on={tab === "info"} onclick={() => (tab = "info")}>{t("player.details")}</button>
        </div>
        {#if tab === "next"}
          <div class="auto">
            <span>{t("player.autoplay")}</span>
            <button class="sw" class:on={autoNext} role="switch" aria-checked={autoNext} aria-label={t("player.autoplay")} onclick={toggleAutoNext}></button>
          </div>
          <div class="upn">
            {#each app.player.list as it, i (it.p)}
              <button class="un" class:cur={i === app.player.idx} onclick={() => playAt(i)}>
                <span class="im"><img loading="lazy" src={thumb(it.p)} alt="" />{#if it.duration}<span class="dur num">{it.duration}</span>{/if}</span>
                <span class="tx">
                  {#if i === app.player.idx}<span class="now">{t("player.playing")}</span>{/if}
                  <b class="ellipsis">{it.user ?? it.name}</b>
                  <small>{[it.platform, it.date].filter(Boolean).join(" · ")}</small>
                  {#if it.size}<small>{it.size}</small>{/if}
                </span>
              </button>
            {/each}
          </div>
        {:else}
          <dl class="kv">
            <dt>{t("player.file")}</dt><dd class="mono">{current.name}</dd>
            {#if current.date}<dt>{t("player.date")}</dt><dd>{current.date}</dd>{/if}
            {#if current.duration}<dt>{t("player.durationLabel")}</dt><dd class="num">{current.duration}</dd>{/if}
            {#if current.size}<dt>{t("player.size")}</dt><dd class="num">{current.size}</dd>{/if}
            <dt>{t("player.playerLabel")}</dt><dd>{t("player.integrated")}</dd>
          </dl>
          <div class="keys">
            <h4>{t("player.keys")}</h4>
            <p>{t("player.keysHelp")}</p>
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
  video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; display: block; background: #000; }
  .err { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; text-align: center; padding: 30px; background: var(--panel); color: var(--warn-text); }

  .pbar { background: var(--panel); border: 1px solid var(--border); border-top: 0; border-radius: 0 0 10px 10px; padding: 4px 10px 6px; }
  .tl { position: relative; height: 20px; display: flex; align-items: center; cursor: pointer; touch-action: none; }
  .track { position: relative; width: 100%; height: 5px; border-radius: 9px; background: var(--bar-bg); transition: height .1s; }
  .tl:hover .track { height: 7px; }
  .done { position: absolute; inset: 0 auto 0 0; background: var(--live); border-radius: 9px; }
  .trange { position: absolute; top: -3px; bottom: -3px; background: rgba(242, 178, 69, .35); border-left: 2px solid var(--amber); border-right: 2px solid var(--amber); }
  .trange.open { border-right: 0; }
  .ghostline { position: absolute; top: -4px; bottom: -4px; width: 2px; margin-left: -1px; background: var(--muted); }
  .knob { position: absolute; top: 50%; width: 13px; height: 13px; margin: -6.5px 0 0 -6.5px; border-radius: 50%; background: var(--text); box-shadow: 0 1px 4px rgba(0,0,0,.5); opacity: 0; transition: opacity .1s; }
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

  .trim { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 10px; padding: 8px 10px; border-radius: 10px; background: var(--warn-bg); border: 1px solid rgba(242, 178, 69, .4); }
  .trim b { font-weight: 600; }

  .meta { display: flex; align-items: flex-start; gap: 14px; margin-top: 12px; }
  .title { font-size: 19px; font-weight: 650; gap: 10px; }
  .tags { display: flex; align-items: center; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
  .tg { display: inline-flex; align-items: center; gap: 2px; padding: 1px 3px 1px 8px; border-radius: 99px; background: var(--hover); border: 1px solid var(--border); font-size: 12px; color: var(--muted); }
  .tg button { padding: 1px; background: transparent; border: 0; color: var(--faint); }
  .tg button:hover { color: var(--text); }
  .tginput { width: 100px; padding: 2px 8px; border-radius: 99px; border: 1px dashed var(--border); background: transparent; color: var(--text); font-size: 12px; }
  .tginput:focus { border-style: solid; border-color: var(--accent); outline: none; }
  .acts { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
  .fav-on { color: var(--amber) !important; border-color: rgba(251, 191, 36, .45) !important; }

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
  .im { position: relative; width: 124px; aspect-ratio: 16/9; border-radius: 6px; overflow: hidden; background: var(--thumb-bg); }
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
