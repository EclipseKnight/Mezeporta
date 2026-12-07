// Hunsterverse (1.5.4-hv11): the game's language, English or Japanese.
//
// The game picks its text files by mhf.ini [LOCALIZATION] LANGUAGE, which
// meze-butter reads at every start (layout_zz.rs): 2 loads our patch's
// dat/localize-dat/localize-jpn-{mhfpac,mhfinf,mhfdat,mhfsqd,mhfrcc}.bin, no key or 0 the
// English files (hvmhfz_re docs/language-toggle.md). hvmods asks the same
// question in town and keeps the answer in hvmods-lang.dat ("HVL1" + 0
// English / 1 Japanese, mod_lang.c); writing that file here means hvmods does
// not ask again.
//
// The launcher asks before the first game start when neither file says
// anything yet (no LANGUAGE key in mhf.ini and no hvmods-lang.dat) and the
// five Japanese files are in the game folder (without them the game stops at
// "(4)Could not open the file", so Japanese is never offered). Settings,
// Settings, "Game language" changes it later with the same two writes.
//
// The folder is the launcher's effective folder: the one whose mhf.ini the
// game start reads and the game's current folder on Windows and under Wine
// (docs/language-toggle.md 9.3), so hvmods' relative ".\mhf.ini" and
// "hvmods-lang.dat" are these files.

use std::fs;
use std::path::Path;

use log::info;
use serde::Serialize;

use crate::settings;

pub const SECTION: &str = "LOCALIZATION";
pub const KEY: &str = "LANGUAGE";
/// The client's language index of our Japanese files.
pub const INI_JAPANESE: i64 = 2;
pub const ANSWER_FILE: &str = "hvmods-lang.dat";
const ANSWER_MAGIC: &[u8; 4] = b"HVL1";
pub const JAPANESE_FILES: [&str; 5] = [
    "dat/localize-dat/localize-jpn-mhfpac.bin",
    "dat/localize-dat/localize-jpn-mhfinf.bin",
    "dat/localize-dat/localize-jpn-mhfdat.bin",
    "dat/localize-dat/localize-jpn-mhfsqd.bin",
    "dat/localize-dat/localize-jpn-mhfrcc.bin",
];

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct GameLanguage {
    /// The next start loads Japanese (mhf.ini LANGUAGE=2).
    pub japanese: bool,
    /// mhf.ini has a LANGUAGE key (any value).
    pub ini_set: bool,
    /// hvmods-lang.dat holds an answer.
    pub answered: bool,
    /// The five Japanese text files are in the game folder (as hvmods requires).
    pub japanese_available: bool,
    /// Ask before the next game start.
    pub ask: bool,
}

fn trim_ascii(mut s: &[u8]) -> &[u8] {
    while let [first, rest @ ..] = s {
        if first.is_ascii_whitespace() {
            s = rest;
        } else {
            break;
        }
    }
    while let [rest @ .., last] = s {
        if last.is_ascii_whitespace() {
            s = rest;
        } else {
            break;
        }
    }
    s
}

/// The section name of a `[name]` line.
fn section_name(line: &[u8]) -> Option<&[u8]> {
    let t = trim_ascii(line);
    if t.first() == Some(&b'[') {
        let end = t.iter().position(|&b| b == b']').unwrap_or(t.len());
        Some(trim_ascii(&t[1..end]))
    } else {
        None
    }
}

/// The key and value of a `key=value` line.
fn key_value(line: &[u8]) -> Option<(&[u8], &[u8])> {
    let eq = line.iter().position(|&b| b == b'=')?;
    Some((trim_ascii(&line[..eq]), trim_ascii(&line[eq + 1..])))
}

/// Lines with their line ending kept (the last one may have none).
fn lines(text: &[u8]) -> Vec<&[u8]> {
    text.split_inclusive(|&b| b == b'\n').collect()
}

fn strip_eol(line: &[u8]) -> &[u8] {
    let line = line.strip_suffix(b"\n").unwrap_or(line);
    line.strip_suffix(b"\r").unwrap_or(line)
}

/// The value of `key` in `[section]`, names compared without case as the
/// Windows profile calls do; the first one wins, as there.
pub fn ini_get(text: &[u8], section: &str, key: &str) -> Option<String> {
    let mut inside = false;
    for line in lines(text) {
        let line = strip_eol(line);
        if let Some(name) = section_name(line) {
            inside = name.eq_ignore_ascii_case(section.as_bytes());
        } else if inside {
            if let Some((k, v)) = key_value(line) {
                if k.eq_ignore_ascii_case(key.as_bytes()) {
                    return Some(String::from_utf8_lossy(v).into_owned());
                }
            }
        }
    }
    None
}

/// GetPrivateProfileInt's reading of a value: an optional sign and the
/// leading digits; anything else is 0.
pub fn profile_int(value: &str) -> i64 {
    let v = value.trim();
    let (neg, digits) = match v.as_bytes().first() {
        Some(b'-') => (true, &v[1..]),
        Some(b'+') => (false, &v[1..]),
        _ => (false, v),
    };
    let n: i64 = digits
        .bytes()
        .take_while(u8::is_ascii_digit)
        .take(18)
        .fold(0, |acc, d| acc * 10 + i64::from(d - b'0'));
    if neg {
        -n
    } else {
        n
    }
}

/// `text` with `key=value` in `[section]`, as WritePrivateProfileString
/// writes it: an existing key's line is replaced, a missing key goes after
/// the section's last line that is not blank, a missing section is added at
/// the end. Every other byte stays as it was. New lines use the file's line
/// ending (CRLF for an empty file, as Windows writes). Windows itself uses
/// WritePrivateProfileStringW (write_ini_value).
#[cfg_attr(target_os = "windows", allow(dead_code))]
pub fn ini_set(text: &[u8], section: &str, key: &str, value: &str) -> Vec<u8> {
    let has_crlf = text.windows(2).any(|w| w == b"\r\n");
    let eol: &[u8] = if has_crlf || !text.contains(&b'\n') { b"\r\n" } else { b"\n" };
    let mut entry = format!("{key}={value}").into_bytes();
    entry.extend_from_slice(eol);

    let all = lines(text);
    let mut section_at = None; // index of the section's header line
    let mut insert_at = None; // index after the section's last non-blank line
    let mut replace_at = None;
    for (i, line) in all.iter().enumerate() {
        let bare = strip_eol(line);
        if let Some(name) = section_name(bare) {
            if section_at.is_some() {
                break; // the next section
            }
            if name.eq_ignore_ascii_case(section.as_bytes()) {
                section_at = Some(i);
                insert_at = Some(i + 1);
            }
            continue;
        }
        if section_at.is_none() {
            continue;
        }
        if let Some((k, _)) = key_value(bare) {
            if k.eq_ignore_ascii_case(key.as_bytes()) {
                replace_at = Some(i);
                break;
            }
        }
        if !trim_ascii(bare).is_empty() {
            insert_at = Some(i + 1);
        }
    }

    let mut out = Vec::with_capacity(text.len() + entry.len() + section.len() + 4);
    match (replace_at, insert_at) {
        (Some(r), _) => {
            for (i, line) in all.iter().enumerate() {
                if i == r {
                    out.extend_from_slice(format!("{key}={value}").as_bytes());
                    out.extend_from_slice(&line[strip_eol(line).len()..]);
                } else {
                    out.extend_from_slice(line);
                }
            }
        }
        (None, Some(at)) => {
            for (i, line) in all.iter().enumerate() {
                if i == at {
                    out.extend_from_slice(&entry);
                }
                out.extend_from_slice(line);
            }
            if at >= all.len() {
                // after the file's last line (which may lack its line ending)
                if all.last().is_some_and(|l| !l.ends_with(b"\n")) {
                    out.extend_from_slice(eol);
                }
                out.extend_from_slice(&entry);
            }
        }
        (None, None) => {
            out.extend_from_slice(text);
            if !text.is_empty() && !text.ends_with(b"\n") {
                out.extend_from_slice(eol);
            }
            out.extend_from_slice(format!("[{section}]").as_bytes());
            out.extend_from_slice(eol);
            out.extend_from_slice(&entry);
        }
    }
    out
}

/// hvmods-lang.dat's content for an answer.
pub fn answer_bytes(japanese: bool) -> [u8; 5] {
    let mut b = [0u8; 5];
    b[..4].copy_from_slice(ANSWER_MAGIC);
    b[4] = u8::from(japanese);
    b
}

/// The answer in hvmods-lang.dat, read as hvmods does (5 bytes, the magic,
/// an answer below 2).
pub fn parse_answer(bytes: &[u8]) -> Option<bool> {
    match bytes {
        [a, b, c, d, answer] if [*a, *b, *c, *d] == *ANSWER_MAGIC && *answer < 2 => {
            Some(*answer == 1)
        }
        _ => None,
    }
}

pub fn japanese_available(folder: &Path) -> bool {
    JAPANESE_FILES.iter().all(|f| folder.join(f).is_file())
}

/// What the language question needs to know about a game folder.
pub fn state(folder: &Path) -> GameLanguage {
    let ini = fs::read(settings::find_ini_file(folder)).unwrap_or_default();
    let value = ini_get(&ini, SECTION, KEY);
    let answered = fs::read(folder.join(ANSWER_FILE))
        .ok()
        .and_then(|b| parse_answer(&b))
        .is_some();
    let japanese_available = japanese_available(folder);
    GameLanguage {
        japanese: value.as_deref().map(profile_int) == Some(INI_JAPANESE),
        ini_set: value.is_some(),
        answered,
        japanese_available,
        ask: value.is_none() && !answered && japanese_available,
    }
}

#[cfg(not(target_os = "windows"))]
fn write_ini_value(ini_path: &Path, value: &str) -> Result<(), String> {
    let text = fs::read(ini_path).unwrap_or_default();
    fs::write(ini_path, ini_set(&text, SECTION, KEY, value))
        .map_err(|e| format!("{}: {e}", ini_path.display()))
}

#[cfg(target_os = "windows")]
fn write_ini_value(ini_path: &Path, value: &str) -> Result<(), String> {
    use windows::core::{HSTRING, PCWSTR};
    let ini_file = HSTRING::from(ini_path.as_os_str());
    settings::write_profile_string(SECTION, KEY, value, PCWSTR(ini_file.as_ptr()))
        .map_err(|e| format!("{}: {e}", ini_path.display()))
}

/// The language from the next start: mhf.ini LANGUAGE (2 or 0) and the
/// answer in hvmods-lang.dat. Japanese only when its files are there.
pub fn set(folder: &Path, japanese: bool) -> Result<GameLanguage, String> {
    if japanese && !japanese_available(folder) {
        return Err("The Japanese text files are not in the game folder. Update the game (Patch) first.".into());
    }
    let ini_path = settings::ensure_ini_file(folder);
    let value = if japanese { INI_JAPANESE } else { 0 };
    write_ini_value(&ini_path, &value.to_string())
        .map_err(|e| format!("Could not write the game language to mhf.ini: {e}"))?;
    let answer = folder.join(ANSWER_FILE);
    fs::write(&answer, answer_bytes(japanese))
        .map_err(|e| format!("Could not write {}: {e}", answer.display()))?;
    info!(
        "game language: {} from the next start ({} LANGUAGE={value}, {ANSWER_FILE})",
        if japanese { "Japanese" } else { "English" },
        ini_path.display()
    );
    Ok(state(folder))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn temp_dir(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("hv-lang-test-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn set_str(text: &str, value: &str) -> String {
        String::from_utf8(ini_set(text.as_bytes(), SECTION, KEY, value)).unwrap()
    }

    #[test]
    fn ini_get_is_case_blind_and_section_bound() {
        let t = b"[SCREEN]\r\nLANGUAGE=7\r\n[localization]\r\n language = 2 \r\n";
        assert_eq!(ini_get(t, "LOCALIZATION", "LANGUAGE").as_deref(), Some("2"));
        assert_eq!(ini_get(b"[SCREEN]\nLANGUAGE=2\n", "LOCALIZATION", "LANGUAGE"), None);
        assert_eq!(ini_get(b"", "LOCALIZATION", "LANGUAGE"), None);
        assert_eq!(ini_get(b"[LOCALIZATION]\n;LANGUAGE=2\n", "LOCALIZATION", "LANGUAGE"), None);
        assert_eq!(ini_get(b"[LOCALIZATION]\nLANGUAGE=\n", "LOCALIZATION", "LANGUAGE").as_deref(), Some(""));
    }

    #[test]
    fn profile_int_reads_like_windows() {
        assert_eq!(profile_int("2"), 2);
        assert_eq!(profile_int(" 2x"), 2);
        assert_eq!(profile_int(""), 0);
        assert_eq!(profile_int("abc"), 0);
        assert_eq!(profile_int("-1"), -1);
    }

    #[test]
    fn ini_set_replaces_the_key_and_keeps_every_other_byte() {
        let before = "[VIDEO]\r\nGRAPHICS_VER=1\r\n\r\n[LOCALIZATION]\r\nLANGUAGE=0\r\nOTHER=x\r\n[SOUND]\r\nSOUND_SE=7\r\n";
        let after = set_str(before, "2");
        assert_eq!(after, before.replace("LANGUAGE=0", "LANGUAGE=2"));
        // lower case (the Linux settings writer) is found, not doubled
        let lower = "[localization]\nlanguage=0\n";
        assert_eq!(set_str(lower, "2"), "[localization]\nLANGUAGE=2\n");
        // a value line without its line ending at the end of the file
        assert_eq!(set_str("[LOCALIZATION]\nLANGUAGE=0", "2"), "[LOCALIZATION]\nLANGUAGE=2");
    }

    #[test]
    fn ini_set_adds_a_missing_key_to_its_section() {
        let before = "[LOCALIZATION]\r\nOTHER=1\r\n\r\n[SOUND]\r\nSOUND_SE=7\r\n";
        assert_eq!(
            set_str(before, "2"),
            "[LOCALIZATION]\r\nOTHER=1\r\nLANGUAGE=2\r\n\r\n[SOUND]\r\nSOUND_SE=7\r\n"
        );
        // a section at the end without a final newline
        assert_eq!(set_str("[LOCALIZATION]\nOTHER=1", "0"), "[LOCALIZATION]\nOTHER=1\nLANGUAGE=0\n");
        assert_eq!(set_str("[LOCALIZATION]\n", "2"), "[LOCALIZATION]\nLANGUAGE=2\n");
    }

    #[test]
    fn ini_set_adds_a_missing_section_at_the_end() {
        let before = "; comment kept\r\n[SCREEN]\r\nFULLSCREEN_MODE=0\r\n";
        assert_eq!(set_str(before, "2"), format!("{before}[LOCALIZATION]\r\nLANGUAGE=2\r\n"));
        assert_eq!(set_str("[SCREEN]\nBRIGHT=0", "2"), "[SCREEN]\nBRIGHT=0\n[LOCALIZATION]\nLANGUAGE=2\n");
        assert_eq!(set_str("", "2"), "[LOCALIZATION]\r\nLANGUAGE=2\r\n");
        // bytes that are not UTF-8 (a Shift-JIS comment) stay as they were
        let sjis: &[u8] = b";\x93\xfa\x96\x7b\r\n[SCREEN]\r\nBRIGHT=0\r\n";
        let out = ini_set(sjis, SECTION, KEY, "2");
        assert!(out.starts_with(sjis));
        assert_eq!(&out[sjis.len()..], b"[LOCALIZATION]\r\nLANGUAGE=2\r\n");
    }

    #[test]
    fn answer_file_matches_hvmods() {
        assert_eq!(&answer_bytes(false), b"HVL1\x00");
        assert_eq!(&answer_bytes(true), b"HVL1\x01");
        assert_eq!(parse_answer(b"HVL1\x01"), Some(true));
        assert_eq!(parse_answer(b"HVL1\x00"), Some(false));
        assert_eq!(parse_answer(b"HVL1\x02"), None);
        assert_eq!(parse_answer(b"HVL1"), None);
        assert_eq!(parse_answer(b"HVL2\x00"), None);
        assert_eq!(parse_answer(b"HVL1\x00\x00"), None);
    }

    fn add_japanese_files(dir: &Path) {
        fs::create_dir_all(dir.join("dat/localize-dat")).unwrap();
        for f in JAPANESE_FILES {
            fs::write(dir.join(f), b"x").unwrap();
        }
    }

    #[test]
    fn asks_only_on_first_run_with_the_japanese_files() {
        let dir = temp_dir("ask");
        fs::write(dir.join("mhf.ini"), "[SCREEN]\r\nBRIGHT=0\r\n").unwrap();
        // no Japanese files: never asked, nothing offered
        let s = state(&dir);
        assert!(!s.ask && !s.japanese_available && !s.japanese && !s.ini_set && !s.answered);
        assert!(set(&dir, true).is_err());
        assert_eq!(fs::read_to_string(dir.join("mhf.ini")).unwrap(), "[SCREEN]\r\nBRIGHT=0\r\n");
        assert!(!dir.join(ANSWER_FILE).exists());
        // four of five files: still not offered
        add_japanese_files(&dir);
        fs::remove_file(dir.join(JAPANESE_FILES[2])).unwrap();
        assert!(!state(&dir).ask);
        add_japanese_files(&dir);
        assert!(state(&dir).ask);
        // a key in mhf.ini (hand edit, hvmods' row) or an answer from hvmods: not asked
        fs::write(dir.join("mhf.ini"), "[LOCALIZATION]\r\nLANGUAGE=0\r\n").unwrap();
        assert!(!state(&dir).ask);
        fs::write(dir.join("mhf.ini"), "").unwrap();
        fs::write(dir.join(ANSWER_FILE), answer_bytes(false)).unwrap();
        assert!(!state(&dir).ask);
        // a broken answer file counts as no answer
        fs::write(dir.join(ANSWER_FILE), b"HVL1").unwrap();
        assert!(state(&dir).ask);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn set_writes_mhf_ini_and_the_answer() {
        let dir = temp_dir("set");
        add_japanese_files(&dir);
        let ini = "[VIDEO]\r\nGRAPHICS_VER=1\r\n[SCREEN]\r\nBRIGHT=0\r\n";
        fs::write(dir.join("mhf.ini"), ini).unwrap();
        let s = set(&dir, true).unwrap();
        assert!(s.japanese && s.ini_set && s.answered && !s.ask);
        assert_eq!(
            fs::read_to_string(dir.join("mhf.ini")).unwrap(),
            format!("{ini}[LOCALIZATION]\r\nLANGUAGE=2\r\n")
        );
        assert_eq!(fs::read(dir.join(ANSWER_FILE)).unwrap(), b"HVL1\x01");
        let s = set(&dir, false).unwrap();
        assert!(!s.japanese && s.ini_set && s.answered && !s.ask);
        assert_eq!(
            fs::read_to_string(dir.join("mhf.ini")).unwrap(),
            format!("{ini}[LOCALIZATION]\r\nLANGUAGE=0\r\n")
        );
        assert_eq!(fs::read(dir.join(ANSWER_FILE)).unwrap(), b"HVL1\x00");
        // English works without the Japanese files; no mhf.ini yet: created
        let bare = temp_dir("set-bare");
        let s = set(&bare, false).unwrap();
        assert!(!s.japanese && s.answered && !s.japanese_available);
        assert_eq!(fs::read_to_string(bare.join("mhf.ini")).unwrap(), "[LOCALIZATION]\r\nLANGUAGE=0\r\n");
        let _ = fs::remove_dir_all(&dir);
        let _ = fs::remove_dir_all(&bare);
    }
}
