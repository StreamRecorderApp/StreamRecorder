<script lang="ts">
  import { onMount } from "svelte";
  import { confirmDialog, openPlayer, toast, type PlayItem } from "../store.svelte";
  import { get, post, url } from "../api";
  import Icon from "../Icon.svelte";

  type LibItem = Required<PlayItem>;
  let items = $state<LibItem[]>([]);
  let total = $state(0);
  let totalSize = $state("");
  let matched = $state(0);
  let limit = $state(60);
  let query = $state("");
  let loading = $state(true);
  let timer: ReturnType<typeof setTimeout> | null = null;

  async function load() {
    loading = true;
    try {
      const d = await get<{ items: LibItem[]; total: number; total_size: string; matched: number }>(
        `/library/list?limit=${limit}&q=${encodeURIComponent(query.trim())}`,
      );
      items = d.items;
      total = d.total;
      totalSize = d.total_size;
      matched = d.matched;
    } catch {
      toast("No se pudo cargar la biblioteca.", "warn");
    }
    loading = false;
  }

  function onQuery() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => { limit = 60; load(); }, 300);
  }

  async function action(it: LibItem, a: "play" | "folder" | "delete") {
    if (a === "delete" && !(await confirmDialog("¿Borrar este vídeo?", it.name, { ok: "Borrar", danger: true }))) return;
    const res = await post("/library/action", { p: it.p, action: a });
    if (!res.ok) toast(res.msg || "No se pudo.", "warn");
    else if (a === "delete") { toast("Vídeo borrado."); load(); }
  }

  onMount(load);
</script>

<header class="head">
  <div>
    <h1>Biblioteca</h1>
    <div class="muted small">{total} vídeos · {totalSize}</div>
  </div>
  <div class="row">
    <div class="search"><Icon name="search" size={16} /><input type="search" placeholder="Filtrar por modelo…" bind:value={query} oninput={onQuery} /></div>
    <button onclick={load} title="Actualizar"><Icon name="refresh" size={16} /></button>
  </div>
</header>

{#if loading && !items.length}
  <div class="empty">Cargando…</div>
{:else if !items.length}
  <div class="empty card">No hay vídeos{query ? " que coincidan" : ""}.</div>
{:else}
  <div class="grid">
    {#each items as it, i (it.p)}
      <article class="item card">
        <button class="thumb" onclick={() => openPlayer(items, i, load)} title="Reproducir">
          <img loading="lazy" src={url(`/library/thumb?p=${encodeURIComponent(it.p)}`)} alt="" />
          <span class="play"><Icon name="play" size={30} /></span>
          <span class="dur">{it.duration}</span>
        </button>
        <div class="info">
          <div class="ellipsis name" title={it.name}>{it.user}</div>
          <div class="muted small ellipsis">{it.platform} · {it.date} · {it.size}</div>
        </div>
        <div class="acts">
          <button class="ghost" title="Mostrar en la carpeta" onclick={() => action(it, "folder")}><Icon name="folder" size={16} /></button>
          <button class="ghost" title="Abrir en el reproductor de Windows" onclick={() => action(it, "play")}><Icon name="external" size={16} /></button>
          <button class="ghost danger-hover" title="Borrar" onclick={() => action(it, "delete")}><Icon name="trash" size={16} /></button>
        </div>
      </article>
    {/each}
  </div>
  {#if items.length < matched}
    <div class="more"><button onclick={() => { limit += 60; load(); }}>Mostrar más ({matched - items.length} restantes)</button></div>
  {/if}
{/if}

<style>
  .head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
  .small { font-size: .8rem; }
  .search { display: flex; align-items: center; gap: 6px; color: var(--muted); }
  .search input { width: 230px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 14px; }
  .item { padding: 0; overflow: hidden; display: flex; flex-direction: column; }
  .thumb { all: unset; cursor: pointer; aspect-ratio: 16/9; background: #07090d; position: relative; display: block; }
  .thumb img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .play { position: absolute; inset: 0; display: grid; place-items: center; color: #fff; opacity: 0; transition: opacity .15s; background: rgba(0,0,0,.25); }
  .thumb:hover .play { opacity: 1; }
  .dur { position: absolute; right: 6px; bottom: 6px; font-size: .72rem; font-weight: 700; background: rgba(0,0,0,.75); padding: 2px 6px; border-radius: 5px; }
  .info { padding: 9px 12px 2px; min-width: 0; }
  .name { font-weight: 650; }
  .acts { display: flex; justify-content: flex-end; padding: 2px 6px 6px; }
  .more { display: flex; justify-content: center; margin-top: 16px; }
</style>
