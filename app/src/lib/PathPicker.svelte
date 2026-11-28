<script lang="ts">
  // A folder (or folder-or-file) picker that works in the desktop app and in a
  // browser alike: the engine lists folders (browse_folders), the user clicks
  // through them or types a path. Reads names only; nothing is written.
  import { onMount } from "svelte";
  import type { EngineClient } from "./engine";
  import ErrorBox from "./ErrorBox.svelte";
  import type { FolderListing } from "./types";

  interface Props {
    engine: EngineClient;
    title: string;
    mode: "folder" | "file-or-folder";
    start?: string | null;
    /** For file-or-folder: which files to list, for example ".zip". */
    suffix?: string;
    confirmLabel?: string;
    /** For a folder that is to be made: its name, put under the folder being shown. */
    newFolderName?: string | null;
    onPick: (path: string) => void;
    onCancel: () => void;
  }

  let {
    engine,
    title,
    mode,
    start = null,
    suffix = ".zip",
    confirmLabel = "Use this folder",
    newFolderName = null,
    onPick,
    onCancel,
  }: Props = $props();

  let listing = $state<FolderListing | null>(null);
  let typed = $state("");
  let error = $state<unknown>(null);
  let chosenFile = $state<string | null>(null);

  const separator = (path: string) => (path.includes("\\") ? "\\" : "/");
  const join = (base: string, name: string) =>
    base.endsWith("\\") || base.endsWith("/") ? base + name : base + separator(base) + name;

  async function open(path: string): Promise<boolean> {
    error = null;
    chosenFile = null;
    try {
      listing = await engine.call<FolderListing>("browse_folders", {
        path,
        file_suffix: mode === "file-or-folder" ? suffix : "",
      });
      typed = newFolderName && listing.path ? join(listing.path, newFolderName) : listing.path;
      return true;
    } catch (e) {
      error = e;
      return false;
    }
  }

  const parentOf = (path: string) => path.replace(/[\\/][^\\/]*[\\/]?$/, "");

  onMount(() => {
    void (async () => {
      const first = start ?? "";
      if (await open(first)) return;
      // A folder still to be made (the suggested work copy): show where it would go.
      let parent = first;
      for (let up = 0; up < 4; up++) {
        const next = parentOf(parent);
        if (!next || next === parent) return;
        parent = next;
        if (await open(parent)) {
          typed = first;
          return;
        }
      }
    })();
  });

  function choose() {
    const path = chosenFile && listing ? join(listing.path, chosenFile) : typed.trim();
    if (path) onPick(path);
  }
</script>

<div class="backdrop" role="presentation" onclick={onCancel}></div>
<div class="dialog" role="dialog" aria-modal="true" aria-label={title}>
  <h3>{title}</h3>
  <form
    class="typed"
    onsubmit={(event) => {
      event.preventDefault();
      void open(typed);
    }}
  >
    <input bind:value={typed} aria-label="Folder path" placeholder="Type a path or pick below" />
    <button type="submit">Go</button>
  </form>
  {#if error}<ErrorBox {error} />{/if}
  {#if listing}
    <ul class="entries">
      {#if listing.path}
        <li>
          <button class="entry up" onclick={() => open(listing?.parent ?? "")}>
            Up one level
          </button>
        </li>
      {/if}
      {#each listing.folders as name (name)}
        <li>
          <button
            class="entry"
            onclick={() => open(listing && listing.path ? join(listing.path, name) : name)}
          >
            <span class="icon folder" aria-hidden="true"></span>{name}
          </button>
        </li>
      {/each}
      {#each listing.files as name (name)}
        <li>
          <button
            class="entry file"
            class:selected={chosenFile === name}
            onclick={() => (chosenFile = chosenFile === name ? null : name)}
          >
            <span class="icon" aria-hidden="true">zip</span>{name}
          </button>
        </li>
      {/each}
      {#if listing.folders.length === 0 && listing.files.length === 0}
        <li class="empty">Nothing here.</li>
      {/if}
    </ul>
    {#if newFolderName}
      <p class="hint">The copy goes into the folder in the box above; it is made if it does not exist.</p>
    {/if}
    {#if listing.is_game_folder}
      <p class="hint ok">This folder holds San Andreas.</p>
    {/if}
  {/if}
  <div class="actions">
    <button class="primary" disabled={!typed.trim() && !chosenFile} onclick={choose}>
      {chosenFile ? "Use this file" : confirmLabel}
    </button>
    <button onclick={onCancel}>Cancel</button>
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 20;
    background: rgb(0 0 0 / 0.5);
  }
  .dialog {
    position: fixed;
    z-index: 21;
    top: 50%;
    left: 50%;
    width: min(560px, calc(100vw - 32px));
    max-height: calc(100vh - 32px);
    transform: translate(-50%, -50%);
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 16px;
    border: 1px solid var(--line);
    border-radius: 8px;
    background: var(--panel);
  }
  h3 {
    margin: 0;
    font-size: 15px;
  }
  .typed {
    display: flex;
    gap: 8px;
  }
  .entries {
    flex: 1 1 auto;
    min-height: 120px;
    max-height: 50vh;
    margin: 0;
    padding: 0;
    overflow-y: auto;
    list-style: none;
    border: 1px solid var(--line);
    border-radius: 6px;
  }
  .entry {
    display: flex;
    gap: 8px;
    width: 100%;
    border: 0;
    border-radius: 0;
    text-align: left;
    background: transparent;
    overflow-wrap: anywhere;
  }
  .entry:hover {
    background: var(--bg);
  }
  .entry.selected {
    background: color-mix(in srgb, var(--accent) 25%, transparent);
  }
  .entry.up {
    color: var(--muted);
  }
  .icon {
    flex: none;
    width: 28px;
    font: 11px var(--mono);
    color: var(--muted);
  }
  /* A plain folder shape drawn in CSS (a tab and a body), so it reads as a folder and
     not as a check box. */
  .icon.folder {
    position: relative;
    width: 16px;
    height: 11px;
    margin: 0 12px 0 0;
    border: 1.5px solid var(--muted);
    border-radius: 2px;
  }
  .icon.folder::before {
    content: "";
    position: absolute;
    left: -1.5px;
    top: -4px;
    width: 7px;
    height: 3px;
    border: 1.5px solid var(--muted);
    border-bottom: none;
    border-radius: 2px 2px 0 0;
  }
  .empty {
    padding: 8px 12px;
    color: var(--muted);
  }
  .hint {
    margin: 0;
    font-size: 13px;
  }
  .hint.ok {
    color: var(--ok);
  }
  .actions {
    display: flex;
    gap: 8px;
  }
</style>
