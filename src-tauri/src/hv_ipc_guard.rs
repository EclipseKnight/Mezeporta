// Hunsterverse (1.5.4-hv9): a launcher page without Tauri's IPC bridge.
//
// Report (2026-11-29, Windows, hv8): the launcher opened, but every action
// said `TypeError: window.__TAURI_IPC__ is not a function` (also "initStore
// failed", the problem report, the custom close button), so the player could
// not log in or even close the window.
//
// `window.__TAURI_IPC__` is defined by Tauri's initialization script, which
// wry registers with WebView2's AddScriptToExecuteOnDocumentCreated (Linux:
// a WebKitGTK user script) before it loads the page. wry 0.24 ignores the
// result of that call's completion, so when WebView2 does not register the
// script the page still loads and runs, without the bridge; the window is
// shown by main.rs's 1.2 s timer anyway (the page's own `appWindow.show()`
// needs the bridge). The last thing that script does is send `__initialized`
// to Rust (Tauri's `on_page_load`), so a page that never sends it has no
// bridge.
//
// This guard: when the main window's page has not sent `__initialized` after
// RELOAD_AFTER, reload it once (helps when it was a one-off); after GIVE_UP_AFTER
// save a problem report from Rust (no IPC needed), show a native message with
// what to do, and close the launcher when it is dismissed. The page itself
// shows a notice at once (src/hvIpcGuard.js).

use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

/// Without `__initialized` this long after the window was made: reload once.
pub const RELOAD_AFTER: Duration = Duration::from_secs(10);
/// Still without it: give up (report, message, close).
pub const GIVE_UP_AFTER: Duration = Duration::from_secs(25);
const POLL: Duration = Duration::from_millis(250);

static PAGE_LOADS: AtomicU64 = AtomicU64::new(0);
static GENERATION: AtomicU64 = AtomicU64::new(0);

/// Tauri's `on_page_load` (the page's IPC bridge sent `__initialized`).
pub fn page_loaded(label: &str, url: &str) {
    let n = PAGE_LOADS.fetch_add(1, Ordering::SeqCst) + 1;
    if n == 1 {
        log::info!("launcher page ready (window {label}, {url})");
    } else {
        log::debug!("launcher page loaded again (window {label}, {url})");
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Step {
    /// The page has its bridge, or the window is gone: stop watching.
    Done,
    Wait,
    Reload,
    GiveUp,
}

/// What to do now, `elapsed` after the window was made.
pub fn step(elapsed: Duration, loaded: bool, reloaded: bool, current: bool) -> Step {
    if loaded || !current {
        Step::Done
    } else if elapsed >= GIVE_UP_AFTER {
        Step::GiveUp
    } else if elapsed >= RELOAD_AFTER && !reloaded {
        Step::Reload
    } else {
        Step::Wait
    }
}

/// Starts watching a newly made main window's page (in a thread). `reload`
/// and `give_up` are called from that thread; `alive` says whether the
/// window still exists (the launcher may have closed it meanwhile, e.g. to
/// start the game).
pub fn watch<A, R, G>(alive: A, reload: R, give_up: G)
where
    A: Fn() -> bool + Send + 'static,
    R: FnOnce() + Send + 'static,
    G: FnOnce() + Send + 'static,
{
    let generation = GENERATION.fetch_add(1, Ordering::SeqCst) + 1;
    let loads_at_start = PAGE_LOADS.load(Ordering::SeqCst);
    std::thread::spawn(move || {
        let start = std::time::Instant::now();
        let mut reload = Some(reload);
        let mut give_up = Some(give_up);
        loop {
            let loaded = PAGE_LOADS.load(Ordering::SeqCst) > loads_at_start;
            let current = GENERATION.load(Ordering::SeqCst) == generation && alive();
            match step(start.elapsed(), loaded, reload.is_none(), current) {
                Step::Done => return,
                Step::Wait => {}
                Step::Reload => {
                    log::warn!(
                        "the launcher page has no IPC bridge after {} s (window.__TAURI_IPC__ missing: \
                         the webview did not run Tauri's start script); reloading it once",
                        RELOAD_AFTER.as_secs()
                    );
                    if let Some(f) = reload.take() {
                        f();
                    }
                }
                Step::GiveUp => {
                    log::error!(
                        "the launcher page still has no IPC bridge after {} s; giving up \
                         (problem report, message, then the launcher closes)",
                        GIVE_UP_AFTER.as_secs()
                    );
                    if let Some(f) = give_up.take() {
                        f();
                    }
                    return;
                }
            }
            std::thread::sleep(POLL);
        }
    });
}

/// The native message shown when the guard gives up. `report`: where the
/// problem report was saved, if it could be.
pub fn give_up_message(report: Option<&str>) -> String {
    let mut text = String::from(
        "The launcher window could not connect to the launcher (window.__TAURI_IPC__ is \
         missing), so nothing in it works.\n\n",
    );
    match report {
        Some(path) => text.push_str(&format!(
            "A problem report was saved here (its folder opens next); please post it in \
             #help on our Discord:\n{path}\n\n"
        )),
        None => text.push_str("A problem report could not be saved.\n\n"),
    }
    if cfg!(windows) {
        text.push_str(
            "What usually helps on Windows:\n\
             1. Restart the PC, then open the launcher again.\n\
             2. Repair the \"Microsoft Edge WebView2 Runtime\": Settings > Apps > Installed apps > \
             Microsoft Edge WebView2 Runtime > Modify > Repair (or install it again from \
             Microsoft's WebView2 download page).\n\
             3. Delete the folder Mezeporta\\WebView beside Mezeporta.exe (the launcher makes \
             it again; your settings and login stay).\n\
             4. Let your antivirus allow Mezeporta.exe.\n\n",
        );
    } else {
        text.push_str(
            "What usually helps on Linux: update your system (its WebKitGTK; on \
             the Steam Deck run the Hunsterverse installer again), delete the folder \
             Mezeporta/WebView in the game folder, then open the launcher again.\n\n",
        );
    }
    text.push_str("The launcher closes when you press OK.");
    text
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::AtomicUsize;
    use std::sync::{Arc, Mutex};

    // The statics are shared by the tests in this module: run them in one test.
    static LOCK: Mutex<()> = Mutex::new(());

    #[test]
    fn hv_ipc_guard_step_timeline() {
        let s = |secs: u64, loaded, reloaded, current| {
            step(Duration::from_secs(secs), loaded, reloaded, current)
        };
        assert_eq!(s(0, false, false, true), Step::Wait);
        assert_eq!(s(9, false, false, true), Step::Wait);
        assert_eq!(s(10, false, false, true), Step::Reload);
        assert_eq!(s(12, false, true, true), Step::Wait);
        assert_eq!(s(25, false, true, true), Step::GiveUp);
        // A guard that never reloaded (slow thread) still gives up at 25 s.
        assert_eq!(s(30, false, false, true), Step::GiveUp);
        // Loaded at any time, or the window replaced / closed: stop.
        assert_eq!(s(3, true, false, true), Step::Done);
        assert_eq!(s(30, true, true, true), Step::Done);
        assert_eq!(s(30, false, true, false), Step::Done);
    }

    #[test]
    fn hv_ipc_guard_message() {
        let m = give_up_message(Some("C:\\Games\\MHFZ\\Mezeporta\\logs\\problem-report-x.txt"));
        assert!(m.contains("__TAURI_IPC__"));
        assert!(m.contains("problem-report-x.txt"));
        assert!(m.contains("closes when you press OK"));
        let m = give_up_message(None);
        assert!(m.contains("could not be saved"));
    }

    #[test]
    fn hv_ipc_guard_watch() {
        let _l = LOCK.lock().unwrap();
        // A page that loads: neither reload nor give up.
        let calls = Arc::new(AtomicUsize::new(0));
        let (c1, c2) = (calls.clone(), calls.clone());
        watch(
            || true,
            move || {
                c1.fetch_add(1, Ordering::SeqCst);
            },
            move || {
                c2.fetch_add(100, Ordering::SeqCst);
            },
        );
        page_loaded("main", "http://tauri.localhost/");
        std::thread::sleep(Duration::from_millis(600));
        // A newer window replaces the old guard's (GENERATION), so the old one stops.
        watch(|| false, || {}, || {});
        std::thread::sleep(Duration::from_millis(600));
        assert_eq!(calls.load(Ordering::SeqCst), 0);
    }
}
