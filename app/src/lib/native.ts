// The desktop shell's native pieces: folder and file dialogs (Tauri dialog plugin)
// and links that open in the system browser (opener plugin). In a plain browser none
// of this exists: the callers fall back to the in-app folder picker and to ordinary
// links.

import { isTauri } from "@tauri-apps/api/core";

export const inDesktopApp = () => isTauri();

/** Ask the user for a folder, or for a .zip file ("file-or-folder"), with the
 *  system's own dialog. Returns the chosen path, null when the user cancelled, or
 *  undefined when there is no native dialog here (use the in-app picker). */
export async function pickNative(
  mode: "folder" | "file-or-folder",
  title: string,
  start: string | null,
): Promise<string | null | undefined> {
  if (!isTauri()) return undefined;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const chosen = await open(
    mode === "folder"
      ? { directory: true, multiple: false, title, defaultPath: start ?? undefined }
      : {
          directory: false,
          multiple: false,
          title,
          defaultPath: start ?? undefined,
          filters: [{ name: "Zip archive", extensions: ["zip"] }],
        },
  );
  return typeof chosen === "string" ? chosen : null;
}

/** In the desktop app, open http(s) links in the system browser instead of inside
 *  the app window. Returns a function that removes the handler. */
export function openLinksInBrowser(): () => void {
  if (!isTauri()) return () => {};
  const handler = (event: MouseEvent) => {
    if (event.defaultPrevented || event.button !== 0) return;
    const target = event.target as Element | null;
    const anchor = target?.closest?.("a[href]") as HTMLAnchorElement | null;
    if (!anchor || !/^https?:\/\//i.test(anchor.href)) return;
    event.preventDefault();
    void import("@tauri-apps/plugin-opener").then(({ openUrl }) => openUrl(anchor.href));
  };
  document.addEventListener("click", handler, true);
  return () => document.removeEventListener("click", handler, true);
}
