<script lang="ts">
  import { onMount } from "svelte";
  import { get } from "../api";

  type Line = { t: string; level: "info" | "warn" | "error"; text: string };
  let lines = $state<Line[]>([]);
  let onlyIssues = $state(localStorage.getItem("sr_log_only") === "1");
  $effect(() => localStorage.setItem("sr_log_only", onlyIssues ? "1" : "0"));
  const shown = $derived(onlyIssues ? lines.filter((l) => l.level !== "info") : lines);

  async function load() {
    try {
      lines = (await get<{ lines: Line[] }>("/api/log?limit=500")).lines;
    } catch {}
  }

  onMount(() => {
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  });
</script>

<header class="head">
  <h1>Registro</h1>
  <label class="row"><input type="checkbox" bind:checked={onlyIssues} />Solo avisos y errores</label>
</header>

<div class="log card mono">
  {#each shown as l, i (i)}
    <div class="line {l.level}"><span class="t">{l.t}</span>{l.text}</div>
  {:else}
    <div class="empty">Sin mensajes.</div>
  {/each}
</div>

<style>
  .head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
  .log { font-size: .8rem; padding: 10px 14px; max-height: calc(100vh - 130px); overflow: auto; background: #0c0f14; }
  .line { white-space: pre-wrap; word-break: break-word; padding: 2px 0; color: #c3cad6; }
  .line.warn { color: #fcd34d; }
  .line.error { color: #fca5a5; }
  .t { color: var(--faint); margin-right: 12px; }
</style>
