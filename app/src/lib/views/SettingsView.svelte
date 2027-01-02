<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import { enable, disable, isEnabled } from "@tauri-apps/plugin-autostart";
  import { app, confirmDialog, report, toast } from "../store.svelte";
  import { get, post } from "../api";
  import { i18n, LANGS, setLang, t } from "../i18n.svelte";
  import Icon from "../Icon.svelte";
  import { ui, setTheme, setNav, setCorner, type Theme, type Corner } from "../theme.svelte";

  type S = Record<string, any>;
  let s = $state<S | null>(null);
  let bundled = $state<string | null>(null);
  let gpu = $state<{ method: string; name: string; available: string[]; encoder?: string } | null>(null);
  let autostart = $state(false);
  let saving = $state(false);
  let snapshot = $state("");
  const dirty = $derived(!!s && snapshot !== JSON.stringify([s, autostart]));
  const SECTIONS = $derived([
    { id: "app", label: t("set.appearance") },
    { id: "lang", label: t("set.general") },
    { id: "rec", label: t("set.rec") },
    { id: "video", label: t("set.video") },
    { id: "posts", label: t("set.posts") },
    { id: "notify", label: t("set.notify") },
    { id: "net", label: t("set.network") },
    { id: "clean", label: t("set.clean") },
    { id: "paths", label: t("set.paths") },
  ]);
  let active = $state("rec");
  function jump(id: string) {
    active = id;
    document.getElementById("set-" + id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  let preview = $state<{ count: number; gb: number; examples: string[] } | null>(null);
  let previewTimer: ReturnType<typeof setTimeout> | null = null;

  const themes = $derived<{ id: Theme; label: string; hint: string }[]>([
    { id: "oled", label: t("set.themeOled"), hint: t("set.themeOledHint") },
    { id: "dark", label: t("set.themeDark"), hint: t("set.themeDarkHint") },
    { id: "light", label: t("set.themeLight"), hint: t("set.themeLightHint") },
  ]);
  const corners = $derived<{ id: Corner; label: string }[]>([
    { id: "tl", label: t("set.cornerTL") },
    { id: "tr", label: t("set.cornerTR") },
    { id: "bl", label: t("set.cornerBL") },
    { id: "br", label: t("set.cornerBR") },
  ]);

  const codecs = $derived([
    { id: "h264", label: t("set.codecH264") },
    { id: "hevc", label: t("set.codecHevc") },
    { id: "av1", label: t("set.codecAv1") },
  ]);

  const gpuLabel = $derived(
    gpu?.method
      ? `${gpu.name || "GPU"} · ${gpu.method.toUpperCase()}${gpu.encoder ? ` · ${gpu.encoder}` : ""}`
      : (gpu?.encoder ? `${t("set.gpuEncode")} · ${gpu.encoder}` : t("set.gpuNone"))
  );

  async function load() {
    const d = await get<{ settings: S; paths: S; ffmpeg_bundled: string | null; gpu?: { method: string; name: string; available: string[]; encoder?: string } }>("/api/settings");
    s = { ...d.settings, ...d.paths };
    bundled = d.ffmpeg_bundled;
    gpu = d.gpu ?? null;
    try { autostart = await isEnabled(); } catch {}
    snapshot = JSON.stringify([s, autostart]);
    runPreview();
  }

  function schedulePreview() {
    if (previewTimer) clearTimeout(previewTimer);
    previewTimer = setTimeout(runPreview, 400);
  }

  let previewSeq = 0;
  async function runPreview() {
    if (!s) return;
    const seq = ++previewSeq;
    const d = Number(s.cleanup_max_age_days) || 0, g = Number(s.cleanup_max_gb_per_model) || 0;
    if (d <= 0 && g <= 0) { preview = null; return; }
    try {
      const result = await get<{ count: number; gb: number; examples: string[] }>(`/cleanup/preview?days=${d}&gb=${g}`);
      if (seq === previewSeq) preview = result;
    } catch {
      if (seq === previewSeq) preview = null;
    }
  }

  const DEFAULT_FILENAME_TEMPLATE = "{model_username}-{platform}-{DateTime}";
  const FILENAME_PLACEHOLDERS = ["{model_username}", "{Platform}", "{platform}", "{DateTime}", "{Date}", "{Time}"];
  function filenamePreview(template: string): string {
    const d = new Date();
    const p = (n: number) => String(n).padStart(2, "0");
    const off = -d.getTimezoneOffset();
    const tz = `${off >= 0 ? "+" : "-"}${p(Math.floor(Math.abs(off) / 60))}_${p(Math.abs(off) % 60)}`;
    const date = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    const hms = `${p(d.getHours())}_${p(d.getMinutes())}_${p(d.getSeconds())}`;
    const values: Record<string, string> = {
      "{model_username}": "model1294", "{Platform}": "STRIPCHAT", "{platform}": "Stripchat",
      "{DateTime}": `${date}T${hms}${tz}`, "{Date}": date, "{Time}": hms,
    };
    let name = (template || "").trim();
    for (const [k, v] of Object.entries(values)) name = name.split(k).join(v);
    if (!name) name = `model1294-Stripchat-${date}T${hms}${tz}`;
    const bad = (c: string) => c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127 || c.charCodeAt(0) === 92 || "<>:\"/|?*".includes(c);
    name = name.split("").map((c) => (bad(c) ? "_" : c)).join("").replace(/[ .]+$/, "");
    return name.toLowerCase().endsWith(".mp4") ? name : name + ".mp4";
  }
  const filenameExample = $derived(filenamePreview(s?.filename_template ?? ""));

  async function save(ev?: SubmitEvent) {
    ev?.preventDefault();
    if (!s) return;
    if (preview && preview.count > 0) {
      const ok = await confirmDialog(t("set.cleanupTitle"), t("set.cleanupConfirm", { n: preview.count, gb: preview.gb }), { ok: t("set.save"), danger: true });
      if (!ok) return;
    }
    saving = true;
    try {
      const res = await post<{ ok: boolean; msg: string }>("/api/settings", s)
        .catch(() => ({ ok: false, msg: t("common.engineDown") }));
      report(res);
      try {
        if (autostart !== (await isEnabled())) {
          if (autostart) await enable(); else await disable();
          toast(autostart ? t("set.autostartOn") : t("set.autostartOff"));
        }
      } catch (e) {
        toast(t("set.autostartError"), "warn");
      }
      await invoke("set_close_to_tray", { enabled: !!s.close_to_tray }).catch(() => {});
      if (res.ok) await load();
    } finally {
      saving = false;
    }
  }

  async function testNotify() {
    report(await post("/api/notify/test").catch(() => ({ ok: false, msg: t("common.engineDown") })));
  }

  onMount(load);
  onDestroy(() => {
    if (previewTimer) { clearTimeout(previewTimer); previewTimer = null; }
  });
</script>

<div class="page">
  <div class="ph">
    <h1>{t("nav.settings")}</h1>
    {#if s && !dirty}<span class="saved"><Icon name="check" size={14} />{t("set.saved")}</span>{/if}
  </div>

  {#if !s}
    <div class="empty">{t("set.loading")}</div>
  {:else}
    <div class="set">
      <nav class="snav" aria-label={t("set.navAria")}>
        {#each SECTIONS as x (x.id)}
          <button class:on={active === x.id} onclick={() => jump(x.id)}>{x.label}</button>
        {/each}
      </nav>

      <form class="body" onsubmit={save}>
        <section id="set-app">
          <h2>{t("set.appearance")}</h2>
          <p class="lead">{t("set.appearanceLead")}</p>
          <div class="fld col">
            <div><b>{t("set.theme")}</b><small>{t("set.themeHint")}</small></div>
            <div class="themesgrid" role="group" aria-label={t("set.theme")}>
              {#each themes as th (th.id)}
                <button type="button" class="themecard" class:on={ui.theme === th.id} aria-pressed={ui.theme === th.id} onclick={() => setTheme(th.id)}>
                  <span class="swatch {th.id}" aria-hidden="true"><i></i><i></i><i></i></span>
                  <span class="tn">{th.label}</span>
                  <small>{th.hint}</small>
                </button>
              {/each}
            </div>
          </div>
          <div class="fld col">
            <div><b>{t("set.navPosition")}</b><small>{t("set.navPositionHint")}</small></div>
            <div class="seg" role="group" aria-label={t("set.navPosition")}>
              <button type="button" class:on={ui.nav === "vertical"} aria-pressed={ui.nav === "vertical"} onclick={() => setNav("vertical")}>{t("set.navVertical")}</button>
              <button type="button" class:on={ui.nav === "horizontal"} aria-pressed={ui.nav === "horizontal"} onclick={() => setNav("horizontal")}>{t("set.navHorizontal")}</button>
            </div>
          </div>
          <div class="fld col">
            <div><b>{t("set.notifyCorner")}</b><small>{t("set.notifyCornerHint")}</small></div>
            <div class="corners" role="group" aria-label={t("set.notifyCorner")}>
              {#each corners as c (c.id)}
                <button type="button" class="cornerbtn" class:on={ui.corner === c.id} aria-pressed={ui.corner === c.id} onclick={() => setCorner(c.id)}>
                  <span class="cw" aria-hidden="true"><i class="cdot {c.id}"></i></span>
                  <span>{c.label}</span>
                </button>
              {/each}
            </div>
          </div>
        </section>

        <section id="set-lang">
          <h2>{t("set.general")}</h2>
          <p class="lead">{t("set.langHint")}</p>
          <div class="fld">
            <div><b>{t("set.lang")}</b></div>
            <div class="in">
              {#each LANGS as l (l.id)}
                <button type="button" class="lang" class:on={i18n.lang === l.id} onclick={() => setLang(l.id)}>{l.label}</button>
              {/each}
            </div>
          </div>
          <div class="fld">
            <div><b>{t("set.channel")}</b><small>{t("set.channelHint")}</small></div>
            <div class="in"><select bind:value={s.update_channel}>
              <option value="stable">{t("set.channelStable")}</option>
              <option value="beta">{t("set.channelBeta")}</option>
            </select></div>
          </div>
          <div class="fld">
            <div><b>{t("set.viewersExact")}</b><small>{t("set.viewersExactHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.viewers_exact} role="switch" aria-checked={!!s.viewers_exact} aria-label={t("set.viewersExact")} onclick={() => (s!.viewers_exact = !s!.viewers_exact)}></button></div>
          </div>
        </section>

        <section id="set-rec">
          <h2>{t("set.rec")}</h2>
          <p class="lead">{t("set.recLead")}</p>
          <div class="fld">
            <div><b>{t("set.launch")}</b></div>
            <div class="in"><select bind:value={s.recording_on_launch}>
              <option value="off">{t("set.launchOff")}</option>
              <option value="on">{t("set.launchOn")}</option>
              <option value="last">{t("set.launchLast")}</option>
            </select></div>
          </div>
          <div class="fld">
            <div><b>{t("set.interval")}</b><small>{t("set.intervalHint")}</small></div>
            <div class="in"><input type="number" min="10" max="600" step="5" bind:value={s.check_interval_seconds} /><span class="u">s</span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.viewersRefresh")}</b><small>{t("set.viewersRefreshHint")}</small></div>
            <div class="in"><input type="number" min="0" max="3600" step="5" bind:value={s.viewers_refresh_seconds} /><span class="u">s</span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.maxRecs")}</b><small>{t("set.maxRecsHint")}</small></div>
            <div class="in"><input type="number" min="0" max="500" step="1" bind:value={s.max_concurrent_recordings} /><span class="u"></span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.quality")}</b><small>{t("set.qualityHint")}</small></div>
            <div class="in"><select bind:value={s.recording_quality}>
              <option value="best">{t("set.qualityBest")}</option>
              <option value="bitrate">{t("set.qualityBitrate")}</option>
              <option value="1080p">{t("set.quality1080")}</option>
              <option value="720p">{t("set.quality720")}</option>
              <option value="480p">{t("set.quality480")}</option>
            </select></div>
          </div>
          <div class="fld">
            <div><b>{t("set.stall")}</b><small>{t("set.stallHint")}</small></div>
            <div class="in"><input type="number" min="0" max="3600" step="5" bind:value={s.stall_seconds} /><span class="u">s</span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.minFree")}</b><small>{t("set.minFreeHint")}</small></div>
            <div class="in"><input type="number" min="0" max="10000" step="1" bind:value={s.min_free_gb} /><span class="u">GB</span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.lowPriority")}</b><small>{t("set.lowPriorityHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.low_priority} role="switch" aria-checked={!!s.low_priority} aria-label={t("set.lowPriority")} onclick={() => (s!.low_priority = !s!.low_priority)}></button></div>
          </div>
          <div class="fld">
            <div><b>{t("set.focusNewModels")}</b><small>{t("set.focusNewModelsHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.focus_new_models} role="switch" aria-checked={!!s.focus_new_models} aria-label={t("set.focusNewModels")} onclick={() => (s!.focus_new_models = !s!.focus_new_models)}></button></div>
          </div>
          <div class="fld">
            <div><b>{t("set.schedule")}</b><small>{t("set.scheduleHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.record_schedule_enabled} role="switch" aria-checked={!!s.record_schedule_enabled} aria-label={t("set.schedule")} onclick={() => (s!.record_schedule_enabled = !s!.record_schedule_enabled)}></button></div>
          </div>
          <div class="fld" class:disabled={!s.record_schedule_enabled}>
            <div><b>{t("set.scheduleWindow")}</b><small>{t("set.scheduleWindowHint")}</small></div>
            <div class="in">
              <input type="time" bind:value={s.record_schedule_from} />
              <span class="u">–</span>
              <input type="time" bind:value={s.record_schedule_to} />
            </div>
          </div>
          <div class="fld col">
            <div><b>{t("set.postAction")}</b><small>{t("set.postActionHint")}</small></div>
            <input type="text" maxlength="500" bind:value={s.post_action_command} placeholder={t("set.postActionPlaceholder")} />
          </div>
        </section>

        <section id="set-video">
          <h2>{t("set.video")}</h2>
          <p class="lead">{t("set.videoLead")}</p>
          <div class="fld">
            <div><b>{t("set.renderMode")}</b><small>{t("set.renderModeHint")}</small></div>
            <div class="in"><select bind:value={s.render_mode}>
              <option value="copy">{t("set.copy")}</option>
              <option value="nvenc">{t("set.nvenc")}</option>
            </select></div>
          </div>
          <div class="fld">
            <div><b>{t("set.renders")}</b><small>{t("set.rendersHint")}</small></div>
            <div class="in"><select bind:value={s.max_concurrent_renders}>
              <option value={1}>{t("set.renders1")}</option><option value={2}>2</option><option value={3}>3</option><option value={4}>4</option>
            </select></div>
          </div>
          <div class="fld" class:disabled={s.render_mode !== "nvenc"}>
            <div><b>{t("set.codec")}</b><small>{t("set.codecHint")}</small></div>
            <div class="in"><select bind:value={s.video_codec}>{#each codecs as c}<option value={c.id}>{c.label}</option>{/each}</select></div>
          </div>
          <div class="fld">
            <div><b>{t("set.gpuDecode")}</b><small>{gpuLabel}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.hwaccel !== "off"} role="switch" aria-checked={s.hwaccel !== "off"} aria-label={t("set.gpuDecode")} onclick={() => (s!.hwaccel = s!.hwaccel === "off" ? "auto" : "off")}></button></div>
          </div>
          <p class="lead">{t("set.gpuDecodeHint")}</p>
          <div class="fld">
            <div><b>{t("set.folderPerModel")}</b><small>{t("set.folderPerModelHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.folder_per_model} role="switch" aria-checked={!!s.folder_per_model} aria-label={t("set.folderPerModel")} onclick={() => (s!.folder_per_model = !s!.folder_per_model)}></button></div>
          </div>
          <div class="fld col">
            <div><b>{t("set.watermark")}</b><small>{t("set.watermarkHint")}</small></div>
            <input type="text" maxlength="64" bind:value={s.watermark_text} placeholder="StreamRecorder" />
          </div>
          <div class="fld col">
            <div><b>{t("set.filename")}</b><small>{t("set.filenameHint")}</small></div>
            <input type="text" maxlength="200" bind:value={s.filename_template} placeholder={DEFAULT_FILENAME_TEMPLATE} />
            <small>{#each FILENAME_PLACEHOLDERS as ph (ph)}<code>{ph}</code> {/each}</small>
            <div class="preview">{t("set.filenamePreview")} <code>{filenameExample}</code></div>
          </div>
          <div class="fld">
            <div><b>{t("set.mergeGap")}</b><small>{t("set.noMerge")}</small></div>
            <div class="in"><input type="number" min="0" max="240" bind:value={s.merge_gap_minutes} /><span class="u">min</span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.minLength")}</b><small>{t("set.minLengthHint")}</small></div>
            <div class="in"><input type="number" min="0" max="3600" step="5" bind:value={s.min_recording_seconds} /><span class="u">s</span></div>
          </div>
        </section>

        <section id="set-posts">
          <h2>{t("set.posts")}</h2>
          <p class="lead">{t("set.postsLead")}</p>
          <div class="fld">
            <div><b>{t("set.downloadPosts")}</b><small>{t("set.downloadPostsHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.download_posts} role="switch" aria-checked={!!s.download_posts} aria-label={t("set.downloadPosts")} onclick={() => (s!.download_posts = !s!.download_posts)}></button></div>
          </div>
          <div class="fld" class:disabled={!s.download_posts}>
            <div><b>{t("set.redownloadMissing")}</b><small>{t("set.redownloadMissingHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.posts_redownload_missing} role="switch" aria-checked={!!s.posts_redownload_missing} aria-label={t("set.redownloadMissing")} onclick={() => (s!.posts_redownload_missing = !s!.posts_redownload_missing)}></button></div>
          </div>
        </section>

        <section id="set-notify">
          <h2>{t("set.notify")}</h2>
          <p class="lead">{t("set.notifyLead")}</p>
          <div class="fld">
            <div><b>{t("set.notifyLive")}</b></div>
            <div class="in"><button type="button" class="sw" class:on={s.notify_on_live} role="switch" aria-checked={!!s.notify_on_live} aria-label={t("set.notifyLiveAria")} onclick={() => (s!.notify_on_live = !s!.notify_on_live)}></button></div>
          </div>
          <div class="fld">
            <div><b>{t("set.notifyRender")}</b></div>
            <div class="in"><button type="button" class="sw" class:on={s.notify_on_render} role="switch" aria-checked={!!s.notify_on_render} aria-label={t("set.notifyRenderAria")} onclick={() => (s!.notify_on_render = !s!.notify_on_render)}></button></div>
          </div>
          <div class="fld">
            <div><b>{t("set.closeToTray")}</b><small>{t("set.closeToTrayHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={s.close_to_tray} role="switch" aria-checked={!!s.close_to_tray} aria-label={t("set.trayAria")} onclick={() => (s!.close_to_tray = !s!.close_to_tray)}></button></div>
          </div>
          <div class="fld">
            <div><b>{t("set.autostart")}</b><small>{t("set.autostartHint")}</small></div>
            <div class="in"><button type="button" class="sw" class:on={autostart} role="switch" aria-checked={autostart} aria-label={t("set.autostartAria")} onclick={() => (autostart = !autostart)}></button></div>
          </div>
          <div class="fld">
            <div><b>{t("set.testNotify")}</b><small>{t("set.testNotifyHint")}</small></div>
            <div class="in"><button type="button" class="sm" onclick={testNotify}><Icon name="bell" size={14} />{t("set.testNotifyBtn")}</button></div>
          </div>
        </section>

        <section id="set-net">
          <h2>{t("set.network")}</h2>
          <p class="lead">{t("set.networkLead")}</p>
          <div class="fld col">
            <div><b>{t("set.proxy")}</b><small>{t("set.proxyHint")}</small></div>
            <input type="text" bind:value={s.proxy_url} placeholder={t("set.proxyPlaceholder")} />
          </div>
          <div class="fld col">
            <div><b>{t("set.dns")}</b><small>{t("set.dnsHint")}</small></div>
            <input type="text" bind:value={s.dns_servers} placeholder="1.1.1.1, 9.9.9.9" />
          </div>
          <div class="fld col">
            <div><b>{t("set.webhook")}</b><small>{t("set.webhookHint")}</small></div>
            <input type="text" bind:value={s.webhook_url} placeholder="https://discord.com/api/webhooks/..." />
          </div>
          <div class="fld col">
            <div><b>{t("set.webhookTemplate")}</b><small>{t("set.webhookTemplateHint")}</small></div>
            <textarea rows="3" bind:value={s.webhook_template}></textarea>
          </div>
          <div class="fld col">
            <div><b>{t("set.telegramToken")}</b><small>{t("set.telegramTokenHint")}</small></div>
            <input type="text" bind:value={s.telegram_bot_token} placeholder="123456789:AA..." />
          </div>
          <div class="fld col">
            <div><b>{t("set.telegramChat")}</b><small>{t("set.telegramChatHint")}</small></div>
            <input type="text" bind:value={s.telegram_chat_id} placeholder={t("set.telegramChatPlaceholder")} />
          </div>
        </section>

        <section id="set-clean">
          <h2>{t("set.clean")}</h2>
          <p class="lead warnlead">{t("set.cleanLeadA")}<code>{t("set.cleanLeadFile")}</code>{t("set.cleanLeadB")}</p>
          <div class="fld">
            <div><b>{t("set.cleanDays")}</b></div>
            <div class="in"><input type="number" min="0" max="3650" bind:value={s.cleanup_max_age_days} oninput={schedulePreview} /><span class="u">{t("set.days")}</span></div>
          </div>
          <div class="fld">
            <div><b>{t("set.cleanGb")}</b><small>{t("set.cleanGbHint")}</small></div>
            <div class="in"><input type="number" min="0" max="100000" bind:value={s.cleanup_max_gb_per_model} oninput={schedulePreview} /><span class="u">GB</span></div>
          </div>
          <div class="preview" class:danger={preview && preview.count > 0}>
            {#if !preview}{t("set.cleanOff")}
            {:else if !preview.count}{t("set.cleanNothing")}
            {:else}<b>{t("set.cleanWould", { n: preview.count, gb: preview.gb })}</b>{#each preview.examples as ex}<div class="ellipsis">{ex}</div>{/each}{/if}
          </div>
        </section>

        <section id="set-paths">
          <h2>{t("set.paths")}</h2>
          <p class="lead">{t("set.pathsLead")}</p>
          <div class="fld col">
            <div><b>{t("set.outDir")}</b></div>
            <input type="text" bind:value={s.output_dir} />
          </div>
          <div class="fld col">
            <div><b>{t("set.tempDir")}</b><small>{t("set.tempDirHint")}</small></div>
            <input type="text" bind:value={s.temp_dir} />
          </div>
          <div class="fld col">
            <div><b>{t("set.ffmpegPath")}</b>{#if bundled}<small>{s.ffmpeg_path === bundled ? t("set.ffmpegBundledNow") : t("set.ffmpegBundledHint")}</small>{/if}</div>
            <input type="text" bind:value={s.ffmpeg_path} placeholder={t("set.ffmpegPlaceholder")} />
          </div>
          {#if app.dataDir}<p class="faint small">{t("set.dataDir")} <span class="mono">{app.dataDir}</span></p>{/if}
        </section>

        {#if dirty}
          <div class="savebar">
            <span class="grow">{t("set.unsaved")}</span>
            <button type="button" class="ghost" onclick={load}>{t("set.discard")}</button>
            <button class="primary" type="submit" disabled={saving}><Icon name="check" size={16} />{saving ? t("set.saving") : t("set.save")}</button>
          </div>
        {/if}
      </form>
    </div>
  {/if}
</div>

<style>
  .saved { color: var(--green); font-size: 13px; display: inline-flex; gap: 6px; align-items: center; }
  .set { display: grid; grid-template-columns: 190px minmax(0, 760px); gap: 36px; }
  .snav { display: flex; flex-direction: column; gap: 1px; position: sticky; top: 0; align-self: start; }
  .snav button { justify-content: flex-start; background: transparent; border: 0; padding: 7px 10px; border-radius: 7px; color: var(--muted); font-weight: 500; }
  .snav button:hover { background: var(--panel); color: var(--text); }
  .snav button.on { background: var(--panel-2); color: var(--text); }
  section { margin-bottom: 34px; scroll-margin-top: 16px; }
  section h2 { font-size: 18px; margin: 0 0 2px; font-weight: 650; }
  .lead { color: var(--muted); font-size: 13px; margin: 0 0 6px; }
  .warnlead { color: var(--warn-text); }
  .warnlead code { font-size: 12px; }
  .fld { display: grid; grid-template-columns: minmax(0, 1fr) 240px; gap: 20px; align-items: center; padding: 13px 0; border-bottom: 1px solid var(--line); }
  .fld b { font-weight: 550; display: block; }
  .fld small { color: var(--faint); font-size: 12.5px; display: block; margin-top: 2px; max-width: 58ch; line-height: 1.45; }
  .fld .in { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
  .fld .in select { width: 100%; }
  .fld .in input[type="number"] { width: 96px; text-align: right; font-variant-numeric: tabular-nums; }
  .fld .u { width: 34px; color: var(--muted); font-size: 13px; }
  .fld.col { grid-template-columns: 1fr; gap: 8px; }
  .fld.col input { width: 100%; }
  .disabled { opacity: .5; }
  .lang { padding: 6px 14px; border-radius: 8px; background: var(--panel); border: 1px solid var(--border); color: var(--muted); }
  .lang.on { border-color: var(--accent); color: var(--text); background: var(--panel-2); font-weight: 600; }
  .preview { margin-top: 12px; font-size: 13px; color: var(--muted); background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 9px 12px; line-height: 1.5; }
  .preview.danger { color: var(--danger-text); border-color: var(--danger-line); background: var(--danger-bg); }

  .fld .seg { justify-self: start; }
  .themesgrid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; max-width: 560px; }
  .themecard { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; text-align: left; padding: 9px; border-radius: 8px; background: var(--panel); border: 1px solid var(--border); color: var(--text); white-space: normal; }
  .themecard:hover { border-color: var(--border-strong); background: var(--panel); }
  .themecard.on { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .themecard .tn { font-size: 12.5px; font-weight: 600; margin-top: 7px; }
  .themecard small { font-size: 11px; color: var(--faint); margin: 0; }
  .swatch { display: flex; flex-direction: column; gap: 4px; width: 100%; height: 54px; border-radius: 5px; border: 1px solid #242a33; padding: 7px 7px 7px 18px; position: relative; }
  .swatch::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 12px; background: rgba(255, 255, 255, .05); }
  .swatch i { display: block; height: 4px; border-radius: 2px; background: rgba(255, 255, 255, .14); }
  .swatch i:first-child { width: 55%; background: #f5a524; }
  .swatch i:nth-child(2) { width: 85%; }
  .swatch i:nth-child(3) { width: 68%; }
  .swatch.oled { background: #000000; border-color: #1a1d22; }
  .swatch.dark { background: #14171c; border-color: #242a33; }
  .swatch.light { background: #ffffff; border-color: #e1e5eb; }
  .swatch.light::before { background: #f5f6f8; }
  .swatch.light i { background: #dfe3ea; }
  .swatch.light i:first-child { background: #b86e00; }
  .corners { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; max-width: 340px; width: 100%; }
  .cornerbtn { justify-content: flex-start; gap: 8px; background: var(--panel); border: 1px solid var(--border); color: var(--muted); font-weight: 550; font-size: 12px; padding: 6px 9px; }
  .cornerbtn:hover { color: var(--text); border-color: var(--border-strong); background: var(--panel); }
  .cornerbtn.on { border-color: var(--accent); color: var(--text); background: var(--accent-soft); }
  .cw { display: block; width: 22px; height: 16px; border-radius: 3px; border: 1px solid var(--border-strong); position: relative; flex-shrink: 0; }
  .cdot { position: absolute; width: 6px; height: 6px; border-radius: 2px; background: var(--accent); }
  .cdot.tl { top: 2px; left: 2px; } .cdot.tr { top: 2px; right: 2px; }
  .cdot.bl { bottom: 2px; left: 2px; } .cdot.br { bottom: 2px; right: 2px; }
  .savebar { position: sticky; bottom: 12px; display: flex; align-items: center; gap: 8px; padding: 10px 12px 10px 16px; border-radius: var(--radius); background: var(--panel-2); border: 1px solid var(--accent); box-shadow: var(--shadow); }
</style>
