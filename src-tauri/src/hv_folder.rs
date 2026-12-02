// Hunsterverse (1.5.4-hv10): the start folder on Windows.
//
// The launcher keeps its settings in `<game>/Mezeporta/config.json` and, on
// Windows, takes the game folder from the working folder it was started in.
// Started from another folder (an installer's finish page, a shortcut with an
// empty or wrong "Start in", another program, a command prompt elsewhere,
// an elevated start in System32) it found no settings and acted as a fresh
// install there. `main` now calls `start_in_launcher_folder` first thing, so
// every later `current_dir()` (settings, logs, CLI mode, meze-deps lookup,
// the self-update's restart) uses the same folder. Other systems are
// unchanged (`default_effective_folder` already takes the AppImage's or the
// binary's folder there in release builds).
#![cfg_attr(not(windows), allow(dead_code))]
use std::path::{Path, PathBuf};

/// Files that mark a game folder (any one is enough).
const GAME_FILES: [&str; 3] = ["mhf.exe", "mhfo-hd.dll", "mhfo.dll"];

fn has_config(dir: &Path, config_rel: &str) -> bool {
    dir.join(config_rel).is_file()
}

fn has_game(dir: &Path) -> bool {
    GAME_FILES.iter().any(|f| dir.join(f).is_file())
}

/// The folder to switch to, or None to stay in the working folder `cwd`
/// (None when it could not be read). In order:
/// 1. the working folder has the settings: stay;
/// 2. the launcher's folder has the settings: switch;
/// 3. the working folder has the game: stay (a first start in place);
/// 4. the launcher's folder has the game: switch (a first start of an
///    installed launcher from somewhere else);
/// 5. otherwise stay (a fresh install in the working folder, as before).
pub fn pick(
    cwd: Option<&Path>,
    exe_dir: &Path,
    config_rel: &str,
) -> Option<(PathBuf, &'static str)> {
    if cwd == Some(exe_dir) {
        return None;
    }
    if cwd.is_some_and(|d| has_config(d, config_rel)) {
        return None;
    }
    if has_config(exe_dir, config_rel) {
        return Some((exe_dir.to_path_buf(), "its settings are there"));
    }
    if cwd.is_some_and(has_game) {
        return None;
    }
    if has_game(exe_dir) {
        return Some((exe_dir.to_path_buf(), "the game files are there"));
    }
    None
}

/// Switches the working folder to the launcher's own folder when `pick`
/// says so. Returns the line for the launcher log (the log is not open
/// yet): Ok for a switch, Err when the switch failed.
#[cfg(windows)]
pub fn start_in_launcher_folder(config_rel: &str) -> Option<Result<String, String>> {
    let cwd = std::env::current_dir().ok();
    let exe_dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
    let (to, why) = pick(cwd.as_deref(), &exe_dir, config_rel)?;
    let from = cwd.map_or_else(|| "(unreadable)".to_string(), |d| d.display().to_string());
    Some(match std::env::set_current_dir(&to) {
        Ok(()) => Ok(format!(
            "working folder switched from {from} to the launcher's folder {} ({why})",
            to.display()
        )),
        Err(e) => Err(format!(
            "could not switch the working folder from {from} to {} ({why}): {e}",
            to.display()
        )),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    const CONFIG: &str = "Mezeporta/config.json";

    fn temp_dir(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("hv-folder-test-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn with_config(dir: &Path) {
        fs::create_dir_all(dir.join("Mezeporta")).unwrap();
        fs::write(dir.join(CONFIG), b"{}").unwrap();
    }

    #[test]
    fn hv_folder_cwd_with_config_stays() {
        let root = temp_dir("cwd-config");
        let (cwd, exe) = (root.join("cwd"), root.join("exe"));
        fs::create_dir_all(&exe).unwrap();
        with_config(&cwd);
        assert_eq!(pick(Some(&cwd), &exe, CONFIG), None);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn hv_folder_exe_dir_with_config_switches() {
        let root = temp_dir("exe-config");
        let (cwd, exe) = (root.join("Hunsterverse-setup"), root.join("game"));
        fs::create_dir_all(&cwd).unwrap();
        with_config(&exe);
        let (to, why) = pick(Some(&cwd), &exe, CONFIG).unwrap();
        assert_eq!(to, exe);
        assert!(why.contains("settings"));
        // An unreadable working folder (deleted) switches too.
        assert_eq!(pick(None, &exe, CONFIG).map(|p| p.0), Some(exe.clone()));
        // Game files in the working folder do not outweigh the settings.
        fs::write(cwd.join("mhf.exe"), b"x").unwrap();
        assert_eq!(pick(Some(&cwd), &exe, CONFIG).map(|p| p.0), Some(exe));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn hv_folder_neither_stays() {
        let root = temp_dir("neither");
        let (cwd, exe) = (root.join("cwd"), root.join("exe"));
        fs::create_dir_all(&cwd).unwrap();
        fs::create_dir_all(&exe).unwrap();
        assert_eq!(pick(Some(&cwd), &exe, CONFIG), None);
        assert_eq!(pick(None, &exe, CONFIG), None);
        // A Mezeporta folder without config.json is not settings.
        fs::create_dir_all(exe.join("Mezeporta")).unwrap();
        assert_eq!(pick(Some(&cwd), &exe, CONFIG), None);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn hv_folder_both_with_config_stays() {
        let root = temp_dir("both");
        let (cwd, exe) = (root.join("cwd"), root.join("exe"));
        with_config(&cwd);
        with_config(&exe);
        assert_eq!(pick(Some(&cwd), &exe, CONFIG), None);
        // Same folder: nothing to do.
        assert_eq!(pick(Some(&exe), &exe, CONFIG), None);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn hv_folder_game_files_without_config() {
        let root = temp_dir("game");
        let (cwd, exe) = (root.join("cwd"), root.join("exe"));
        fs::create_dir_all(&cwd).unwrap();
        fs::create_dir_all(&exe).unwrap();
        // First start of an installed launcher from elsewhere: switch.
        fs::write(exe.join("mhfo-hd.dll"), b"x").unwrap();
        let (to, why) = pick(Some(&cwd), &exe, CONFIG).unwrap();
        assert_eq!(to, exe);
        assert!(why.contains("game files"));
        // The working folder holds a game too: stay (as before).
        fs::write(cwd.join("mhf.exe"), b"x").unwrap();
        assert_eq!(pick(Some(&cwd), &exe, CONFIG), None);
        // Settings in the launcher's folder still win over a bare game.
        with_config(&exe);
        assert_eq!(pick(Some(&cwd), &exe, CONFIG).map(|p| p.0), Some(exe));
        let _ = fs::remove_dir_all(&root);
    }
}
