<script lang="ts">
  // Menú «…» de una modelo: ficha, prioridad, aviso, modo solo, pausa y quitar.
  import { app, confirmDialog, openSheet, report } from "./store.svelte";
  import { post, type Model } from "./api";
  import { t } from "./i18n.svelte";
  import Icon from "./Icon.svelte";

  let { m, label = "" }: { m: Model; label?: string } = $props();

  let open = $state(false);
  let pos = $state({ x: 0, y: 0, up: false });
  let btn: HTMLButtonElement | undefined = $state();
  let menu: HTMLDivElement | undefined = $state();
  $effect(() => {
    if (!open) return;
    app.popup = true;
    return () => { app.popup = false; };
  });

  function toggle() {
    if (open) { open = false; return; }
    const r = btn!.getBoundingClientRect();
    const up = r.bottom + 300 > window.innerHeight;
    pos = { x: Math.max(8, r.right - 240), y: up ? window.innerHeight - r.top + 6 : r.bottom + 6, up };
    open = true;
  }

  async function act(action: string, extra: Record<string, unknown> = {}) {
    open = false;
    if (action === "remove") {
      const ok = await confirmDialog(t("modelMenu.removeTitle", { user: m.user }), t("modelMenu.removeText", { source: m.source }), { ok: t("common.remove"), danger: true });
      if (!ok) return;
    }
    report(await post("/api/model", { action, platform: m.platform, username: m.user, ...extra }));
  }

  function outside(e: MouseEvent) {
    if (open && !menu?.contains(e.target as Node) && !btn?.contains(e.target as Node)) open = false;
  }
  function onKey(e: KeyboardEvent) { if (open && e.key === "Escape") { e.stopPropagation(); open = false; } }
  const prio = $derived(m.priority ?? 1);
</script>

<svelte:window onmousedown={outside} onkeydown={onKey} onresize={() => (open = false)} />

<button class="ghost more" class:open bind:this={btn} title={t("modelMenu.more")} onclick={toggle}><Icon name="more" size={17} />{label}</button>
{#if open}
  <div class="menu" bind:this={menu} style:left="{pos.x}px" style:top={pos.up ? "auto" : `${pos.y}px`} style:bottom={pos.up ? `${pos.y}px` : "auto"}>
    <button onclick={() => { open = false; openSheet(m.key); }}><Icon name="user" size={16} />{t("modelMenu.profile")}</button>
    <div class="sep"></div>
    <div class="prio">
      <span>{t("common.priority")}</span>
      <div class="seg">
        <button class:on={prio === 0} onclick={() => act("priority", { value: 0 })}>{t("common.low")}</button>
        <button class:on={prio === 1} onclick={() => act("priority", { value: 1 })}>{t("common.normal")}</button>
        <button class:on={prio === 2} onclick={() => act("priority", { value: 2 })}>{t("common.high")}</button>
      </div>
    </div>
    <button onclick={() => act("notify")}><Icon name="bell" size={16} />{m.notify ? t("modelMenu.notifyOff") : t("modelMenu.notifyOn")}</button>
    <button onclick={() => act("focus")}><Icon name="target" size={16} />{m.focus ? t("modelMenu.focusRemove") : app.engine?.recording.focus?.length ? t("modelMenu.focusAdd") : t("modelMenu.focusOnly")}</button>
    <button onclick={() => act("pause")}><Icon name={m.paused ? "play" : "pause"} size={16} />{m.paused ? t("modelMenu.resume") : m.state === "Grabando" ? t("modelMenu.stopRecording") : t("modelMenu.pause")}</button>
    <div class="sep"></div>
    <button class="danger-item" onclick={() => act("remove")}><Icon name="trash" size={16} />{t("modelMenu.remove")}</button>
  </div>
{/if}

<style>
  .more.open { background: var(--hover); color: var(--text); }
  .menu { position: fixed; width: 240px; z-index: 170; }
  .prio { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 6px 9px; color: var(--muted); font-size: 13px; }
  .prio .seg button { padding: 3px 8px; font-size: 12.5px; }
</style>
