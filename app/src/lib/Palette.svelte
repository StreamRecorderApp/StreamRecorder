<script lang="ts">
  // Buscador (Ctrl K): modelos, vídeos, apartados y órdenes desde cualquier pantalla.
  import { tick } from "svelte";
  import { app, go, modelKey, openPlayer, openSheet, parseSession, report, sameUser, watchLive, type PlayItem, type Section } from "./store.svelte";
  import { get, post } from "./api";
  import { platformName } from "./format";
  import { t, stateLabel } from "./i18n.svelte";
  import Icon from "./Icon.svelte";
  import { modelMatchesLink, parseModelLink } from "./modelSearch";

  type Entry = { group: string; icon: string; label: string; hint?: string; run: () => void };
  type Vid = PlayItem & { dur_s: number | null };

  let q = $state("");
  let sel = $state(0);
  let input: HTMLInputElement | undefined = $state();
  let vids = $state<Vid[]>([]);
  let timer: ReturnType<typeof setTimeout> | null = null;

  $effect(() => {
    if (app.palette) {
      q = ""; sel = 0; vids = [];
      tick().then(() => input?.focus());
    } else if (timer) {
      clearTimeout(timer);
      timer = null;
    }
  });

  const sections = $derived<{ id: Section; label: string; icon: string }[]>([
    { id: "overview", label: t("nav.overview"), icon: "home" },
    { id: "live", label: t("nav.live"), icon: "rec" },
    { id: "viewer", label: t("nav.viewer"), icon: "eye" },
    { id: "models", label: t("nav.models"), icon: "users" },
    { id: "library", label: t("nav.library"), icon: "library" },
    { id: "render", label: t("nav.render"), icon: "render" },
    { id: "activity", label: t("nav.activity"), icon: "activity" },
    { id: "schedule", label: t("nav.schedule"), icon: "calendar" },
    { id: "stats", label: t("nav.stats"), icon: "chart" },
    { id: "system", label: t("nav.systemLog"), icon: "system" },
    { id: "settings", label: t("nav.settings"), icon: "settings" },
  ]);

  const close = () => (app.palette = false);
  const norm = (s: string) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

  const entries = $derived.by(() => {
    const e = app.engine;
    const s = norm(q.trim());
    const has = (t: string) => !s || norm(t).includes(s);
    const out: Entry[] = [];
    if (e) {
      const recording = new Map(e.active.map((a) => {
        const s = parseSession(a.name);
        return [modelKey(s.platform, s.user), a.name];
      }));
      const link = parseModelLink(q.trim());
      const models = (link
        ? e.models.filter((m) => modelMatchesLink(m, link))
        : e.models.filter((m) => s && has(m.user))).slice(0, 6);
      for (const m of models) {
        const live = recording.get(modelKey(m.platform, m.user));
        if (live) out.push({ group: t("palette.models"), icon: "eye", label: t("palette.watchLive", { user: m.user }), hint: platformName(m.platform), run: () => watchLive(live) });
        out.push({ group: t("palette.models"), icon: "user", label: m.user, hint: `${platformName(m.platform)} · ${stateLabel(m.state).toLowerCase()}`, run: () => openSheet(m.key) });
      }
    }
    for (const v of vids)
      out.push({ group: t("palette.videos"), icon: "play", label: `${v.user} · ${v.date}`, hint: `${v.duration} · ${v.size}`, run: () => openPlayer(vids, vids.indexOf(v)) });
    if (s) out.push({ group: t("palette.videos"), icon: "search", label: t("palette.searchInLibrary", { q: q.trim() }), run: () => { app.libraryQuery = q.trim(); go("library"); } });

    const cmds: Entry[] = [];
    if (e) {
      cmds.push(e.recording.enabled
        ? { group: t("palette.commands"), icon: "stop", label: t("palette.stopWatching"), run: async () => report(await post("/api/recording", { action: "stop" }).catch(() => ({ ok: false, msg: t("common.engineDown") }))) }
        : { group: t("palette.commands"), icon: "rec", label: t("palette.startWatching"), run: async () => report(await post("/api/recording", { action: "start" }).catch(() => ({ ok: false, msg: t("common.engineDown") }))) });
      if (e.recording.enabled) {
        cmds.push(e.recording.paused_until
          ? { group: t("palette.commands"), icon: "play", label: t("palette.resumeWatching"), run: async () => report(await post("/api/recording", { action: "resume" }).catch(() => ({ ok: false, msg: t("common.engineDown") }))) }
          : { group: t("palette.commands"), icon: "pause", label: t("palette.pauseWatching"), run: async () => report(await post("/api/recording", { action: "pause", minutes: 30 }).catch(() => ({ ok: false, msg: t("common.engineDown") }))) });
      }
      if (e.recording.focus?.length) cmds.push({ group: t("palette.commands"), icon: "target", label: t("palette.exitFocus"), run: async () => report(await post("/api/model", { action: "focus_clear" }).catch(() => ({ ok: false, msg: t("common.engineDown") }))) });
    }
    cmds.push({ group: t("palette.commands"), icon: "plus", label: t("palette.addModel"), run: () => { app.addRequest = true; go("live"); } });
    cmds.push({ group: t("palette.commands"), icon: "refresh", label: t("palette.recoverTemp"), run: async () => report(await post("/api/recover-temp").catch(() => ({ ok: false, msg: t("common.engineDown") }))) });
    out.push(...cmds.filter((c) => has(c.label)));
    out.push(...sections.filter((x) => has(x.label)).map((x) => ({ group: t("palette.goTo"), icon: x.icon, label: x.label, run: () => go(x.id) })));
    return out;
  });

  function onInput() {
    sel = 0;
    if (timer) clearTimeout(timer);
    const s = q.trim();
    if (s.length < 2) { vids = []; return; }
    timer = setTimeout(async () => {
      try {
        const link = parseModelLink(s);
        const params = new URLSearchParams({ limit: "4", sort: "date_desc" });
        if (link) {
          params.set("q", link.user.toLowerCase());
          params.set("platform", link.platform);
        } else {
          params.set("q", s);
        }
        const d = await get<{ items: Vid[] }>(`/library/list?${params.toString()}`);
        if (q.trim() === s) vids = d.items;
      } catch { vids = []; }
    }, 250);
  }

  function run(i: number) {
    const en = entries[i];
    if (!en) return;
    close();
    en.run();
  }

  function onKey(e: KeyboardEvent) {
    if (!app.palette || e.isComposing) return;
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.ctrlKey || e.metaKey || e.altKey) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(entries.length - 1, sel + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(0, sel - 1); }
    else if (e.key === "Enter") { e.preventDefault(); run(sel); }
  }
</script>

<svelte:window onkeydown={onKey} />

{#if app.palette}
  <div class="scrim" role="presentation" onclick={close}></div>
  <div class="pal" role="dialog" aria-label={t("palette.searchAria")}>
    <label class="in">
      <Icon name="search" size={18} />
      <input bind:this={input} bind:value={q} oninput={onInput} placeholder={t("palette.placeholder")} aria-label={t("palette.searchAria")} />
      <kbd>Esc</kbd>
    </label>
    <div class="list">
      {#each entries as en, i (i)}
        {#if i === 0 || entries[i - 1].group !== en.group}<h5>{en.group}</h5>{/if}
        <button class="po" class:on={i === sel} onmouseenter={() => (sel = i)} onclick={() => run(i)}>
          <Icon name={en.icon} size={16} />
          <span class="ellipsis">{en.label}{#if en.hint}<small> · {en.hint}</small>{/if}</span>
          {#if i === sel}<kbd class="enter">↵</kbd>{/if}
        </button>
      {:else}
        <div class="none">{t("palette.nothing", { q })}</div>
      {/each}
    </div>
    <div class="ft"><span>{t("palette.footerPick")}</span><span>{t("palette.footerOpen")}</span><span>{t("palette.footerClose")}</span></div>
  </div>
{/if}

<style>
  .scrim { position: fixed; inset: 0; background: rgba(4, 5, 8, .6); z-index: 180; }
  .pal { position: fixed; left: 50%; top: 12%; transform: translateX(-50%); width: min(620px, 92vw); z-index: 181; background: var(--menu-bg); border: 1px solid var(--menu-border); border-radius: 12px; box-shadow: 0 24px 70px rgba(0,0,0,.6), 0 2px 8px rgba(0,0,0,.4); overflow: hidden; display: flex; flex-direction: column; max-height: 72vh; }
  .in { display: flex; align-items: center; gap: 10px; padding: 14px 16px; border-bottom: 1px solid var(--border); color: var(--faint); }
  .in input { flex: 1; background: none; border: 0; outline: 0; font-size: 16px; color: var(--text); padding: 0; }
  kbd { font: 500 11px "IBM Plex Sans", sans-serif; color: var(--muted); background: var(--hover); border: 1px solid var(--border-strong); border-bottom-width: 2px; border-radius: 4px; padding: 0 5px; }
  .list { overflow: auto; padding-bottom: 6px; }
  h5 { margin: 10px 16px 4px; font-size: 12px; color: var(--faint); font-weight: 600; }
  .po { display: flex; justify-content: flex-start; align-items: center; gap: 10px; width: calc(100% - 12px); margin: 0 6px; padding: 8px 12px; border-radius: 7px; background: transparent; border: 0; color: var(--muted); font-weight: 500; text-align: left; }
  .po:hover { background: transparent; }
  .po.on { background: var(--accent-bg); color: var(--text); }
  .po small { color: var(--faint); }
  .po.on small { color: var(--text); }
  .enter { margin-left: auto; }
  .none { padding: 18px 16px; color: var(--muted); }
  .ft { display: flex; gap: 16px; padding: 9px 14px; border-top: 1px solid var(--border); font-size: 12px; color: var(--faint); }
</style>
