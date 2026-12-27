<script lang="ts">
  import { onMount, tick } from "svelte";
  import { app, openSheet, parseSession } from "../store.svelte";
  import { url } from "../api";
  import { age, ageLevel, platformName } from "../format";
  import { t } from "../i18n.svelte";
  import Icon from "../Icon.svelte";
  import LiveViewer from "../LiveViewer.svelte";
  import { modelMatchesLink, parseModelLink } from "../modelSearch";

  const e = $derived(app.engine!);
  let viewer: LiveViewer | undefined = $state();
  let watching = $state<string[]>([]);
  let q = $state("");

  const available = $derived.by(() => {
    const link = parseModelLink(q);
    return e.active
      .map((r) => ({ r, s: parseSession(r.name) }))
      .filter(({ s }) => link
        ? modelMatchesLink(s, link)
        : (!q.trim() || s.user.toLowerCase().includes(q.trim().toLowerCase())));
  });

  const initials = (u: string) => u.replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?";
  const hue = (u: string) => [...u].reduce((a, c) => a + c.charCodeAt(0) * 7, 0) % 360;
  const mbStr = (v: number) => (v >= 1024 ? `${(v / 1024).toFixed(2)} GB` : `${v.toFixed(0)} MB`);

  function add(name: string) {
    viewer?.add(name);
  }

  onMount(async () => {
    await tick();
    if (app.watchRequest) { const n = app.watchRequest; app.watchRequest = null; add(n); }
  });
  $effect(() => {
    if (app.watchRequest && viewer) { const n = app.watchRequest; app.watchRequest = null; add(n); }
  });
</script>

<div class="page vpage">
  <div class="ph">
    <h1>{t("viewer.title")}</h1>
    <span class="sub">{t("viewer.sub")}</span>
  </div>

  <div class="vwrap">
    <div class="vstage">
      <LiveViewer bind:this={viewer} bind:watching />
      {#if watching.length === 0}
        <div class="vempty">
          <span class="veicon"><Icon name="eye" size={26} /></span>
          <h2>{t("viewer.emptyTitle")}</h2>
          <p>{t("viewer.emptyText")}</p>
        </div>
      {/if}
    </div>

    <aside class="pool" aria-label={t("viewer.liveNow")}>
      <div class="pool-head">
        <h2>{t("viewer.liveNow")} <span class="c">{e.active.length}</span></h2>
        <label class="search"><Icon name="search" size={14} /><input type="search" placeholder={t("viewer.searchPlaceholder")} bind:value={q} /></label>
      </div>
      <div class="pool-list">
        {#each available as { r, s } (r.name)}
          <article class="pcard" class:in={watching.includes(r.name)}>
            <button class="pthumb" type="button" onclick={() => s.platform && openSheet(`${s.platform}::${s.user}`)} title={t("player.profileTitle", { user: s.user })}>
              {#if r.thumb}<img src={url(r.thumb)} alt="" />{:else}<span class="av" style:--h={hue(s.user)}>{initials(s.user)}</span>{/if}
            </button>
            <div class="pinfo">
              <div class="row">
                <button class="link ellipsis nm" type="button" onclick={() => s.platform && openSheet(`${s.platform}::${s.user}`)}>{s.user}</button>
                {#if s.platform}<span class="plat-tag {s.platform.toLowerCase()}">{platformName(s.platform)}</span>{/if}
              </div>
              <small class="num">{r.media} · {mbStr(r.mb)} · <span class="age {ageLevel(r.age)}">{age(r.age)}</span></small>
            </div>
            <button class="sm" class:primary={!watching.includes(r.name)} type="button" disabled={watching.includes(r.name)} onclick={() => add(r.name)}>
              <Icon name={watching.includes(r.name) ? "check" : "eye"} size={13} />
              {watching.includes(r.name) ? t("viewer.inViewer") : t("live.watch")}
            </button>
          </article>
        {:else}
          <div class="empty small">{e.active.length && q.trim() ? t("models.noMatch") : t("live.noneNow")}</div>
        {/each}
      </div>
    </aside>
  </div>
</div>

<style>
  .vpage { height: 100%; display: flex; flex-direction: column; overflow: hidden; padding-bottom: 14px; }
  .vwrap { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 310px; gap: 14px; }
  .vstage { position: relative; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
  .vstage :global(.viewer) { height: 100%; }
  .vempty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; gap: 6px; border: 1px dashed var(--border); border-radius: 8px; background: var(--panel); padding: 24px; }
  .veicon { width: 52px; height: 52px; border-radius: 14px; background: var(--accent-soft); color: var(--accent); display: grid; place-items: center; margin-bottom: 4px; }
  .vempty h2 { margin: 0; font-size: 15px; }
  .vempty p { margin: 0; color: var(--muted); font-size: 12.5px; max-width: 40ch; }
  .pool { min-height: 0; display: flex; flex-direction: column; gap: 8px; }
  .pool-head { flex: none; display: flex; flex-direction: column; gap: 7px; }
  .pool-head h2 { margin: 0; font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--faint); display: flex; gap: 6px; align-items: center; font-weight: 600; }
  .pool-head h2 .c { color: var(--faint); font-variant-numeric: tabular-nums; }
  .pool-head .search { width: 100%; }
  .pool-head .search input { width: 100%; }
  .pool-list { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 2px; }
  .pcard { display: flex; align-items: center; gap: 8px; padding: 6px 7px; border-radius: 8px; background: var(--panel); border: 1px solid var(--border); min-width: 0; }
  .pcard.in { border-color: var(--accent-line); }
  .pthumb { all: unset; width: 58px; height: 34px; border-radius: 5px; overflow: hidden; background: var(--thumb-bg); flex-shrink: 0; cursor: pointer; display: grid; place-items: center; }
  .pthumb img { width: 100%; height: 100%; object-fit: cover; }
  .pthumb .av { width: 100%; height: 100%; display: grid; place-items: center; font-size: 10.5px; font-weight: 700; color: hsl(var(--h) 45% 82%); background: hsl(var(--h) 28% 22%); }
  .pinfo { flex: 1; min-width: 0; }
  .pinfo .nm { font-weight: 600; font-size: 12px; }
  .pinfo small { display: block; color: var(--faint); font-size: 10.5px; margin-top: 2px; }
  .age.ok { color: var(--green); } .age.warn { color: var(--amber); } .age.bad { color: var(--danger-text); font-weight: 600; }
  .pcard button.sm { padding: 4px 7px; font-size: 11px; }
  .pool .empty { padding: 10px 2px; }
  @media (max-width: 900px) {
    .vwrap { grid-template-columns: 1fr; overflow: auto; }
    .vstage { min-height: 320px; }
    .pool { max-height: 300px; }
  }
</style>
