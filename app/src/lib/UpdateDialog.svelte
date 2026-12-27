<script lang="ts">
  // Ventana con las notas del parche antes de actualizar. Se abre al detectar una
  // versión nueva y al pulsar «Actualizar» en Sistema; se puede cerrar sin instalar.
  import { updates, closeUpdateDialog, installUpdate } from "./updates.svelte";
  import { i18n, t } from "./i18n.svelte";
  import { pickLocalizedNotes, renderMarkdown } from "./markdown";
  import Icon from "./Icon.svelte";

  const open = $derived(!!updates.available && updates.dialog);
  const notes = $derived(pickLocalizedNotes(updates.available?.notes ?? "", i18n.lang));
  const notesHtml = $derived(renderMarkdown(notes));

  function onKey(e: KeyboardEvent) {
    if (!open || updates.installing) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeUpdateDialog();
    }
  }
  function onBackdrop(e: MouseEvent) {
    if (e.target !== e.currentTarget || updates.installing) return;
    closeUpdateDialog();
  }
</script>

<svelte:window onkeydown={onKey} />

{#if open && updates.available}
  <div class="overlay" role="presentation" onclick={onBackdrop}>
    <div class="upd card" role="dialog" aria-modal="true" aria-labelledby="upd-title">
      <div class="dhead">
        <div class="dicon"><Icon name="download" size={17} /></div>
        <div class="dtitle">
          <h2 id="upd-title">
            {t("upd.dialogTitle")}
            <span class="ver">v{updates.available.version}</span>
          </h2>
          <div class="sub">{t("upd.dialogSubtitle", { current: updates.current || "—" })}</div>
        </div>
        {#if !updates.installing}
          <button class="x" onclick={closeUpdateDialog} title={t("upd.close")} aria-label={t("upd.close")}>
            <Icon name="close" size={16} />
          </button>
        {/if}
      </div>

      <div class="dbody">
        {#if updates.installing}
          <div class="prog">
            <div class="pstatus">
              {updates.progress < 0 ? t("upd.downloading") : t("upd.downloadingPct", { pct: updates.progress })}
            </div>
            <div class="bar"><i style="width: {updates.progress < 0 ? 15 : updates.progress}%"></i></div>
          </div>
        {:else if notesHtml}
          <div class="md">{@html notesHtml}</div>
        {:else}
          <p class="muted">{t("upd.noNotes")}</p>
        {/if}
      </div>

      {#if updates.error}
        <div class="derr" role="alert">{updates.error}</div>
      {/if}

      <div class="dfoot">
        {#if updates.installing}
          <span class="note">{t("upd.installingNote")}</span>
        {:else}
          <span class="note">{t("upd.restartAfterInstall")}</span>
          <button onclick={closeUpdateDialog}>{t("upd.later")}</button>
          <button class="primary" onclick={installUpdate}>
            <Icon name="download" size={14} />{t("upd.updateNow")}
          </button>
        {/if}
      </div>
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; background: rgba(4, 6, 10, .72); display: grid; place-items: center; z-index: 210; padding: 24px; }
  .upd { width: min(560px, 94vw); max-height: min(82vh, 620px); padding: 0; display: flex; flex-direction: column; overflow: hidden; background: var(--panel); border: 1px solid var(--menu-border); border-radius: 14px; box-shadow: 0 24px 70px rgba(0,0,0,.6), 0 2px 8px rgba(0,0,0,.4); }
  .dhead { display: flex; align-items: flex-start; gap: 12px; padding: 18px 18px 14px; border-bottom: 1px solid var(--line); }
  .dicon { width: 34px; height: 34px; border-radius: 9px; background: var(--accent-bg); color: var(--info-text); display: grid; place-items: center; flex-shrink: 0; }
  .dtitle { flex: 1; min-width: 0; }
  .dtitle h2 { margin: 0; font-size: 16px; font-weight: 650; }
  .ver { display: inline-block; margin-left: 8px; font-size: 12px; font-weight: 650; color: var(--info-text); background: var(--accent-bg); border: 1px solid var(--accent-line); border-radius: 99px; padding: 1px 9px; vertical-align: 2px; }
  .sub { color: var(--muted); font-size: 12.5px; margin-top: 2px; }
  .x { flex-shrink: 0; background: transparent; border: 0; color: var(--faint); padding: 4px 6px; border-radius: 7px; }
  .x:hover { background: var(--hover); color: var(--text); }
  .dbody { padding: 16px 20px 18px; overflow: auto; }
  .dbody :global(h2) { font-size: 15px; margin: 16px 0 8px; font-weight: 650; }
  .dbody :global(h2:first-child) { margin-top: 0; }
  .dbody :global(h3) { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--faint); font-weight: 650; margin: 16px 0 8px; }
  .dbody :global(h3:first-child) { margin-top: 0; }
  .dbody :global(h4) { font-size: 13.5px; margin: 14px 0 6px; font-weight: 650; }
  .dbody :global(p) { margin: 0 0 10px; color: var(--text); }
  .dbody :global(p:last-child) { margin-bottom: 0; }
  .dbody :global(ul), .dbody :global(ol) { margin: 0 0 12px; padding-left: 20px; }
  .dbody :global(ul:last-child), .dbody :global(ol:last-child) { margin-bottom: 0; }
  .dbody :global(li) { margin: 0 0 8px; color: var(--text); }
  .dbody :global(li)::marker { color: var(--accent); }
  .dbody :global(strong) { color: var(--text); font-weight: 650; }
  .dbody :global(code) { font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 5px; padding: 1px 5px; color: var(--info-text); }
  .dbody :global(pre) { background: var(--panel-2); border: 1px solid var(--border); border-radius: 8px; padding: 10px; overflow: auto; }
  .dbody :global(pre code) { background: none; border: 0; padding: 0; }
  .dbody :global(a) { color: var(--accent); }
  .dbody :global(a.issue) { display: inline-block; font-size: 11.5px; color: var(--accent); border: 1px solid var(--accent-line); border-radius: 99px; padding: 0 7px; text-decoration: none; }
  .dbody .muted { margin: 0; }
  .prog { margin-top: 4px; }
  .pstatus { color: var(--muted); font-size: 13px; margin-bottom: 8px; font-variant-numeric: tabular-nums; }
  .bar { height: 7px; border-radius: 9px; background: var(--bar-bg); overflow: hidden; }
  .bar > i { display: block; height: 100%; background: var(--accent); border-radius: 9px; transition: width .35s ease; }
  .derr { padding: 0 20px 12px; color: var(--amber); font-size: 12.5px; overflow-wrap: anywhere; }
  .dfoot { display: flex; align-items: center; gap: 10px; padding: 13px 18px; border-top: 1px solid var(--line); background: rgba(9, 10, 13, .35); }
  .dfoot .note { color: var(--faint); font-size: 12px; margin-right: auto; min-width: 0; }
</style>
