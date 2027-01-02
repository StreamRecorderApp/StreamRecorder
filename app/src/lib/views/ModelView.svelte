<script lang="ts">
  import { untrack } from "svelte";
  import { app, go, openPlayer, parseSession, report, samePlatform, sameUser, showModelVideos, watchLive, type PlayItem } from "../store.svelte";
  import { openUrl } from "@tauri-apps/plugin-opener";
  import { get, post, url, type ModelStats, type PostsSummary, type Profile, type ProfileMedia, type StatsResponse } from "../api";
  import { age, ageLevel, hm, platformName, since } from "../format";
  import BarChart from "../BarChart.svelte";
  import { i18n, stateLabel, t } from "../i18n.svelte";
  import { localeTag } from "../locales";
  import Icon from "../Icon.svelte";
  import ModelMenu from "../ModelMenu.svelte";

  type Vid = PlayItem & { dur_s: number | null; seen?: boolean | null };
  const key = $derived(app.model ?? "");
  const [platKey, userKey] = $derived(key.split("::"));
  const m = $derived(
    app.engine?.models.find((x) => x.key.toLowerCase() === key)
      ?? app.engine?.models.find((x) => sameUser(x.user, userKey ?? "") && samePlatform(x.platform, platKey ?? ""))
      ?? null,
  );
  const live = $derived(app.engine?.active.find((a) => {
    const s = parseSession(a.name);
    return sameUser(s.user, userKey ?? "") && samePlatform(s.platform, platKey ?? "");
  }) ?? null);

  let data = $state<ModelStats | null>(null);
  let vids = $state<Vid[]>([]);
  let loading = $state(true);
  let postSummary = $state<PostsSummary | null>(null);
  let summarySeq = 0;
  async function loadPostSummary(k: string) {
    const seq = ++summarySeq;
    const r = await get<PostsSummary>(`/api/posts/summary?model=${encodeURIComponent(k)}`).catch(() => null);
    if (seq === summarySeq && app.model === k) postSummary = r;
  }
  const missingTotal = $derived(
    (postSummary?.videos.missing ?? 0) + (postSummary?.images.missing ?? 0) + (postSummary?.avatars.missing ?? 0),
  );
  const hasPostsSummary = $derived(
    !!postSummary && postSummary.videos.total + postSummary.images.total + postSummary.avatars.total > 0,
  );

  $effect(() => {
    const k = key;
    data = null; vids = []; loading = true; postSummary = null;
    if (!k) return;
    const user = k.split("::")[1];
    void loadPostSummary(k);
    Promise.all([
      get<StatsResponse>(`/library/stats?model=${encodeURIComponent(k)}`).then((r) => { if (app.model === k) data = r.models[0] ?? null; }).catch(() => {}),
      get<{ items: Vid[] }>(`/library/list?q=${encodeURIComponent(user)}&limit=24&sort=date_desc`)
        .then((r) => { if (app.model === k) vids = r.items.filter((v) => sameUser(v.user ?? "", user ?? "") && samePlatform(v.platform ?? "", k.split("::")[0] ?? "")); })
        .catch(() => {}),
    ]).finally(() => { if (app.model === k) loading = false; });
  });

  // ---------- perfil público (de la plataforma, con caché en el motor)
  let prof = $state<Profile | null>(null);
  let profBusy = $state(false);
  let aboutOpen = $state(false);
  async function loadProfile(refresh = false) {
    const k = key;
    if (!k || !["chaturbate", "stripchat", "amateurtv"].includes(k.split("::")[0])) { prof = null; return; }
    profBusy = true;
    const u = m?.user ?? k.split("::")[1];
    const r = await get<Profile>(`/api/profile?model=${encodeURIComponent(k)}&user=${encodeURIComponent(u)}${refresh ? "&refresh=1" : ""}`)
      .catch(() => ({ ok: false, msg: t("common.engineDown") }) as Profile);
    if (app.model !== k) return;
    profBusy = false;
    if (r.ok || !prof) prof = r;
    if (refresh) void loadPostSummary(k);
    if (refresh && !r.ok) report({ ok: false, msg: r.msg ?? t("model.profileError") });
    else if (refresh && r.stale) report({ ok: false, msg: r.msg ?? t("model.profileStale") });
  }
  $effect(() => {
    void key;
    untrack(() => { prof = null; aboutOpen = false; loadProfile(); });
  });
  const avatarSrc = $derived(prof?.ok && prof.fetched_at ? url(`/api/profile/avatar?model=${encodeURIComponent(key)}&user=${encodeURIComponent(m?.user ?? userKey ?? "")}&t=${Math.floor(prof.fetched_at)}`) : null);
  let avatarFailed = $state(false);
  $effect(() => { void avatarSrc; avatarFailed = false; });
  const fmtNum = (n: number) => n.toLocaleString(localeTag(i18n.lang));
  const extraLabel = (key: string) => {
    const text = t(`model.extra.${key}`);
    return text === `model.extra.${key}` ? key : text;
  };
  const interestsLabel = $derived(
    prof?.interests_label_key ? t(prof.interests_label_key)
      : (prof?.interests_label ?? t("model.interests"))
  );
  const photos = $derived((prof?.media ?? []).filter((x) => x.kind === "photo"));
  const videos = $derived((prof?.media ?? []).filter((x) => x.kind === "video"));
  const mediaSrc = (id: string, video = false) => url(`/api/profile/media?model=${encodeURIComponent(key)}&user=${encodeURIComponent(userKey)}&id=${encodeURIComponent(id)}&v=${Math.floor(prof?.fetched_at ?? 0)}${video ? "&video=1" : ""}`);
  let mediaOpen = $state<ProfileMedia | null>(null);
  const mediaList = $derived([...photos, ...videos]);
  const mediaIndex = $derived(mediaOpen ? mediaList.findIndex((x) => x.id === mediaOpen!.id) : -1);
  function stepMedia(delta: number) {
    if (!mediaOpen || mediaList.length < 2) return;
    const i = mediaList.findIndex((x) => x.id === mediaOpen!.id);
    mediaOpen = mediaList[(i + delta + mediaList.length) % mediaList.length];
  }
  const ago = (epoch?: number) => {
    if (!epoch) return "";
    const s = Date.now() / 1000 - epoch;
    return s < 3600 ? t("model.agoMin", { n: Math.max(1, Math.round(s / 60)) }) : s < 86400 ? t("model.agoHour", { n: Math.round(s / 3600) }) : t("model.agoDays", { n: Math.round(s / 86400) });
  };
  const lastBroadcast = $derived.by(() => {
    const v = prof?.last_broadcast;
    if (!v) return null;
    const d = new Date(v);
    return isNaN(d.getTime()) ? null : d.toLocaleString(localeTag(i18n.lang), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  });

  // ---------- ajustes solo para esta modelo
  type ModelSettingsForm = {
    recording_quality: string; render_mode: string; video_codec: string;
    watermark_text: string; folder_per_model: string; filename_template: string;
    download_posts: string;
  };
  const emptyModelSettings = (): ModelSettingsForm => ({
    recording_quality: "", render_mode: "", video_codec: "",
    watermark_text: "", folder_per_model: "", filename_template: "",
    download_posts: "",
  });
  let modelSettings = $state<ModelSettingsForm>(emptyModelSettings());
  let settingsFor = "";
  let settingsSnapshot = "";
  let savingSettings = $state(false);
  $effect(() => {
    const k = key;
    const snapshot = JSON.stringify(m?.settings ?? {});
    if (k === settingsFor && snapshot === settingsSnapshot) return;
    settingsFor = k;
    settingsSnapshot = snapshot;
    untrack(() => {
      const raw = JSON.parse(snapshot) as Record<string, unknown>;
      modelSettings = {
        recording_quality: String(raw.recording_quality ?? ""),
        render_mode: String(raw.render_mode ?? ""),
        video_codec: String(raw.video_codec ?? ""),
        watermark_text: String(raw.watermark_text ?? ""),
        folder_per_model: raw.folder_per_model === undefined ? "" : raw.folder_per_model ? "1" : "0",
        filename_template: String(raw.filename_template ?? ""),
        download_posts: raw.download_posts === undefined ? "" : raw.download_posts ? "1" : "0",
      };
    });
  });
  async function saveModelSettings() {
    if (!m) return;
    savingSettings = true;
    try {
      const settings: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(modelSettings)) {
        if (k === "folder_per_model" || k === "download_posts") continue;
        if (v !== "") settings[k] = v;
      }
      if (modelSettings.folder_per_model !== "") settings.folder_per_model = modelSettings.folder_per_model === "1";
      if (modelSettings.download_posts !== "") settings.download_posts = modelSettings.download_posts === "1";
      const res = await post<{ ok: boolean; msg: string }>("/api/model", {
        action: "settings", platform: m.platform, username: m.user, settings,
      }).catch(() => ({ ok: false, msg: t("common.engineDown") }));
      report(res);
    } finally {
      savingSettings = false;
    }
  }

  const user = $derived(m?.user ?? data?.user ?? userKey ?? "");
  const plat = $derived(platformName(m?.platform ?? data?.platform ?? platKey ?? ""));
  const DAYS = $derived(t("stats.weekdays").split(","));
  const pad = (h: number) => String(h % 24).padStart(2, "0") + ":00";
  const hourLabels = Array.from({ length: 24 }, (_, i) => String(i));
  const bestWindow = $derived.by(() => {
    if (!data || !data.seconds) return null;
    let best = 0, at = 0;
    for (let h = 0; h < 24; h++) {
      const s = data.hours[h] + data.hours[(h + 1) % 24] + data.hours[(h + 2) % 24];
      if (s > best) { best = s; at = h; }
    }
    return { from: pad(at), to: pad(at + 3), share: Math.round((best / data.seconds) * 100) };
  });
  const bestDay = $derived(data && data.seconds ? DAYS[data.weekdays.indexOf(Math.max(...data.weekdays))] : null);

  const stateCls = (s: string) => ({ Grabando: "live", "En espera (límite)": "wait", "No grabable": "blocked", Pausado: "paused" })[s] ?? "";
  const initials = (u: string) => u.replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?";
  const hue = (u: string) => [...u].reduce((a, c) => a + c.charCodeAt(0) * 7, 0) % 360;
  async function act(action: string, extra: Record<string, unknown> = {}) {
    if (!m) return;
    report(await post("/api/model", { action, platform: m.platform, username: m.user, ...extra })
      .catch(() => ({ ok: false, msg: t("common.engineDown") })));
  }
  const backLabel = $derived(({
    overview: t("nav.overview"), live: t("nav.live"), viewer: t("nav.viewer"), models: t("nav.models"),
    library: t("nav.library"), render: t("nav.render"), activity: t("nav.activity"), schedule: t("nav.schedule"),
    stats: t("nav.stats"), system: t("nav.system"), settings: t("nav.settings"), model: t("nav.live"),
  } as Record<string, string>)[app.back]);
</script>

<div class="page">
  <button class="ghost back" onclick={() => go(app.back === "model" ? "live" : app.back)}><Icon name="back" size={15} />{backLabel}</button>

  <div class="prof">
    {#if live?.thumb}<img class="av live" src={url(live.thumb)} alt="" />
    {:else if avatarSrc && !avatarFailed}<img class="av" src={avatarSrc} alt="" onerror={() => (avatarFailed = true)} />
    {:else}<span class="av" class:live={!!live} style:--h={hue(user)}>{initials(user)}</span>{/if}
    <div class="grow">
      <h1 class="row">{user} {#if plat}<span class="plat-tag {plat.toLowerCase()}">{plat}</span>{/if}</h1>
      {#if prof?.display_name && prof.display_name.toLowerCase() !== user.toLowerCase()}<div class="dname">{prof.display_name}</div>{/if}
      <div class="meta">
        {#if m}<span class="pill {stateCls(m.state)}">{stateLabel(m.state)}</span>{:else}<span class="pill">{t("model.notInList")}</span>{/if}
        {#if live}<span class="num">{live.media} · <span class="age {ageLevel(live.age)}">{t("viewer.lastData", { age: age(live.age) })}</span></span>{/if}
        {#if data}<span>{t("model.recordedSince", { date: data.first, when: since(data.last_epoch) })}</span>{/if}
      </div>
      {#if m?.reason}<div class="reason">{m.reason}</div>{/if}
    </div>
    {#if m}
      <div class="acts">
        {#if live}<button class="primary" onclick={() => watchLive(live.name)}><Icon name="eye" size={15} />{t("model.watchLive")}</button>{/if}
        <div class="seg" title={t("model.priorityHint")}>
          <button class:on={m.priority === 0} onclick={() => act("priority", { value: 0 })}>{t("common.low")}</button>
          <button class:on={(m.priority ?? 1) === 1} onclick={() => act("priority", { value: 1 })}>{t("common.normal")}</button>
          <button class:on={m.priority === 2} onclick={() => act("priority", { value: 2 })}>{t("common.high")}</button>
        </div>
        <button class:on-bell={m.notify} onclick={() => act("notify")} title={t("model.notifyHint")}><Icon name="bell" size={15} />{m.notify ? t("model.notifyOn") : t("model.notifyOff")}</button>
        <button onclick={() => act("pause")}><Icon name={m.paused ? "play" : "pause"} size={15} />{m.paused ? t("modelMenu.resume") : m.state === "Grabando" ? t("modelMenu.stopRecording") : t("model.pause")}</button>
        <ModelMenu {m} />
      </div>
    {/if}
  </div>

  {#if prof?.ok}
    <section class="profile">
      <div class="pgrid">
        {#if prof.followers != null}<div><small>{t("model.followers")}</small><b class="num">{fmtNum(prof.followers)}</b></div>{/if}
        {#if prof.age}<div><small>{t("model.age")}</small><b>{t("model.years", { n: prof.age })}</b></div>{/if}
        {#if prof.real_name}<div><small>{t("model.realName")}</small><b>{prof.real_name}</b></div>{/if}
        {#if prof.birth_date}<div><small>{t("model.birthDate")}</small><b>{prof.birth_date}</b></div>{/if}
        {#if prof.location}<div><small>{t("model.location")}</small><b>{prof.location}</b></div>{/if}
        {#if prof.languages?.length}<div><small>{t("model.languages")}</small><b>{prof.languages.join(", ")}</b></div>{/if}
        {#if lastBroadcast}<div><small>{t("model.lastBroadcast")}</small><b>{lastBroadcast}</b></div>{/if}
        {#each prof.extra ?? [] as ex (ex.key)}
          <div><small>{extraLabel(ex.key)}</small><b>{ex.value}</b></div>
        {/each}
      </div>
      {#if prof.status_text}<p class="status">«{prof.status_text}»</p>{/if}
      {#if prof.about}
        <p class="about" class:open={aboutOpen}>{prof.about}</p>
        {#if prof.about.length > 280}<button class="ghost sm" onclick={() => (aboutOpen = !aboutOpen)}>{aboutOpen ? t("model.less") : t("model.more")}</button>{/if}
      {/if}
      {#if prof.links?.length}
        <div class="tags links"><small>{t("model.links")}</small>{#each prof.links as link}<a href={link} onclick={(e) => { e.preventDefault(); openUrl(link); }}>{link.replace(/^https?:\/\/(www\.)?/, "").slice(0, 40)}</a>{/each}</div>
      {/if}
      {#if prof.interests?.length}
        <div class="tags"><small>{interestsLabel}</small>{#each prof.interests as tag}<span>{tag}</span>{/each}</div>
      {/if}
      {#if m?.auto_tags?.length}
        <div class="tags"><small>{t("model.autoTags")}</small>{#each m.auto_tags as tag (tag)}<span class="auto">{tag}</span>{/each}</div>
      {/if}
      {#if prof.wishlist}
        <div class="wish"><small>{t("model.wishlist")}</small><p>{prof.wishlist}</p></div>
      {/if}
      {#if photos.length || videos.length}
        <div class="medias">
          {#each [...photos, ...videos] as item (item.id)}
            <button class="mt" class:vid={item.kind === "video"} title={`${item.title}${item.host ? ` · ${item.host}` : ""}`} onclick={() => (mediaOpen = item)}>
              <img loading="lazy" src={mediaSrc(item.id)} alt={item.title} />
              {#if item.kind === "video"}<span class="mplay"><Icon name="play" size={16} /></span>{/if}
            </button>
          {/each}
        </div>
      {/if}
      <div class="pfoot">
        <span class="faint small">{t("model.profileData", { platform: plat, cached: prof.cached ? t("model.savedAgo", { ago: ago(prof.fetched_at) }) : t("model.justFetched") })}{prof.stale ? t("model.stale") : ""}</span>
        <span class="grow"></span>
        {#if prof.room_url}<button class="ghost sm" onclick={() => openUrl(prof!.room_url!)}><Icon name="external" size={14} />{t("model.openRoom")}</button>{/if}
        <button class="ghost sm" disabled={profBusy} onclick={() => loadProfile(true)}><Icon name="refresh" size={14} />{profBusy ? t("model.updating") : t("model.refreshProfile")}</button>
      </div>
    </section>
  {:else if profBusy}
    <div class="faint small pload">{t("model.searchingProfile")}</div>
  {:else if prof && !prof.ok}
    <div class="faint small pload">{t("model.profile", { msg: prof.msg ?? "" })} <button class="ghost sm" onclick={() => loadProfile(true)}>{t("shell.retry")}</button></div>
  {/if}

  {#if hasPostsSummary && postSummary}
    <section class="psum">
      <h3>{t("model.postsSummary")}</h3>
      <table class="psum-table" aria-label={t("model.postsSummary")}>
        <thead>
          <tr>
            <td></td>
            <th scope="col">{t("model.postsVideos")}</th>
            <th scope="col">{t("model.postsImages")}</th>
            <th scope="col">{t("model.postsAvatars")}</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">{t("model.postsTotal")}</th>
            <td class="num">{fmtNum(postSummary.videos.total)}</td>
            <td class="num">{fmtNum(postSummary.images.total)}</td>
            <td class="num">{fmtNum(postSummary.avatars.total)}</td>
          </tr>
          <tr>
            <th scope="row">{t("model.postsDownloaded")}</th>
            <td class="num">{fmtNum(postSummary.videos.downloaded)}</td>
            <td class="num">{fmtNum(postSummary.images.downloaded)}</td>
            <td class="num">{fmtNum(postSummary.avatars.downloaded)}</td>
          </tr>
          <tr class:has-missing={missingTotal > 0}>
            <th scope="row">{t("model.postsMissing")}</th>
            <td class="num">{fmtNum(postSummary.videos.missing)}</td>
            <td class="num">{fmtNum(postSummary.images.missing)}</td>
            <td class="num">{fmtNum(postSummary.avatars.missing)}</td>
          </tr>
        </tbody>
      </table>
      {#if missingTotal > 0}
        <p class="warn" role="status"><Icon name="alert" size={14} />{t("model.postsMissingWarn", { n: missingTotal })}</p>
      {/if}
    </section>
  {/if}

  <details class="mset">
    <summary>{t("model.perModelSettings")}</summary>
    <p class="lead">{t("model.perModelSettingsHint")}</p>
    <div class="mset-grid">
      <label><span>{t("set.quality")}</span>
        <select bind:value={modelSettings.recording_quality}>
          <option value="">{t("model.useGlobal")}</option>
          <option value="best">{t("set.qualityBest")}</option>
          <option value="bitrate">{t("set.qualityBitrate")}</option>
          <option value="1080p">{t("set.quality1080")}</option>
          <option value="720p">{t("set.quality720")}</option>
          <option value="480p">{t("set.quality480")}</option>
        </select>
      </label>
      <label><span>{t("set.renderMode")}</span>
        <select bind:value={modelSettings.render_mode}>
          <option value="">{t("model.useGlobal")}</option>
          <option value="copy">{t("set.copy")}</option>
          <option value="nvenc">{t("set.nvenc")}</option>
        </select>
      </label>
      <label><span>{t("set.codec")}</span>
        <select bind:value={modelSettings.video_codec}>
          <option value="">{t("model.useGlobal")}</option>
          <option value="h264">H.264</option>
          <option value="hevc">H.265 / HEVC</option>
          <option value="av1">AV1</option>
        </select>
      </label>
      <label><span>{t("set.folderPerModel")}</span>
        <select bind:value={modelSettings.folder_per_model}>
          <option value="">{t("model.useGlobal")}</option>
          <option value="1">{t("common.yes")}</option>
          <option value="0">{t("common.no")}</option>
        </select>
      </label>
      <label class="wide"><span>{t("set.watermark")}</span>
        <input type="text" maxlength="64" bind:value={modelSettings.watermark_text} placeholder={t("model.useGlobal")} />
      </label>
      <label><span>{t("set.downloadPosts")}</span>
        <select bind:value={modelSettings.download_posts}>
          <option value="">{t("model.useGlobal")}</option>
          <option value="1">{t("common.yes")}</option>
          <option value="0">{t("common.no")}</option>
        </select>
      </label>
      <label class="wide"><span>{t("set.filename")}</span>
        <input type="text" maxlength="200" bind:value={modelSettings.filename_template} placeholder={t("model.useGlobal")} />
      </label>
    </div>
    <button class="primary sm" disabled={savingSettings} onclick={saveModelSettings}>{savingSettings ? t("set.saving") : t("set.save")}</button>
  </details>

  {#if loading}
    <div class="empty">{t("set.loading")}</div>
  {:else if !data}
    <div class="empty">{t("model.noVideos", { user })}</div>
  {:else}
    <div class="facts">
      <div><small>{t("model.recorded")}</small><b>{hm(data.seconds)}</b></div>
      <div><small>{t("stats.videos")}</small><b>{data.count} · {data.size}</b></div>
      <div><small>{t("model.avgDuration")}</small><b>{data.avg}</b></div>
      <div><small>{t("model.oftenLive")}</small><b>{bestWindow ? `${bestWindow.from}–${bestWindow.to}` : "—"}</b></div>
    </div>
    {#if bestWindow}
      <p class="insight"><Icon name="chart" size={15} /><span>{t("model.insightEs", { share: bestWindow.share, from: bestWindow.from, to: bestWindow.to })}{#if bestDay}{t("model.insightDay", { day: bestDay })}{/if}</span></p>
    {/if}
    <div class="charts">
      <section class="chart"><h3>{t("model.byHour")}</h3>
        <BarChart values={data.hours} labels={hourLabels} tickEvery={3} format={hm} tipLabel={(_, i) => `${pad(i)} – ${pad(i + 1)}`} height={110} /></section>
      <section class="chart"><h3>{t("model.byWeekday")}</h3>
        <BarChart values={data.weekdays} labels={t("stats.weekdayShort").split(",")} format={hm} tipLabel={(_, i) => DAYS[i]} height={110} /></section>
    </div>
  {/if}

  {#if vids.length}
    <h2 class="sec">{t("model.theirVideos")} <span class="c">{data?.count ?? vids.length}</span><span class="line"></span>
      <button class="ghost sm" onclick={() => showModelVideos(user)}>{t("model.seeAll")}<Icon name="chevron" size={14} /></button></h2>
    <div class="grid">
      {#each vids as v, i (v.p)}
        <button class="vc" onclick={() => openPlayer(vids, i)} title={t("render.play")}>
          <span class="im"><img loading="lazy" src={url(`/library/thumb?p=${encodeURIComponent(v.p)}`)} alt="" />
            {#if v.seen === false}<span class="new">{t("model.new")}</span>{/if}<span class="dur num">{v.duration}</span>
            <span class="play"><span><Icon name="play" size={18} /></span></span></span>
          <span class="m">{v.date} · {v.size}{#if v.fav} · <span class="fav">{t("model.favorite")}</span>{/if}</span>
        </button>
      {/each}
    </div>
  {/if}

  {#if mediaOpen}
    <div class="lightbox" role="dialog" aria-modal="true" aria-label={mediaOpen.title} tabindex="-1">
      <button type="button" class="lbback" aria-label={t("model.closeMedia")} onclick={() => (mediaOpen = null)}></button>
      <button type="button" class="lbnav prev" aria-label={t("model.prevMedia")} onclick={() => stepMedia(-1)}>‹</button>
      <button type="button" class="lbnav next" aria-label={t("model.nextMedia")} onclick={() => stepMedia(1)}>›</button>
      <figure>
        {#if mediaOpen.kind === "video" && mediaOpen.video}
          <!-- svelte-ignore a11y_media_has_caption -->
          <video controls autoplay playsinline poster={mediaSrc(mediaOpen.id)} src={mediaSrc(mediaOpen.id, true)}></video>
        {:else}
          <img src={mediaSrc(mediaOpen.id)} alt={mediaOpen.title} />
        {/if}
        <figcaption>
          <span class="ltitle">{mediaOpen.title}</span>
          {#if mediaList.length > 1}<span class="chip">{t("model.mediaCount", { i: mediaIndex + 1, n: mediaList.length })}</span>{/if}
          {#if mediaOpen.kind === "video"}<span class="chip">{mediaOpen.video ? t("model.publicVideo") : t("model.videoCover")}</span>{/if}
          <span class="grow"></span>
          {#if mediaOpen.source}
            <button class="ghost sm" onclick={() => openUrl(mediaOpen!.source!)}><Icon name="external" size={14} />{t("model.openSource")}</button>
          {/if}
          <button class="ghost sm" onclick={() => (mediaOpen = null)}><Icon name="close" size={14} />{t("model.closeMedia")}</button>
        </figcaption>
      </figure>
    </div>
  {/if}
</div>

<svelte:window onkeydown={(ev) => {
  if (ev.defaultPrevented) return;
  if (!mediaOpen || app.confirm || app.popup || app.palette || ev.isComposing) return;
  if (ev.key === "Escape") mediaOpen = null;
  else if (ev.key === "ArrowLeft") stepMedia(-1);
  else if (ev.key === "ArrowRight") stepMedia(1);
}} />

<style>
  .back { color: var(--muted); padding: 4px 8px 4px 4px; margin-bottom: 14px; }
  .prof { display: flex; gap: 18px; align-items: center; margin-bottom: 20px; flex-wrap: wrap; }
  .av { width: 72px; height: 72px; border-radius: 50%; flex-shrink: 0; display: grid; place-items: center; font-size: 22px; font-weight: 700; color: hsl(var(--h) 45% 82%); background: hsl(var(--h) 28% 22%); object-fit: cover; box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--sw-bg); }
  .av.live { box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--live); }
  .prof h1 { font-size: 26px; gap: 10px; }
  .meta { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; color: var(--muted); font-size: 13.5px; margin-top: 6px; }
  .reason { margin-top: 6px; color: var(--violet); font-size: 13px; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: var(--danger-text); }
  .acts { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }
  .on-bell { color: var(--amber); border-color: rgba(242, 178, 69, .45); }
  .facts { display: flex; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); margin-bottom: 14px; }
  .facts div { flex: 1; padding: 12px 16px; border-left: 1px solid var(--line); min-width: 0; }
  .facts div:first-child { border-left: 0; }
  .facts small { color: var(--faint); font-size: 12.5px; display: block; }
  .facts b { font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .insight { display: flex; gap: 8px; align-items: flex-start; margin: 0 0 14px; padding: 9px 12px; border-radius: 9px; background: var(--info-bg); border: 1px solid var(--accent-line); color: var(--info-text); font-size: 13.5px; }
  .insight :global(svg) { flex-shrink: 0; margin-top: 2px; color: var(--accent); }
  .charts { display: grid; grid-template-columns: 1.5fr 1fr; gap: 14px; }
  .chart { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px 12px; min-width: 0; }
  .chart h3 { margin: 0 0 12px; font-size: 14px; font-weight: 600; }
  .sec .ghost { margin-left: 4px; font-size: 12.5px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px 14px; }
  .vc { display: flex; flex-direction: column; align-items: stretch; gap: 6px; padding: 0; background: transparent; border: 0; text-align: left; font-weight: 400; }
  .vc:hover { background: transparent; }
  .im { position: relative; aspect-ratio: 16/9; border-radius: 9px; overflow: hidden; background: var(--thumb-bg); outline: 1px solid rgba(255,255,255,.04); }
  .vc:hover .im, .vc:focus-visible .im { outline: 2px solid var(--accent); }
  .im img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .dur { position: absolute; right: 7px; bottom: 7px; font-size: 11.5px; font-weight: 600; padding: 0 6px; border-radius: 5px; background: rgba(0,0,0,.75); }
  .new { position: absolute; left: 7px; bottom: 7px; font-size: 11px; font-weight: 700; padding: 0 6px; border-radius: 5px; background: var(--accent); color: var(--accent-ink); }
  .play { position: absolute; inset: 0; display: grid; place-items: center; opacity: 0; transition: opacity .15s; background: rgba(0,0,0,.28); }
  .play > span { width: 42px; height: 42px; border-radius: 50%; background: rgba(255,255,255,.93); color: #111; display: grid; place-items: center; }
  .vc:hover .play { opacity: 1; }
  .m { color: var(--faint); font-size: 12.5px; }
  .fav { color: var(--amber); }
  .dname { color: var(--muted); font-size: 14px; margin-top: 2px; }
  .profile { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px 10px; margin-bottom: 16px; }
  .psum { background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 16px; margin-bottom: 16px; }
  .psum h3 { margin: 0 0 8px; font-size: 14px; font-weight: 600; }
  .psum-table { border-collapse: collapse; font-size: 13px; }
  .psum-table th, .psum-table td { padding: 4px 14px 4px 0; text-align: right; font-variant-numeric: tabular-nums; }
  .psum-table thead th { color: var(--faint); font-weight: 500; font-size: 12.5px; }
  .psum-table tbody th { text-align: left; color: var(--muted); font-weight: 500; padding-right: 24px; }
  .psum-table tr.has-missing td { color: var(--amber); }
  .psum .warn { display: flex; align-items: center; gap: 6px; margin: 10px 0 0; color: var(--amber); font-size: 13px; }
  .mset { margin: 0 0 18px; padding: 10px 14px 14px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); }
  .mset summary { cursor: pointer; font-weight: 600; font-size: 14px; }
  .mset .lead { margin: 6px 0 10px; }
  .mset-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 16px; margin-bottom: 12px; }
  .mset-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; color: var(--muted); }
  .mset-grid label.wide { grid-column: 1 / -1; }
  .mset-grid select, .mset-grid input { width: 100%; }
  .pgrid { display: flex; flex-wrap: wrap; gap: 10px 32px; }
  .pgrid small { display: block; color: var(--faint); font-size: 12.5px; }
  .pgrid b { font-weight: 600; }
  .status { margin: 12px 0 0; color: var(--info-text); font-size: 13.5px; }
  .about { margin: 12px 0 2px; white-space: pre-wrap; line-height: 1.55; color: var(--muted); max-width: 80ch; display: -webkit-box; -webkit-line-clamp: 5; line-clamp: 5; -webkit-box-orient: vertical; overflow: hidden; }
  .about.open { display: block; }
  .tags { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 12px; }
  .tags small { color: var(--faint); font-size: 12.5px; margin-right: 4px; }
  .tags span { font-size: 12.5px; padding: 1px 9px; border-radius: 99px; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }
  .tags span.auto { border-style: dashed; color: var(--faint); }
  .links a { font-size: 12.5px; padding: 1px 9px; border-radius: 99px; background: var(--panel-2); border: 1px solid var(--border); color: var(--accent); text-decoration: none; }
  .links a:hover { border-color: var(--accent); }
  .wish { margin-top: 12px; } .wish small { display: block; color: var(--faint); font-size: 12.5px; margin-bottom: 4px; }
  .wish p { margin: 0; white-space: pre-wrap; line-height: 1.5; color: var(--muted); font-size: 13.5px; max-width: 80ch; display: -webkit-box; -webkit-line-clamp: 4; line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
  .medias { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; margin-top: 14px; max-width: 720px; }
  .mt { position: relative; aspect-ratio: 1/1; padding: 0; border-radius: 9px; overflow: hidden; background: var(--thumb-bg); border: 1px solid var(--border); }
  .mt:hover, .mt:focus-visible { border-color: var(--accent); }
  .mt img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .mplay { position: absolute; inset: 0; display: grid; place-items: center; color: #fff; background: rgba(0,0,0,.32); }
  .mplay :global(svg) { width: 34px; height: 34px; padding: 8px; border-radius: 50%; background: rgba(255,255,255,.92); color: #111; }
  .pfoot { display: flex; align-items: center; gap: 6px; margin-top: 12px; padding-top: 8px; border-top: 1px solid var(--line); flex-wrap: wrap; }
  .pload { margin: -6px 0 16px; display: flex; align-items: center; gap: 8px; }
  .lightbox { position: fixed; inset: 0; z-index: 200; background: rgba(3, 5, 9, .86); backdrop-filter: blur(3px); display: grid; place-items: center; padding: 32px; }
  .lbback { position: absolute; inset: 0; width: 100%; height: 100%; padding: 0; border: 0; border-radius: 0; background: transparent; cursor: zoom-out; }
  .lightbox figure { position: relative; z-index: 1; margin: 0; max-width: min(1100px, 92vw); max-height: 88vh; display: flex; flex-direction: column; gap: 8px; }
  .lightbox img { max-width: 100%; max-height: calc(88vh - 52px); object-fit: contain; border-radius: 10px; background: var(--thumb-bg); }
  .lightbox video { max-width: 100%; max-height: calc(88vh - 52px); border-radius: 10px; background: #000; }
  .lightbox figcaption { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; color: var(--muted); font-size: 13px; }
  .ltitle { color: var(--text); font-weight: 550; }
  .chip { font-size: 11px; padding: 0 7px; border-radius: 99px; border: 1px solid var(--border); background: var(--panel-2); color: var(--faint); }
  .lbnav { position: absolute; top: 50%; transform: translateY(-50%); z-index: 2; width: 46px; height: 64px; padding: 0; border-radius: 10px; border: 1px solid rgba(255, 255, 255, .18); background: rgba(15, 20, 32, .82); color: #fff; font-size: 34px; line-height: 1; display: grid; place-items: center; cursor: pointer; }
  .lbnav:hover { border-color: var(--accent); }
  .lbnav.prev { left: 18px; }
  .lbnav.next { right: 18px; }
  @media (max-width: 1000px) { .charts { grid-template-columns: 1fr; } }
</style>
