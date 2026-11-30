//! Hunsterverse (1.5.4-hv10): "Check connection" (Settings, Advanced).
//!
//! Measures the player's ping to the game server without ICMP (which needs
//! administrator rights on Windows and often fails under Wine/Proton): the time
//! a TCP connect takes, which is one round trip (SYN, SYN-ACK). Targets come
//! from the selected server (`targets_for`): its launcher port (the sign
//! server in SignV1 mode, the launcher API otherwise) and its game port (the
//! entrance server), plus the account API (HTTPS port) for Hunsterverse
//! servers. Channel ports are not known to the launcher (the game gets them
//! from the entrance server), so they are not measured.
//!
//! Each target gets `SAMPLES` connects with a `TIMEOUT` each, run in parallel
//! per target off the UI thread; a target whose first two attempts both fail
//! is given up (a server that is down answers in about 5 s, not 12). The last
//! result stays in memory for the problem report.

use crate::endpoint::Endpoint;
use crate::hv_log;
use serde::Serialize;
use std::io;
use std::net::{SocketAddr, TcpStream, ToSocketAddrs};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime};

pub const SAMPLES: u32 = 5;
pub const TIMEOUT: Duration = Duration::from_millis(2500);
const GAP: Duration = Duration::from_millis(150);
/// Median below this: "Good".
pub const GOOD_MS: f64 = 80.0;
/// Median below this: "OK"; from here on "High".
pub const OK_MS: f64 = 150.0;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Target {
    pub label: String,
    pub host: String,
    pub port: u16,
    /// Part of the game server (counts for the overall verdict).
    pub game: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub enum Verdict {
    Good,
    Ok,
    High,
    Unreachable,
}

impl Verdict {
    pub fn word(self) -> &'static str {
        match self {
            Verdict::Good => "good",
            Verdict::Ok => "OK",
            Verdict::High => "high",
            Verdict::Unreachable => "unreachable",
        }
    }
}

#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TargetResult {
    pub label: String,
    pub host: String,
    pub port: u16,
    pub game: bool,
    pub samples_ms: Vec<f64>,
    pub attempts: u32,
    pub median_ms: Option<f64>,
    pub min_ms: Option<f64>,
    pub max_ms: Option<f64>,
    pub verdict: Verdict,
    /// Why attempts failed, in words ("" when none did).
    pub error: String,
    /// One line for the panel, the log and the report.
    pub line: String,
}

#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CheckResult {
    /// `2026-11-30 12:00:00.000` (UTC).
    pub checked_at: String,
    pub verdict: Verdict,
    /// Some game-server attempts failed while others answered.
    pub unstable: bool,
    /// The plain verdict in one sentence (English; the panel translates by `verdict`).
    pub summary: String,
    pub targets: Vec<TargetResult>,
}

/// Median, min and max of the samples (ms); `None` when there are none.
pub fn stats(samples: &[f64]) -> Option<(f64, f64, f64)> {
    if samples.is_empty() {
        return None;
    }
    let mut s = samples.to_vec();
    s.sort_by(|a, b| a.total_cmp(b));
    let n = s.len();
    let median = if n % 2 == 1 { s[n / 2] } else { (s[n / 2 - 1] + s[n / 2]) / 2.0 };
    Some((median, s[0], s[n - 1]))
}

pub fn verdict_for(median_ms: Option<f64>) -> Verdict {
    match median_ms {
        None => Verdict::Unreachable,
        Some(m) if m < GOOD_MS => Verdict::Good,
        Some(m) if m < OK_MS => Verdict::Ok,
        Some(_) => Verdict::High,
    }
}

/// A failed connect in words.
pub fn error_words(e: &io::Error) -> String {
    match e.kind() {
        io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock => {
            format!("no answer within {:.1} s", TIMEOUT.as_secs_f64())
        }
        io::ErrorKind::ConnectionRefused => "refused (nothing is listening on this port)".to_string(),
        _ => e.to_string(),
    }
}

fn ms(v: f64) -> String {
    format!("{:.0} ms", v)
}

fn target_line(r: &TargetResult) -> String {
    let what = format!("{} {}:{}", r.label, r.host, r.port);
    let answered = r.samples_ms.len();
    match (r.median_ms, r.min_ms, r.max_ms) {
        (Some(med), Some(min), Some(max)) => {
            let mut line = format!(
                "{what}: {} (min {:.0}, max {:.0}), {answered}/{} answered",
                ms(med),
                min,
                max,
                r.attempts
            );
            if !r.error.is_empty() {
                line.push_str(&format!("; failed: {}", r.error));
            }
            line
        }
        _ => format!("{what}: {} (0/{} answered)", r.error, r.attempts),
    }
}

/// Builds a target's result from its samples (ms) and the last error.
pub fn target_result(t: &Target, samples_ms: Vec<f64>, attempts: u32, error: String) -> TargetResult {
    let st = stats(&samples_ms);
    let mut r = TargetResult {
        label: t.label.clone(),
        host: t.host.clone(),
        port: t.port,
        game: t.game,
        median_ms: st.map(|s| s.0),
        min_ms: st.map(|s| s.1),
        max_ms: st.map(|s| s.2),
        verdict: verdict_for(st.map(|s| s.0)),
        samples_ms,
        attempts,
        error,
        line: String::new(),
    };
    r.line = target_line(&r);
    r
}

/// The overall verdict from the game-server targets (the API line does not
/// count): unreachable when any of them never answered, else by the highest
/// median.
pub fn overall(targets: &[TargetResult]) -> (Verdict, bool) {
    let game: Vec<&TargetResult> = targets.iter().filter(|t| t.game).collect();
    let game = if game.is_empty() { targets.iter().collect() } else { game };
    if game.is_empty() || game.iter().any(|t| t.median_ms.is_none()) {
        return (Verdict::Unreachable, false);
    }
    let worst = game.iter().filter_map(|t| t.median_ms).fold(0.0_f64, f64::max);
    let unstable = game.iter().any(|t| (t.samples_ms.len() as u32) < t.attempts);
    (verdict_for(Some(worst)), unstable)
}

pub fn summary(verdict: Verdict, unstable: bool, targets: &[TargetResult]) -> String {
    let worst = targets
        .iter()
        .filter(|t| t.game)
        .filter_map(|t| t.median_ms)
        .fold(0.0_f64, f64::max);
    let mut s = match verdict {
        Verdict::Good => format!("Good: {} to the game server.", ms(worst)),
        Verdict::Ok => format!("OK: {} to the game server; playable, small delays possible.", ms(worst)),
        Verdict::High => format!("High: {} to the game server; expect lag in game.", ms(worst)),
        Verdict::Unreachable => {
            "Cannot reach the game server: it may be down or restarting, or your internet or a firewall blocks it."
                .to_string()
        }
    };
    if unstable {
        s.push_str(" Some attempts failed: the connection may be unstable.");
    }
    s
}

/// Connect `samples` times to `addr` (each within `timeout`); gives up after
/// two failed attempts with no answer.
fn sample(addr: &SocketAddr, samples: u32, timeout: Duration) -> (Vec<f64>, u32, String) {
    let mut out = Vec::new();
    let mut error = String::new();
    let mut attempts = 0;
    while attempts < samples {
        if attempts > 0 {
            std::thread::sleep(GAP);
        }
        attempts += 1;
        let start = Instant::now();
        match TcpStream::connect_timeout(addr, timeout) {
            Ok(stream) => {
                out.push(start.elapsed().as_secs_f64() * 1000.0);
                drop(stream);
            }
            Err(e) => error = error_words(&e),
        }
        if out.is_empty() && attempts >= 2 {
            break;
        }
    }
    (out, attempts, error)
}

/// Resolve `host:port`, preferring IPv4 (the game itself uses IPv4).
fn resolve(host: &str, port: u16) -> Result<SocketAddr, String> {
    let addrs: Vec<SocketAddr> = (host, port)
        .to_socket_addrs()
        .map_err(|e| format!("could not find the address of {host} ({e})"))?
        .collect();
    addrs
        .iter()
        .find(|a| a.is_ipv4())
        .or_else(|| addrs.first())
        .copied()
        .ok_or_else(|| format!("could not find the address of {host}"))
}

pub fn check_target(t: &Target, samples: u32, timeout: Duration) -> TargetResult {
    match resolve(&t.host, t.port) {
        Ok(addr) => {
            let (s, attempts, error) = sample(&addr, samples, timeout);
            target_result(t, s, attempts, error)
        }
        Err(e) => target_result(t, Vec::new(), 0, e),
    }
}

/// Measures every target at once (one thread each).
pub fn check_with(targets: &[Target], samples: u32, timeout: Duration) -> CheckResult {
    let results: Vec<TargetResult> = std::thread::scope(|scope| {
        let handles: Vec<_> = targets
            .iter()
            .map(|t| scope.spawn(move || check_target(t, samples, timeout)))
            .collect();
        handles
            .into_iter()
            .zip(targets)
            .map(|(h, t)| {
                h.join()
                    .unwrap_or_else(|_| target_result(t, Vec::new(), 0, "the check failed".into()))
            })
            .collect()
    });
    let (verdict, unstable) = overall(&results);
    CheckResult {
        checked_at: hv_log::utc_stamp(SystemTime::now()),
        verdict,
        unstable,
        summary: summary(verdict, unstable, &results),
        targets: results,
    }
}

static RUNNING: AtomicBool = AtomicBool::new(false);
static LAST: Mutex<Option<CheckResult>> = Mutex::new(None);

/// The check the command runs: `SAMPLES` per target, `TIMEOUT` each; one at a
/// time. The result is kept for the problem report.
pub fn check(targets: &[Target]) -> Result<CheckResult, String> {
    if RUNNING.swap(true, Ordering::SeqCst) {
        return Err("A connection check is already running.".to_string());
    }
    let result = check_with(targets, SAMPLES, TIMEOUT);
    if let Ok(mut last) = LAST.lock() {
        *last = Some(result.clone());
    }
    RUNNING.store(false, Ordering::SeqCst);
    Ok(result)
}

/// The problem report's lines for the last check of this launcher run.
pub fn report_lines() -> Vec<(String, String)> {
    let last = LAST.lock().ok().and_then(|l| l.clone());
    lines_for(last.as_ref())
}

pub fn lines_for(result: Option<&CheckResult>) -> Vec<(String, String)> {
    match result {
        None => vec![(
            "Connection check".to_string(),
            "not run in this launcher session (Settings, Advanced, Check connection)".to_string(),
        )],
        Some(r) => {
            let mut out = vec![(
                "Connection check".to_string(),
                format!("{} UTC, {}: {}", r.checked_at, r.verdict.word(), r.summary),
            )];
            for t in &r.targets {
                out.push(("Connection check, target".to_string(), t.line.clone()));
            }
            out
        }
    }
}

/// The targets for the selected server: its launcher port (sign server in
/// SignV1 mode, else the launcher API), its game (entrance) port, and the
/// account API's HTTPS port for Hunsterverse servers. Same defaults as login
/// and game start (53312 for SignV1, 53310 for the game).
pub fn targets_for(endpoint: &Endpoint, signv1: bool) -> Vec<Target> {
    let host = endpoint.host();
    let mut out = Vec::new();
    if host.trim().is_empty() {
        return out;
    }
    let launcher = if signv1 {
        Some(("Sign server", endpoint.launcher_port.unwrap_or(53312)))
    } else {
        endpoint.resolved_launcher_port().map(|p| ("Launcher server", p))
    };
    if let Some((label, port)) = launcher {
        out.push(Target { label: label.into(), host: host.clone(), port, game: true });
    }
    let game_port = endpoint.game_port.unwrap_or(53310);
    if !out.iter().any(|t| t.port == game_port) {
        out.push(Target { label: "Game entrance".into(), host: host.clone(), port: game_port, game: true });
    }
    if let Some(api) = crate::hv_patch::account_api_for(&host) {
        if let Ok(url) = reqwest::Url::parse(&api) {
            if let (Some(h), Some(p)) = (url.host_str(), url.port_or_known_default()) {
                let label = if url.scheme() == "https" { "Account API (HTTPS)" } else { "Account API" };
                out.push(Target { label: label.into(), host: h.to_string(), port: p, game: false });
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    fn t(label: &str, port: u16, game: bool) -> Target {
        Target { label: label.into(), host: "127.0.0.1".into(), port, game }
    }

    #[test]
    fn stats_median_min_max() {
        assert_eq!(stats(&[]), None);
        assert_eq!(stats(&[40.0]), Some((40.0, 40.0, 40.0)));
        assert_eq!(stats(&[50.0, 30.0, 90.0, 40.0, 45.0]), Some((45.0, 30.0, 90.0)));
        assert_eq!(stats(&[10.0, 30.0, 20.0, 40.0]), Some((25.0, 10.0, 40.0)));
    }

    #[test]
    fn verdict_bands() {
        assert_eq!(verdict_for(None), Verdict::Unreachable);
        assert_eq!(verdict_for(Some(12.0)), Verdict::Good);
        assert_eq!(verdict_for(Some(79.9)), Verdict::Good);
        assert_eq!(verdict_for(Some(80.0)), Verdict::Ok);
        assert_eq!(verdict_for(Some(149.0)), Verdict::Ok);
        assert_eq!(verdict_for(Some(150.0)), Verdict::High);
        assert_eq!(verdict_for(Some(400.0)), Verdict::High);
    }

    #[test]
    fn overall_uses_the_worst_game_target_and_ignores_the_api() {
        let sign = target_result(&t("Sign server", 1, true), vec![40.0, 42.0, 41.0], 3, String::new());
        let entrance = target_result(&t("Game entrance", 2, true), vec![90.0, 95.0, 100.0], 3, String::new());
        let api = target_result(&t("Account API (HTTPS)", 3, false), vec![300.0], 1, String::new());
        let (v, unstable) = overall(&[sign.clone(), entrance.clone(), api.clone()]);
        assert_eq!(v, Verdict::Ok);
        assert!(!unstable);
        assert!(summary(v, unstable, &[sign.clone(), entrance.clone()]).starts_with("OK: 95 ms"));

        let api_down = target_result(&t("Account API (HTTPS)", 3, false), vec![], 2, "refused".into());
        assert_eq!(overall(&[sign.clone(), api_down]).0, Verdict::Good);

        let down = target_result(&t("Game entrance", 2, true), vec![], 2, "no answer within 2.5 s".into());
        let (v, _) = overall(&[sign.clone(), down.clone()]);
        assert_eq!(v, Verdict::Unreachable);
        assert!(summary(v, false, &[sign.clone(), down.clone()]).starts_with("Cannot reach the game server"));
        assert_eq!(down.line, "Game entrance 127.0.0.1:2: no answer within 2.5 s (0/2 answered)");

        let lossy = target_result(&t("Sign server", 1, true), vec![40.0, 50.0, 60.0], 5, "no answer within 2.5 s".into());
        let (v, unstable) = overall(&[lossy.clone()]);
        assert_eq!(v, Verdict::Good);
        assert!(unstable);
        assert!(summary(v, unstable, &[lossy.clone()]).contains("unstable"));
        assert_eq!(
            lossy.line,
            "Sign server 127.0.0.1:1: 50 ms (min 40, max 60), 3/5 answered; failed: no answer within 2.5 s"
        );
        assert_eq!(overall(&[]).0, Verdict::Unreachable);
    }

    #[test]
    fn local_listener_answers_and_a_closed_port_is_refused() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let open_port = listener.local_addr().unwrap().port();
        // A port that was free a moment ago: bind, read the port, close.
        let closed_port = {
            let l = TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        let targets = vec![t("Sign server", open_port, true), t("Game entrance", closed_port, true)];
        let started = Instant::now();
        let r = check_with(&targets, 3, Duration::from_millis(1000));
        assert!(started.elapsed() < Duration::from_secs(5));
        let open = &r.targets[0];
        assert_eq!(open.samples_ms.len(), 3, "{:?}", open);
        assert_eq!(open.attempts, 3);
        assert_eq!(open.verdict, Verdict::Good);
        assert!(open.median_ms.unwrap() < GOOD_MS);
        assert!(open.line.contains("3/3 answered"), "{}", open.line);
        let closed = &r.targets[1];
        assert!(closed.samples_ms.is_empty());
        assert_eq!(closed.attempts, 2, "gives up after two failures");
        assert!(closed.error.starts_with("refused"), "{}", closed.error);
        assert_eq!(r.verdict, Verdict::Unreachable);
        assert!(r.summary.starts_with("Cannot reach the game server"));
        drop(listener);
    }

    #[test]
    fn unknown_host_says_so() {
        let target = Target { label: "Sign server".into(), host: "no-such-host.invalid".into(), port: 1, game: true };
        let r = check_target(&target, 3, Duration::from_millis(500));
        assert_eq!(r.attempts, 0);
        assert!(r.error.starts_with("could not find the address of no-such-host.invalid"), "{}", r.error);
        assert_eq!(r.verdict, Verdict::Unreachable);
    }

    #[test]
    fn report_lines_before_and_after_a_check() {
        let none = lines_for(None);
        assert_eq!(none.len(), 1);
        assert!(none[0].1.starts_with("not run"));
        let sign = target_result(&t("Sign server", 1, true), vec![40.0], 1, String::new());
        let (v, u) = overall(&[sign.clone()]);
        let r = CheckResult {
            checked_at: "2026-11-30 12:00:00.000".into(),
            verdict: v,
            unstable: u,
            summary: summary(v, u, &[sign.clone()]),
            targets: vec![sign],
        };
        let lines = lines_for(Some(&r));
        assert_eq!(lines[0].1, "2026-11-30 12:00:00.000 UTC, good: Good: 40 ms to the game server.");
        assert_eq!(lines[1].1, "Sign server 127.0.0.1:1: 40 ms (min 40, max 40), 1/1 answered");
    }

    fn endpoint(url: &str, launcher_port: Option<u16>, game_port: Option<u16>) -> Endpoint {
        Endpoint {
            url: url.into(),
            name: "x".into(),
            launcher_port,
            game_port,
            ..Default::default()
        }
    }

    #[test]
    fn targets_come_from_the_server_entry() {
        // Not a Hunsterverse host: no API line (unless the test override is set).
        if std::env::var(crate::hv_patch::ACCOUNT_API_ENV).is_ok() {
            return;
        }
        let e = endpoint("10.1.2.3", Some(53312), Some(53310));
        let s = targets_for(&e, true);
        assert_eq!(
            s.iter().map(|t| (t.label.as_str(), t.port)).collect::<Vec<_>>(),
            vec![("Sign server", 53312), ("Game entrance", 53310)]
        );
        let api = targets_for(&endpoint("http://10.1.2.3:8080", None, Some(54000)), false);
        assert_eq!(
            api.iter().map(|t| (t.label.as_str(), t.port)).collect::<Vec<_>>(),
            vec![("Launcher server", 8080), ("Game entrance", 54000)]
        );
        // Defaults as at login and game start.
        let d = targets_for(&endpoint("10.1.2.3", None, None), true);
        assert_eq!(d.iter().map(|t| t.port).collect::<Vec<_>>(), vec![53312, 53310]);
        // Hunsterverse: plus the account API's HTTPS port.
        let hv = targets_for(&endpoint("129.213.54.221", Some(53312), Some(53310)), true);
        let last = hv.last().unwrap();
        assert_eq!((last.label.as_str(), last.host.as_str(), last.port, last.game), ("Account API (HTTPS)", "api.hvmhfz.eclipseforge.xyz", 443, false));
        assert!(targets_for(&endpoint("", None, None), true).is_empty());
    }
}
