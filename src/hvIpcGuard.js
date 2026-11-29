// Hunsterverse (1.5.4-hv9): the page started without Tauri's IPC bridge.
//
// `window.__TAURI_IPC__` comes from Tauri's start script, which the webview
// runs before any page script; in our release build the page is only ever
// shown by the launcher. Without it every button fails with
// "window.__TAURI_IPC__ is not a function" and the window cannot even be
// closed from its own buttons. We cover the page with a notice instead; the
// launcher itself (src-tauri/src/hv_ipc_guard.rs) reloads the page once
// after 10 s, then saves a problem report, explains in a system message and
// closes. See hunsterverse/README.md, "Launcher page without IPC (hv9)".

export const HV_IPC_NOTICE_ID = "hv-ipc-missing-notice";

/** True when this is the release build and the bridge is missing. */
export function ipcMissing(win, isProduction) {
  if (!isProduction || !win) return false;
  return typeof win.__TAURI_IPC__ !== "function";
}

/** The notice's lines (English, then Japanese). */
export function ipcNoticeLines(isWindows) {
  const close = isWindows
    ? "To close it now: Alt+F4, or Task Manager (Ctrl+Shift+Esc) > Mezeporta > End task."
    : "To close it now: close the window, or end mezeporta-bin.";
  return [
    "The launcher window could not connect to the launcher.",
    "(window.__TAURI_IPC__ is missing: the webview did not run Tauri's start script.)",
    "The launcher tries once more in a few seconds. If that fails it saves a problem report, " +
      "tells you where, and closes.",
    close,
    "ランチャー画面がランチャー本体に接続できませんでした。数秒後に再試行し、失敗した場合は問題レポートを保存して終了します。",
  ];
}

/** Covers the page with the notice (once). Returns true if it was added. */
export function showIpcNotice(doc, isWindows) {
  if (!doc?.body || doc.getElementById(HV_IPC_NOTICE_ID)) return false;
  const box = doc.createElement("div");
  box.id = HV_IPC_NOTICE_ID;
  box.setAttribute("role", "alert");
  box.style.cssText =
    "position:fixed;inset:0;z-index:2147483647;display:flex;flex-direction:column;" +
    "justify-content:center;gap:12px;padding:32px;background:rgba(10,10,14,0.94);" +
    "color:#f3e9d2;font:16px/1.5 sans-serif;text-align:center;";
  for (const [i, line] of ipcNoticeLines(isWindows).entries()) {
    const p = doc.createElement("p");
    p.textContent = line;
    p.style.margin = "0";
    if (i === 0) p.style.cssText = "margin:0;font-size:20px;font-weight:bold;color:#ff8a7a;";
    if (i === 1) p.style.cssText = "margin:0;font:13px monospace;opacity:0.8;";
    box.appendChild(p);
  }
  doc.body.appendChild(box);
  return true;
}
