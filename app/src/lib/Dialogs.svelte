<script lang="ts">
  import { tick } from "svelte";
  import { app, go, openSheet } from "./store.svelte";
  import { t } from "./i18n.svelte";
  import Icon from "./Icon.svelte";
  import UpdateDialog from "./UpdateDialog.svelte";
  import { ui } from "./theme.svelte";

  let cancelBtn: HTMLButtonElement | undefined = $state();
  let okBtn: HTMLButtonElement | undefined = $state();

  function openToast(target?: string | null) {
    if (!target) return;
    if (target.startsWith("model:")) openSheet(target.slice(6));
    else if (target.startsWith("view:")) go(target.slice(5) as Parameters<typeof go>[0]);
  }

  function answer(v: boolean) {
    const c = app.confirm;
    app.confirm = null;
    c?.resolve(v);
  }

  // Al abrir, el foco va a Cancelar en acciones peligrosas para que un Enter accidental no borre.
  $effect(() => {
    if (!app.confirm) return;
    const danger = !!app.confirm.danger;
    tick().then(() => (danger ? cancelBtn : okBtn)?.focus());
  });

  function onKey(e: KeyboardEvent) {
    if (!app.confirm || e.isComposing) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); answer(false); return; }
    if (e.key !== "Enter") return;
    const target = e.target as HTMLElement | null;
    const tag = target?.tagName;
    // Con un botón enfocado, Enter hace clic en ese botón (no en el de confirmar).
    if (tag === "BUTTON") {
      if (target === okBtn) { e.preventDefault(); answer(true); }
      return;
    }
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || tag === "A") return;
    // En diálogos peligrosos solo confirma el botón de confirmar enfocado explícitamente.
    if (app.confirm.danger) return;
    e.preventDefault();
    answer(true);
  }
</script>

<svelte:window onkeydown={onKey} />

{#if app.confirm}
  <div class="overlay" role="presentation" onclick={(e) => e.target === e.currentTarget && answer(false)}>
    <div class="dialog card" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <h2 id="confirm-title">{app.confirm.title}</h2>
      <p class="muted">{app.confirm.text}</p>
      <div class="actions">
        <button type="button" bind:this={cancelBtn} onclick={() => answer(false)}>{t("common.cancel")}</button>
        <button type="button" bind:this={okBtn} class={app.confirm.danger ? "danger" : "primary"} onclick={() => answer(true)}>{app.confirm.ok}</button>
      </div>
    </div>
  </div>
{/if}

<UpdateDialog />

<div class="toasts corner-{ui.corner}">
  {#each app.toasts as t (t.id)}
    <button type="button" class="toast {t.kind}" class:clickable={!!t.target} onclick={() => openToast(t.target)}>
      <Icon name={t.kind === "ok" ? "check" : "alert"} size={16} />
      <span class="toast-text">{t.text}</span>
    </button>
  {/each}
</div>

<style>
  .overlay { position: fixed; inset: 0; background: rgba(4, 6, 10, .7); display: grid; place-items: center; z-index: 200; }
  .dialog { width: min(460px, 92vw); box-shadow: 0 20px 60px rgba(0,0,0,.5); }
  .dialog p { line-height: 1.5; margin: 0 0 18px; }
  .actions { display: flex; justify-content: flex-end; gap: 8px; }
  .toasts { position: fixed; display: flex; flex-direction: column; gap: 8px; z-index: 300; width: min(420px, calc(100vw - 28px)); }
  .toasts.corner-br { right: 14px; bottom: 36px; }
  .toasts.corner-bl { left: 14px; bottom: 36px; }
  .toasts.corner-tr { right: 14px; top: 54px; }
  .toasts.corner-tl { left: 14px; top: 54px; }
  .toast { display: flex; gap: 10px; align-items: flex-start; padding: 10px 14px; border-radius: 10px; background: var(--panel-2); border: 1px solid var(--border); box-shadow: 0 10px 30px rgba(0,0,0,.45); line-height: 1.4; animation: slide .18s ease-out; text-align: left; color: var(--text); font: inherit; max-width: 100%; }
  .toast.clickable { cursor: pointer; }
  .toast.clickable:hover { border-color: var(--accent); }
  .toast-text { min-width: 0; overflow-wrap: anywhere; word-break: break-word; white-space: pre-wrap; }
  .toast.ok { border-color: rgba(34,197,94,.45); }
  .toast.ok :global(svg) { color: var(--green); flex-shrink: 0; margin-top: 2px; }
  .toast.warn, .toast.error { border-color: rgba(245,158,11,.5); }
  .toast.warn :global(svg), .toast.error :global(svg) { color: var(--amber); flex-shrink: 0; margin-top: 2px; }
  @keyframes slide { from { transform: translateY(8px); opacity: 0; } }
</style>
