<script lang="ts">
  // Botón «Añadir a lista»: menú con las listas existentes y un campo para crear una nueva.
  import { get, post } from "./api";
  import { app, report, toast } from "./store.svelte";
  import { t } from "./i18n.svelte";
  import Icon from "./Icon.svelte";

  let { ps, label = "", up = false, onDone }: { ps: () => string[]; label?: string; up?: boolean; onDone?: () => void } = $props();

  type PL = { name: string; count: number };
  let open = $state(false);
  let lists = $state<PL[]>([]);
  let newName = $state("");
  let root: HTMLDivElement | undefined = $state();
  $effect(() => { app.popup = open; return () => { app.popup = false; }; });

  async function toggle() {
    open = !open;
    if (!open) return;
    newName = "";
    try { lists = (await get<{ lists: PL[] }>("/library/playlists")).lists; } catch { lists = []; }
  }

  async function addTo(name: string, create = false) {
    const items = ps();
    if (!items.length) return;
    const res = await post("/library/playlist", { action: create ? "create" : "add", name, ps: items })
      .catch(() => ({ ok: false, msg: t("common.engineDown") }));
    report(res);
    if (res.ok) { open = false; onDone?.(); }
  }

  function createNew(e: SubmitEvent) {
    e.preventDefault();
    if (!newName.trim()) { toast(t("playlist.nameRequired"), "warn"); return; }
    addTo(newName.trim(), true);
  }

  function outside(e: MouseEvent) {
    if (open && root && !root.contains(e.target as Node)) open = false;
  }
</script>

<svelte:window onmousedown={outside} />

<div class="plm" bind:this={root}>
  <button class="ghost" class:on={open} title={t("playlist.addTitle")} onclick={toggle}><Icon name="playlist-add" size={16} />{label}</button>
  {#if open}
    <div class="menu card" class:up>
      <div class="muted small hdr">{t("playlist.addHint")}</div>
      {#each lists as l (l.name)}
        <button class="item" onclick={() => addTo(l.name)}><Icon name="playlist" size={15} /><span class="ellipsis grow">{l.name}</span><span class="faint small">{l.count}</span></button>
      {:else}
        <div class="faint small empty">{t("playlist.empty")}</div>
      {/each}
      <form class="new" onsubmit={createNew}>
        <!-- svelte-ignore a11y_autofocus -->
        <input type="text" placeholder={t("playlist.newPlaceholder")} maxlength="60" bind:value={newName} autofocus />
        <button class="primary" type="submit" disabled={!newName.trim()}>{t("common.create")}</button>
      </form>
    </div>
  {/if}
</div>

<style>
  .plm { position: relative; display: inline-flex; }
  .on { color: var(--blue) !important; }
  .menu { position: absolute; right: 0; top: calc(100% + 6px); z-index: 50; width: 260px; padding: 6px; display: flex; flex-direction: column; gap: 2px; box-shadow: 0 10px 30px rgba(0,0,0,.5); }
  .menu.up { top: auto; bottom: calc(100% + 6px); }
  .hdr { padding: 4px 6px; }
  .item { display: flex; align-items: center; gap: 8px; background: transparent; border: 0; text-align: left; padding: 7px 8px; border-radius: 7px; min-width: 0; }
  .item:hover { background: rgba(255,255,255,.06); }
  .empty { padding: 4px 8px 8px; }
  .small { font-size: .8rem; }
  .new { display: flex; gap: 6px; padding: 6px 2px 2px; border-top: 1px solid var(--border); margin-top: 4px; }
  .new input { flex: 1; min-width: 0; }
</style>
