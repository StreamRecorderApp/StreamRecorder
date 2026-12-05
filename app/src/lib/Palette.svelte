<script lang="ts">
  // Buscador (Ctrl K): modelos, vídeos, apartados y órdenes desde cualquier pantalla.
  import { tick } from "svelte";
  import { app, go, openPlayer, openSheet, parseSession, report, watchLive, type PlayItem, type Section } from "./store.svelte";
  import { get, post } from "./api";
  import { platformName } from "./format";
  import Icon from "./Icon.svelte";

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
    }
  });

  const sections: { id: Section; label: string; icon: string }[] = [
    { id: "live", label: "Directo", icon: "rec" },
    { id: "library", label: "Biblioteca", icon: "library" },
    { id: "render", label: "Renderizado", icon: "render" },
    { id: "stats", label: "Estadísticas", icon: "chart" },
    { id: "system", label: "Sistema y registro", icon: "system" },
    { id: "settings", label: "Ajustes", icon: "settings" },
  ];

  const close = () => (app.palette = false);
  const norm = (s: string) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

  const entries = $derived.by(() => {
    const e = app.engine;
    const s = norm(q.trim());
    const has = (t: string) => !s || norm(t).includes(s);
    const out: Entry[] = [];
    if (e) {
      const recording = new Map(e.active.map((a) => [parseSession(a.name).user.toLowerCase(), a.name]));
      const models = e.models.filter((m) => s && has(m.user)).slice(0, 6);
      for (const m of models) {
        const live = recording.get(m.user.toLowerCase());
        if (live) out.push({ group: "Modelos", icon: "eye", label: `Ver en directo a ${m.user}`, hint: platformName(m.platform), run: () => watchLive(live) });
        out.push({ group: "Modelos", icon: "user", label: m.user, hint: `${platformName(m.platform)} · ${m.state.toLowerCase()}`, run: () => openSheet(m.key) });
      }
    }
    for (const v of vids)
      out.push({ group: "Vídeos", icon: "play", label: `${v.user} · ${v.date}`, hint: `${v.duration} · ${v.size}`, run: () => openPlayer(vids, vids.indexOf(v)) });
    if (s) out.push({ group: "Vídeos", icon: "search", label: `Buscar «${q.trim()}» en la Biblioteca`, run: () => { app.libraryQuery = q.trim(); go("library"); } });

    const cmds: Entry[] = [];
    if (e) {
      cmds.push(e.recording.enabled
        ? { group: "Órdenes", icon: "stop", label: "Detener la vigilancia", run: async () => report(await post("/api/recording", { action: "stop" })) }
        : { group: "Órdenes", icon: "rec", label: "Iniciar la vigilancia", run: async () => report(await post("/api/recording", { action: "start" })) });
      if (e.recording.focus?.length) cmds.push({ group: "Órdenes", icon: "target", label: "Salir del modo solo (vigilar a todas)", run: async () => report(await post("/api/model", { action: "focus_clear" })) });
    }
    cmds.push({ group: "Órdenes", icon: "plus", label: "Añadir modelo", run: () => { app.addRequest = true; go("live"); } });
    cmds.push({ group: "Órdenes", icon: "refresh", label: "Buscar temporales sin renderizar", run: async () => report(await post("/api/recover-temp")) });
    out.push(...cmds.filter((c) => has(c.label)));
    out.push(...sections.filter((x) => has(x.label)).map((x) => ({ group: "Ir a", icon: x.icon, label: x.label, run: () => go(x.id) })));
    return out;
  });

  function onInput() {
    sel = 0;
    if (timer) clearTimeout(timer);
    const s = q.trim();
    if (s.length < 2) { vids = []; return; }
    timer = setTimeout(async () => {
      try {
        const d = await get<{ items: Vid[] }>(`/library/list?q=${encodeURIComponent(s)}&limit=4&sort=date_desc`);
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
    if (!app.palette) return;
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(entries.length - 1, sel + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(0, sel - 1); }
    else if (e.key === "Enter") { e.preventDefault(); run(sel); }
  }
</script>

<svelte:window onkeydown={onKey} />

{#if app.palette}
  <div class="scrim" role="presentation" onclick={close}></div>
  <div class="pal" role="dialog" aria-label="Buscar">
    <label class="in">
      <Icon name="search" size={18} />
      <input bind:this={input} bind:value={q} oninput={onInput} placeholder="Busca una modelo, un vídeo o una orden" aria-label="Buscar" />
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
        <div class="none">Nada coincide con «{q}».</div>
      {/each}
    </div>
    <div class="ft"><span>↑↓ elegir</span><span>↵ abrir</span><span>Esc cerrar</span></div>
  </div>
{/if}

<style>
  .scrim { position: fixed; inset: 0; background: rgba(4, 5, 8, .6); z-index: 180; }
  .pal { position: fixed; left: 50%; top: 12%; transform: translateX(-50%); width: min(620px, 92vw); z-index: 181; background: #191c22; border: 1px solid #30363f; border-radius: 12px; box-shadow: 0 24px 70px rgba(0,0,0,.6), 0 2px 8px rgba(0,0,0,.4); overflow: hidden; display: flex; flex-direction: column; max-height: 72vh; }
  .in { display: flex; align-items: center; gap: 10px; padding: 14px 16px; border-bottom: 1px solid var(--border); color: var(--faint); }
  .in input { flex: 1; background: none; border: 0; outline: 0; font-size: 16px; color: var(--text); padding: 0; }
  kbd { font: 500 11px "IBM Plex Sans", sans-serif; color: var(--muted); background: var(--hover); border: 1px solid #323844; border-bottom-width: 2px; border-radius: 4px; padding: 0 5px; }
  .list { overflow: auto; padding-bottom: 6px; }
  h5 { margin: 10px 16px 4px; font-size: 12px; color: var(--faint); font-weight: 600; }
  .po { display: flex; justify-content: flex-start; align-items: center; gap: 10px; width: calc(100% - 12px); margin: 0 6px; padding: 8px 12px; border-radius: 7px; background: transparent; border: 0; color: var(--muted); font-weight: 500; text-align: left; }
  .po:hover { background: transparent; }
  .po.on { background: var(--accent-bg); color: var(--text); }
  .po small { color: var(--faint); }
  .po.on small { color: #c3ccea; }
  .enter { margin-left: auto; }
  .none { padding: 18px 16px; color: var(--muted); }
  .ft { display: flex; gap: 16px; padding: 9px 14px; border-top: 1px solid var(--border); font-size: 12px; color: var(--faint); }
</style>
