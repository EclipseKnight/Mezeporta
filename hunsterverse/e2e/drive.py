#!/usr/bin/env python3
"""Drives the real launcher window through tauri-driver (W3C WebDriver) for
test-e2e.sh. Standard library only.

drive.py SCENARIO GAME_DIR STATE_DIR [SHOTS_DIR]

SCENARIO:
  patch    log in, install the stable patch, check the panel's link to the
           full pre-release notes (clicked through a stand-in xdg-open), switch
           to the pre-release "mods" (with the one-time confirmation), back
           to Stable, and to "mods" again, checking the game folder after each
           step; the last two switches download nothing (patch cache, hv4)
  events   the event badges come from the account API's events/current and
           festa answers (STATE_DIR/events-current.json, festa.json); with
           that API down, from the game server's flags (Hunter Festa only);
           then the same in the PS4 style.
           Screenshots go to SHOTS_DIR (optional 4th argument)
  proton   Steam Deck: with no Wine (MEZEPORTA_WINE_CMD missing) and the
           installer's Proton command (MEZEPORTA_PROTON_CMD, a stand-in that
           records its calls in STATE_DIR/proton-calls.log), Start runs
           "proton getcompatpath <game folder>" (empty stdin), then "proton
           runinprefix <meze-deps.exe> --stdin-b64" (hv7) even when the setting says
           "portable"; with "proton" set and Dev Mode off, opening Settings
           keeps it and offers Proton
  cancel   a cancelled patch (hv4 fix, the owner's steps): Stable installed;
           choose the pre-release, Cancel the "Server Updates" dialog and
           Start the game (stand-in Proton; the launcher closes); open the
           launcher again, log in, Install, and Cancel while the last file
           downloads (the fake server stalls it): nothing of that patch may
           reach the game folder (older launchers moved the files downloaded
           so far, a half file included, and recorded the patch as
           installed); the next login offers the patch again and installs it
           completely
  report   (hv6) log files and the problem report, after "proton" and
           "cancel" started the game: game.log has the stand-in Proton's
           output and exit code; that "game" ended at once, so the launcher
           opens with the early-exit message (its Save report, "Debug the
           next game start", Close: noted in game.log); Settings, Advanced,
           Save report writes Mezeporta/logs/problem-report-*.txt (system,
           settings, last game start, game files, the logs of the earlier
           runs with the game start) and opens that folder (the stand-in
           xdg-open); the debug button shows on; the next start passes
           WINEDEBUG to Proton; at most 5 launcher log files; the login's
           password is in no file of the folder
  ping     (hv10) Settings, Advanced, Check connection before logging in:
           with a listener on the game port (53310) the verdict is "Good" with
           the launcher server, the game entrance and the account API lines
           (5/5 each); with nothing on that port it says the game server
           cannot be reached (refused) and gives up after 2 tries; Save
           report then carries the "Connection check" lines; mezeporta.log
           has the check. Screenshots with SHOTS
  servers  (hv11) the server dialog in both looks: readable labels, a
           message for each mistake, the API/SignV1 switch only for that
           server, add, edit (selected server and from the picker's gear),
           Remove with its question, Restore defaults for Hunsterverse, and
           the saved list after a restart (screenshots with SHOTS)
  header   (hv12) a classic header taller than its 525 x 109 slot: its own
           size on the login page (log box kept), the slot on the character
           page (START GAME clear of Configure Settings); the version and
           "<user>@<server> | Disconnect" in the footer, clear of everything
           there, in both looks; Disconnect goes back to the login page;
           screenshots with SHOTS
  update   the update bar: a tampered download is refused, then the signed one
           is installed and the launcher restarts into it
Prints "ok ..." per check; exits 1 at the first failure.

Env: NEXT_VERSION  the version the update offers (default 1.5.4-hv7);
     NEW_VERSION   if set, the launcher must read "release ver. NEW_VERSION"
                   (in the footer since hv12, the header before);
     SHOTS         if set, a folder for screenshots of the character page
                   (default window size and a small one), of the open Patch
                   panel with the notes link, and of the Wine
                   Prefix setting (proton).
"""
import base64
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.request

DRIVER = "http://127.0.0.1:4444"
NEXT_VERSION = os.environ.get("NEXT_VERSION", "1.5.4-hv7")
ELEMENT = "element-6066-11e4-a52e-4f735466cecc"


def fail(msg):
    print("FAIL " + msg, flush=True)
    sys.exit(1)


def ok(msg):
    print("ok   " + msg, flush=True)


def call(method, path, body=None, timeout=60, retries=3):
    """One WebDriver request. tauri-driver sometimes resets a proxied
    connection to WebKitWebDriver (seen on mhfz-dev, "Connection reset by
    peer" in its log, the launcher unaffected): such resets are retried."""
    data = None if body is None else json.dumps(body).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(DRIVER + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read() or b"{}").get("value")
        except urllib.error.HTTPError as e:
            text = e.read()[:300]
            if e.code >= 500 and b"connection" in text.lower() and attempt < retries:
                time.sleep(1)
                continue
            raise RuntimeError("%s %s: %s" % (method, path, text))
        except (ConnectionError, http.client.HTTPException, urllib.error.URLError):
            if attempt >= retries:
                raise
            time.sleep(1)


class Session:
    def __init__(self, app):
        caps = {"capabilities": {"alwaysMatch": {"tauri:options": {"application": app}}}}
        self.id = call("POST", "/session", caps, timeout=120)["sessionId"]

    def js(self, script, *args):
        return call("POST", "/session/%s/execute/sync" % self.id, {"script": script, "args": list(args)})

    def wait(self, script, what, timeout=60, *args):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            try:
                last = self.js(script, *args)
            except RuntimeError as e:
                last = str(e)
                last = None if "no such" in last else last
            if last:
                return last
            time.sleep(0.5)
        fail("timed out waiting for %s (last: %r)" % (what, last))

    def screenshot(self, path):
        with open(path, "wb") as f:
            f.write(base64.b64decode(call("GET", "/session/%s/screenshot" % self.id)))

    def set_size(self, width, height):
        call("POST", "/session/%s/window/rect" % self.id, {"width": width, "height": height})

    def close(self):
        try:
            call("DELETE", "/session/" + self.id, timeout=20)
        except Exception:
            pass


# JavaScript helpers, run in the launcher page.
CLICK_TEXT = """
const [selector, text] = arguments;
const visible = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
for (const e of document.querySelectorAll(selector)) {
  if (visible(e) && !e.disabled && e.textContent.trim().startsWith(text)) { e.click(); return true; }
}
return false;
"""
TYPE = """
const [selector, value] = arguments;
const e = document.querySelector(selector);
if (!e) return false;
e.value = value; e.dispatchEvent(new Event('input', {bubbles: true}));
return true;
"""
TEXT_OF = """
const e = document.querySelector(arguments[0]);
return e ? e.textContent.trim() : null;
"""


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def same(a, b):
    return os.path.isfile(a) and os.path.isfile(b) and sha(a) == sha(b)


def login(s):
    s.wait("return !!document.querySelector('#username_input')", "the login form", 90)
    s.js(TYPE, "#username_input", "hunter")
    s.js(TYPE, "#password_input", "secret")
    time.sleep(0.5)
    s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the LOG IN button", 10,
           "[data-controller-node='login']", "")


def install_patch_dialog(s, what):
    s.wait(CLICK_TEXT, "the patch dialog's Install button (%s)" % what, 60, "button", "Install")
    ok("patch dialog shown and Install clicked (%s)" % what)


def chip(s, expect, what):
    text = s.wait("""const e = document.querySelector('.hv-chip');
                     return e && e.textContent.trim() === arguments[0] ? e.textContent.trim() : null;""",
                  "patch button '%s' (%s)" % (expect, what), 90, expect)
    ok("character page, patch button says '%s'" % text)


# The Patch button must be part of the launcher's own layout (so it scales with
# it) and must not cover anything shown there, such as the footer's CAPCOM logo.
CHIP_PLACE = """
const chip = document.querySelector('.hv-chip');
if (!chip) return 'no patch button';
const shown = (e) => {
  for (let n = e; n && n !== document.documentElement; n = n.parentElement) {
    const st = getComputedStyle(n);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
  }
  return true;
};
const r = chip.getBoundingClientRect();
const hit = (b) => r.left < b.right - 1 && b.left < r.right - 1 && r.top < b.bottom - 1 && b.top < r.bottom - 1;
const bad = [];
const content = document.querySelector('.launcher-content');
for (const e of content.querySelectorAll('img, button, a, input, [class*="footer-status"], [class*="footer-tag"]')) {
  if (e === chip || e.contains(chip) || chip.contains(e) || !shown(e)) continue;
  const b = e.getBoundingClientRect();
  if (b.width && b.height && hit(b)) {
    const what = e.tagName === 'IMG' ? (e.getAttribute('src') || '').split('/').pop() : e.textContent.trim().slice(0, 30);
    bad.push(e.tagName.toLowerCase() + ' ' + what);
  }
}
if (bad.length) return 'covers: ' + bad.join(', ');
if (!content.contains(chip)) return 'not part of the launcher layout';
if (r.left < 0 || r.top < 0 || r.right > innerWidth || r.bottom > innerHeight) return 'outside the window';
return 'ok';
"""

HEADER_VERSION = """
for (const e of document.querySelectorAll('.launcher-content *')) {
  if (e.children.length === 0 && e.textContent.trim().startsWith('release ver.')) return e.textContent.trim();
}
return null;
"""


def check_layout(s):
    """Patch button placement (and the launcher version) at the default size and a small one."""
    shots = os.environ.get("SHOTS")
    time.sleep(2)  # let the footer's fade and the character card's fade-in finish
    size = s.js("return [window.innerWidth, window.innerHeight];")
    for label, (w, h) in (("default", size), ("small", (562, 300))):
        if label == "small":
            try:
                s.set_size(w, h)
            except RuntimeError as e:
                fail("could not resize the window: %s" % e)
            time.sleep(1.5)
            w, h = s.js("return [window.innerWidth, window.innerHeight];")
        if shots:
            s.screenshot(os.path.join(shots, "character-page-%s-%dx%d.png" % (label, w, h)))
        where = s.js(CHIP_PLACE)
        if where != "ok":
            fail("patch button at %dx%d: %s" % (w, h, where))
        ok("patch button at %dx%d: inside the launcher layout, covers nothing" % (w, h))
    s.set_size(*size)
    time.sleep(1.5)
    want = os.environ.get("NEW_VERSION")
    if want:
        got = s.js(HEADER_VERSION)
        if got != "release ver. " + want:
            fail("launcher says %r, expected 'release ver. %s'" % (got, want))
        ok("launcher says '%s'" % got)


def files_are(game, folder, extra_absent=()):
    for dirpath, _d, names in os.walk(folder):
        for n in names:
            src = os.path.join(dirpath, n)
            rel = os.path.relpath(src, folder)
            if not same(src, os.path.join(game, rel)):
                fail("%s in the game folder differs from %s" % (rel, folder))
    for rel in extra_absent:
        if os.path.exists(os.path.join(game, rel)):
            fail("%s is still in the game folder" % rel)
    if os.path.exists(os.path.join(game, "tmp")):
        fail("tmp/ left in the game folder")
    with open(os.path.join(game, "other.txt")) as f:
        if f.read().strip() != "keep":
            fail("a file no patch touches was changed")


def read_channel(state):
    with open(os.path.join(state, "channel")) as f:
        return f.read().strip()


def open_panel(s):
    s.wait("const e = document.querySelector('.hv-chip'); if (e) { e.click(); return true; } return false;",
           "the patch button", 30)
    s.wait("return !!document.querySelector('.hv-panel .hv-choices')", "the patch panel's choices", 30)


NOTES_URL = "https://frontier.hunsterverse.net/account.html#client-patch"
NOTES_LINK = """
for (const a of document.querySelectorAll('.hv-panel a'))
  if (a.textContent.trim() === 'Full pre-release notes on the website' && a.offsetWidth && a.offsetHeight) return true;
return false;
"""


def notes_link(s, state):
    """With a pre-release slot out, the open panel links to the full notes on
    the website. The click goes to the stand-in xdg-open (test-e2e.sh), which
    records the URL instead of starting a browser."""
    s.wait(NOTES_LINK, "the pre-release notes link in the panel", 10)
    ok("panel: 'Full pre-release notes on the website' link shown (pre-release mods is out)")
    shots = os.environ.get("SHOTS")
    if shots:
        path = os.path.join(shots, "patch-panel-notes-link.png")
        s.screenshot(path)
        ok("screenshot " + path)
    s.wait(CLICK_TEXT, "a click on the notes link", 10, ".hv-panel a", "Full pre-release notes")
    log = os.path.join(state, "browser-calls.log")
    end = time.time() + 15
    while time.time() < end and not os.path.exists(log):
        time.sleep(0.3)
    if not os.path.exists(log):
        fail("clicking the notes link opened nothing (no xdg-open call)")
    with open(log) as f:
        urls = f.read().split()
    if urls != [NOTES_URL]:
        fail("the notes link opened %r, expected %s" % (urls, NOTES_URL))
    err = s.js(TEXT_OF, ".hv-panel .hv-error")
    if err:
        fail("panel shows an error after the click: %r" % err)
    if not s.js("return !!document.querySelector('.hv-panel .hv-choices')"):
        fail("the panel closed or lost its choices after the click")
    ok("notes link opens %s in the browser; panel still open, no error" % NOTES_URL)


def requests_seen(state):
    with open(os.path.join(state, "requests.log")) as f:
        return f.read().splitlines()


def file_downloads(lines):
    """Files served on the game port (GET 200, not /check, not the launcher
    API; the launcher's /version and unit image requests answer 404)."""
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4 or parts[1] != "GET" or parts[3] != "200":
            continue
        p = parts[2].split("?", 1)[0]
        if p == "/check" or p.endswith("/check") or p.startswith("/v2/") or p.startswith("/api/") \
                or p == "/latest.json" or p == "/prerelease/slots":
            continue
        out.append(line)
    return out


def patch_cache_files(game):
    root = os.path.join(game, "Mezeporta", "PatchCache")
    servers = os.listdir(root) if os.path.isdir(root) else []
    if len(servers) != 1:
        fail("expected one server folder in Mezeporta/PatchCache, found %r" % servers)
    files = os.path.join(root, servers[0], "files")
    return sorted(os.listdir(files)) if os.path.isdir(files) else []


def choose_pre_release(s, state, what):
    s.wait(CLICK_TEXT, "the mods choice", 10, ".hv-panel .hv-choices button", "Pre-release mods")
    s.wait("return !!document.querySelector('.hv-confirm')", "the pre-release explanation", 20)
    if read_channel(state) != "stable":
        fail("channel changed before the player confirmed")
    ok("pre-release choice asks for confirmation first (account still stable)")
    s.wait(CLICK_TEXT, "I understand", 10, ".hv-confirm button", "I understand")
    install_patch_dialog(s, what)
    chip(s, "Patch: Pre-release mods v1.31-pre2", "after " + what)
    if read_channel(state) != "pre:mods":
        fail("account channel is %s" % read_channel(state))


def scenario_patch(game, state):
    s = Session(os.path.join(game, "mezeporta-bin"))
    try:
        login(s)
        install_patch_dialog(s, "first login, stable")
        chip(s, "Patch: Stable v1.30", "after the stable patch")
        check_layout(s)
        files_are(game, os.path.join(state, "stable"))
        ok("game folder holds the stable patch, other files untouched")

        open_panel(s)
        facts = s.js(TEXT_OF, ".hv-panel .hv-facts")
        if "Stable v1.30" not in facts or "up to date" not in facts:
            fail("panel facts: %r" % facts)
        ok("panel: installed and served = Stable v1.30, up to date")
        notes_link(s, state)
        choose_pre_release(s, state, "switch to mods")
        files_are(game, os.path.join(state, "slots", "mods"))
        ok("account on pre:mods (API), game folder holds the mods patch (hvmods.dll added)")
        downloaded = file_downloads(requests_seen(state))
        if len(downloaded) != 4:
            fail("first round: expected 4 file downloads (2 stable, 2 mods), got %r" % downloaded)
        # Stable mhfo-hd.dll and a.pac, mods mhfo-hd.dll and hvmods.dll (a.pac
        # is the same file in both: one cache entry).
        cached = patch_cache_files(game)
        if len(cached) != 4:
            fail("patch cache holds %r, expected 4 files" % cached)
        ok("first round downloaded 4 files; the patch cache keeps 4 (Mezeporta/PatchCache/<server>/files)")
        mark = len(requests_seen(state))

        open_panel(s)
        s.wait(CLICK_TEXT, "the Stable choice", 10, ".hv-panel .hv-choices button", "Stable")
        install_patch_dialog(s, "back to stable")
        chip(s, "Patch: Stable v1.30", "after switching back")
        if read_channel(state) != "stable":
            fail("account channel is %s" % read_channel(state))
        files_are(game, os.path.join(state, "stable"), extra_absent=["hvmods.dll"])
        ok("back on Stable: stable files restored, hvmods.dll removed, no backups left over")
        leftovers = [os.path.join(d, n) for d, _x, ns in os.walk(game) for n in ns if n.endswith(".mezeb")]
        stable_backups = ["mhfo-hd.dll.mezeb", os.path.join("dat", "a.pac.mezeb")]
        unexpected = [p for p in leftovers if os.path.relpath(p, game) not in stable_backups]
        if unexpected:
            fail("unexpected backups: %s" % unexpected)
        ok("only the stable patch's own backups of the original files remain")

        # hv4: back to the pre-release; this and the switch to Stable above
        # come from the patch cache, without downloading anything.
        open_panel(s)
        choose_pre_release(s, state, "mods again")
        files_are(game, os.path.join(state, "slots", "mods"))
        ok("on pre:mods again, game folder holds the mods patch")
        after = requests_seen(state)[mark:]
        if not any(" /check " in l or l.split()[2].endswith("/check") for l in after if len(l.split()) == 4):
            fail("no /check after the first round: the launcher did not patch again")
        if file_downloads(after):
            fail("Stable -> mods again downloaded files: %r" % file_downloads(after))
        ok("Stable and mods again: no file downloaded (%d requests, all /check or API)" % len(after))
        if len(patch_cache_files(game)) != 4:
            fail("patch cache changed: %r" % patch_cache_files(game))
    finally:
        s.close()


BADGE_TITLES = """
return [...document.querySelectorAll('.classic-event-badge-button, .ps4-event-badge-button')].map((e) => e.title);
"""
EVENT_PANEL = """
for (const e of document.querySelectorAll('.eventpaneltextC, .eventpaneltext'))
  if (e.querySelector('.eventpaneltextLabel')?.textContent.trim() === arguments[0]) return e.innerText;
return null;
"""
# The fixture's events (e2e/events-current.json, festa.json), in the launcher's order.
HV_BADGES = ["Hunter Festa", "Speedrun Cup", "VS Bracket", "Event campaigns",
             "MezFes", "Sky Corridor", "Raviente", "Hunting Road vote"]


def screenshot(s, shots, name):
    if not shots:
        return
    import base64
    os.makedirs(shots, exist_ok=True)
    path = os.path.join(shots, name)
    with open(path, "wb") as f:
        f.write(base64.b64decode(call("GET", "/session/%s/screenshot" % s.id)))
    ok("screenshot " + path)


def character_page_badges(s, expect, what):
    """Log in (installing a patch if one is offered) and wait for the badges."""
    login(s)
    end = time.time() + 90
    titles = None
    while time.time() < end:
        s.js(CLICK_TEXT, "button", "Install")
        titles = s.js(BADGE_TITLES)
        if titles == expect:
            # The badges pop in one by one: let them settle.
            time.sleep(1.5)
            return titles
        time.sleep(0.5)
    fail("%s: badges %r, expected %r" % (what, titles, expect))


def open_badge(s, title):
    s.js("""for (const e of document.querySelectorAll('.classic-event-badge-button, .ps4-event-badge-button'))
              if (e.title === arguments[0]) { e.click(); return true; }
            return false;""", title)
    text = s.wait(EVENT_PANEL, "the %s panel" % title, 10, title)
    time.sleep(0.5)  # the panel's pop-in transition
    return text


def scenario_events(game, state, shots=None):
    exe = os.path.join(game, "mezeporta-bin")
    s = Session(exe)
    try:
        character_page_badges(s, HV_BADGES, "with the events API")
        ok("badges from the API: %s" % ", ".join(HV_BADGES))
        screenshot(s, shots, "1-badges.png")
        text = open_badge(s, "Hunter Festa")
        if "Entry and vote" not in text:
            fail("Hunter Festa panel: %r" % text)
        ok("Hunter Festa panel names the phase (Entry and vote)")
        screenshot(s, shots, "2-hunter-festa.png")
        text = open_badge(s, "Speedrun Cup")
        if "Speedrun Cup: Test Zinogre" not in text:
            fail("Speedrun Cup panel: %r" % text)
        ok("Speedrun Cup panel names the quest")
        screenshot(s, shots, "3-speedrun-cup.png")
    finally:
        s.close()

    open(os.path.join(state, "events-down"), "w").close()
    s = Session(exe)
    try:
        character_page_badges(s, ["Hunter Festa"], "with the events API down")
        ok("events API down: the game server's flags are used (Hunter Festa only)")
        screenshot(s, shots, "4-api-down-fallback.png")
    finally:
        s.close()
        os.remove(os.path.join(state, "events-down"))

    # The PS4 style (style 3 in the launcher's store, Mezeporta/config.json);
    # afterwards the style the run started with (test-e2e.sh STYLE).
    before = set_style(game, 3)
    s = Session(exe)
    try:
        character_page_badges(s, HV_BADGES, "PS4 style")
        ok("PS4 style: the same badges")
        screenshot(s, shots, "5-ps4-badges.png")
        open_badge(s, "VS Bracket")
        screenshot(s, shots, "6-ps4-vs-bracket.png")
    finally:
        s.close()
        set_style(game, before)


def set_wine_mode(game, mode):
    path = os.path.join(game, "Mezeporta", "config.json")
    with open(path) as f:
        cfg = json.load(f)
    cfg["launcher_prefs"]["winePrefixMode"] = mode
    with open(path, "w") as f:
        json.dump(cfg, f, indent=2)


def wine_mode(game):
    with open(os.path.join(game, "Mezeporta", "config.json")) as f:
        return json.load(f)["launcher_prefs"]["winePrefixMode"]


LOG_TEXT = "return document.body.innerText;"


def start_through_proton(s, game, state, what):
    """Start the character; the stand-in Proton must get the game helper and
    its settings on stdin (the launcher then closes)."""
    calls = os.path.join(state, "proton-calls.log")
    before = os.path.getsize(calls) if os.path.exists(calls) else 0
    end = time.time() + 90
    while time.time() < end:
        s.js(CLICK_TEXT, "button", "Install")  # a patch dialog, if one is offered
        if s.js(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"),
                "[data-controller-node='character-start']", ""):
            break
        time.sleep(0.5)
    else:
        s.screenshot(os.path.join(state, "proton-no-start.png"))
        fail("%s: no Start button (screenshot proton-no-start.png)" % what)
    end = time.time() + 60
    text = ""
    while time.time() < end:
        if os.path.exists(calls):
            with open(calls) as f:
                f.seek(before)
                text = f.read()
            if "END" in text:
                break
        time.sleep(0.5)
    else:
        try:
            s.screenshot(os.path.join(state, "proton-not-called.png"))
            page = s.js(LOG_TEXT)
        except Exception:
            page = "(window gone)"
        fail("%s: Proton was not called (calls %r; page says %r)" % (what, text, page[-400:] if page else page))
    # hv7: Proton's prefix set-up first (no stdin), then the game through
    # runinprefix (Proton's "run" goes through steam.exe, which drops stdin).
    args = [l[5:] for l in text.splitlines() if l.startswith("ARGS ")]
    if (len(args) != 2 or not args[0].startswith("getcompatpath ")
            or os.path.realpath(args[0][len("getcompatpath "):]) != os.path.realpath(game)
            or not args[1].startswith("runinprefix ") or not args[1].endswith("meze-deps.exe --stdin-b64")):
        fail("%s: Proton calls %r" % (what, args))
    if "PREP-STDIN-BYTES 0" not in text:
        fail("%s: the prefix set-up read stdin: %r" % (what, text))
    if "COMPAT " + os.path.join(state, "compat") not in text:
        fail("%s: STEAM_COMPAT_DATA_PATH not passed: %r" % (what, text))
    stdin = [l[6:] for l in text.splitlines() if l.startswith("STDIN ")][0]
    cfg = json.loads(base64.b64decode(stdin))
    if cfg.get("char_id") != 7:
        fail("%s: game settings on stdin for character %r" % (what, cfg.get("char_id")))
    ok("%s: %s, then %s, the game settings on stdin (character 7)" % (what, args[0], args[1]))


def scenario_proton(game, state):
    exe = os.path.join(game, "mezeporta-bin")
    # An older launcher reset the Deck's "proton" to "portable"; no Wine here.
    before = wine_mode(game)
    set_wine_mode(game, "portable")
    s = Session(exe)
    try:
        login(s)
        start_through_proton(s, game, state, "setting 'portable', no Wine")
    finally:
        s.close()

    set_wine_mode(game, "proton")
    s = Session(exe)
    try:
        login(s)
        s.wait("return !!document.querySelector(\"[data-controller-node='character-start']\")", "the character page", 90)
        s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Settings button", 10,
               "[data-controller-node='settings']", "")
        s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Advanced tab", 10,
               "[data-controller-node='settings-nav-advanced']", "")
        label = s.wait("""const e = document.querySelector("[data-controller-node='settings-wine-prefix-mode']");
                          return e ? e.textContent.trim() : null;""", "the Wine Prefix setting", 20)
        options = s.js("""return [...document.querySelectorAll('.settings-dropdown-option')]
                            .map((e) => e.textContent.trim());""")
        time.sleep(2)  # an old watcher reset it at once; give any save time to land
        if label != "Proton" or "Proton" not in options or wine_mode(game) != "proton":
            fail("Dev Mode off: setting shows %r, options %r, saved %r" % (label, options, wine_mode(game)))
        ok("Dev Mode off: Settings shows Wine Prefix 'Proton' (offered), still saved as proton")
        if os.environ.get("SHOTS"):
            s.screenshot(os.path.join(os.environ["SHOTS"], "settings-wine-prefix-proton.png"))
        # Back to the character page: the settings page's "Go back" (classic:
        # also the Settings button, which says "Go back" there).
        end = time.time() + 20
        while time.time() < end:
            if s.js("return !!document.querySelector(\"[data-controller-node='character-start']\")"):
                break
            s.js(CLICK_TEXT, "[data-controller-node='settings-nav-back'], [data-controller-node='settings']",
                 "Go back")
            time.sleep(1)
        else:
            s.screenshot(os.path.join(state, "proton-settings-back.png"))
            fail("could not leave Settings (screenshot proton-settings-back.png)")
        start_through_proton(s, game, state, "setting 'proton'")
        if wine_mode(game) != "proton":
            fail("winePrefixMode is now %r" % wine_mode(game))
    finally:
        s.close()
        set_wine_mode(game, before)


def check_connection(s, expect_headline, what):
    """Click Check connection and wait for a result whose headline starts with
    expect_headline (a different earlier result stays shown meanwhile);
    returns [headline, line, ...]."""
    s.wait(CLICK_TEXT, "the Check connection button", 20,
           "[data-controller-node='settings-hv-check-connection']", "Check connection")
    got = s.wait("""const e = document.querySelector('.hv-ping-result .hv-ping-headline');
                    return e && e.textContent.trim().startsWith(arguments[0])
                      && !document.querySelector("[data-controller-node='settings-hv-check-connection']").disabled
                      ? [e.textContent.trim(), ...[...document.querySelectorAll('.hv-ping-result .hv-ping-line')]
                          .map((x) => x.textContent.trim())] : null;""",
                 "the connection check's result (%s)" % what, 30, expect_headline)
    return got


def scenario_ping(game, state):
    import socket
    logs = os.path.join(game, "Mezeporta", "logs")
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", 53310))
    except OSError as e:
        fail("could not listen on 127.0.0.1:53310 for the game port: %s" % e)
    listener.listen(16)
    s = Session(os.path.join(game, "mezeporta-bin"))
    try:
        s.wait("return !!document.querySelector('#username_input')", "the login form", 90)
        s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Settings button", 10,
               "[data-controller-node='settings']", "")
        s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Advanced tab", 10,
               "[data-controller-node='settings-nav-advanced']", "")
        got = check_connection(s, "Good connection.", "game port open")
        lines = got[1:]
        want = ["Launcher server 127.0.0.1:", "Game entrance 127.0.0.1:53310: ", "Account API 127.0.0.1:"]
        if len(lines) != 3 or any(not l.startswith(w) or "5/5 answered" not in l for l, w in zip(lines, want)):
            fail("connection check lines %r" % lines)
        ok("Check connection (game port open): %r; %s" % (got[0], " | ".join(lines)))
        if os.environ.get("SHOTS"):
            s.js("document.querySelector('.hv-ping-result').scrollIntoView({block: 'end'});")
            time.sleep(0.5)
            s.screenshot(os.path.join(os.environ["SHOTS"], "settings-check-connection-good.png"))
        listener.close()
        started = time.time()
        got = check_connection(s, "Cannot reach the game server", "game port closed")
        took = time.time() - started
        entrance = [l for l in got[1:] if l.startswith("Game entrance")]
        if not entrance or "refused" not in entrance[0] or "(0/2 answered)" not in entrance[0]:
            fail("connection check with the game port closed: %r" % got)
        ok("Check connection (game port closed, %.1f s): %r; %s" % (took, got[0], entrance[0]))
        if os.environ.get("SHOTS"):
            s.js("document.querySelector('.hv-ping-result').scrollIntoView({block: 'end'});")
            time.sleep(0.5)
            s.screenshot(os.path.join(os.environ["SHOTS"], "settings-check-connection-down.png"))
        s.wait(CLICK_TEXT, "the Save report button", 20, "[data-controller-node='settings-hv-report-save']",
               "Save report")
        shown = s.wait("""const e = [...document.querySelectorAll('.hv-report-path')]
                            .find((x) => x.textContent.includes('problem-report-'));
                          return e ? e.textContent.trim() : null;""", "the report's path on the page", 30)
    finally:
        s.close()
        listener.close()
    text = open(os.path.join(logs, os.path.basename(shown)), encoding="utf-8").read()
    for want in ("Connection check: ", "UTC, unreachable: Cannot reach the game server",
                 "Connection check, target: Game entrance 127.0.0.1:53310: refused"):
        if want not in text:
            fail("report %s lacks %r" % (os.path.basename(shown), want))
    ok("report %s has the last connection check" % os.path.basename(shown))
    log = open(os.path.join(logs, "mezeporta.log"), encoding="utf-8", errors="replace").read()
    if "connection check: unreachable" not in log:
        fail("mezeporta.log has no connection check result")
    ok("mezeporta.log has the connection check")


def scenario_report(game, state):
    logs = os.path.join(game, "Mezeporta", "logs")
    read = lambda name: open(os.path.join(logs, name), encoding="utf-8", errors="replace").read()
    game_log = read("game.log")
    if "game start: " not in game_log or "game process ended, exit code 0" not in game_log:
        fail("game.log has no start line or exit code: %r" % game_log[-600:])
    ok("game.log: the start command and 'game process ended, exit code 0'")
    browser_log = os.path.join(state, "browser-calls.log")
    before = open(browser_log).read() if os.path.exists(browser_log) else ""
    s = Session(os.path.join(game, "mezeporta-bin"))
    try:
        # hv6: the stand-in game ended at once, so the launcher says so.
        title = s.wait("""const e = document.querySelector('.hv-panel h2');
                          return e ? e.textContent.trim() : null;""", "the early-exit message", 30)
        detail = s.js("return document.querySelector('.hv-panel .hv-mono').textContent.trim();")
        if title != "The game closed right after it started" or "exit code 0" not in detail:
            fail("early-exit message %r / %r" % (title, detail))
        ok("early-exit message at start: %r (%s)" % (title, detail))
        if os.environ.get("SHOTS"):
            s.screenshot(os.path.join(os.environ["SHOTS"], "game-early-exit.png"))
        s.wait(CLICK_TEXT, "the message's Debug button", 10, ".hv-panel button", "Debug the next game start")
        s.wait(CLICK_TEXT, "the message's Save report button", 10, ".hv-panel button", "Save report")
        saved = s.wait("""const e = document.querySelector('.hv-panel .hv-block');
                          return e ? e.textContent.trim() : null;""", "the message's report path", 30)
        if not os.path.basename(saved).startswith("problem-report-"):
            fail("the message's Save report shows %r" % saved)
        s.wait(CLICK_TEXT, "the message's Close button", 10, ".hv-panel button", "Close")
        s.wait("return !document.querySelector('.hv-panel');", "the message to close", 10)
        if "launcher: noted" not in read("game.log"):
            fail("game.log does not say the message was seen")
        ok("message: Save report wrote %s, debug launch set, Close noted it in game.log" % os.path.basename(saved))
        login(s)
        # Visible: the element is there (hidden) while the login still runs,
        # whose end would switch the page away from Settings again.
        s.wait("""const e = document.querySelector("[data-controller-node='character-start']");
                  return !!(e && (e.offsetWidth || e.offsetHeight));""", "the character page", 90)
        time.sleep(1)
        s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Settings button", 10,
               "[data-controller-node='settings']", "")
        s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Advanced tab", 10,
               "[data-controller-node='settings-nav-advanced']", "")
        s.wait(CLICK_TEXT, "the Save report button", 20, "[data-controller-node='settings-hv-report-save']",
               "Save report")
        shown = s.wait("""const e = document.querySelector('.hv-report-path');
                          return e ? e.textContent.trim() : null;""", "the report's path on the page", 30)
        if os.environ.get("SHOTS"):
            s.screenshot(os.path.join(os.environ["SHOTS"], "settings-problem-report.png"))
        debug_label = s.js("""const e = document.querySelector("[data-controller-node='settings-hv-debug-launch']");
                              return e ? e.textContent.trim() : null;""")
        if not debug_label or not debug_label.endswith("\u2713"):
            fail("Settings' debug button: %r (should be on)" % debug_label)
        ok("Settings shows the debug launch on: %r" % debug_label)
        report_path = shown
        end = time.time() + 20
        while time.time() < end:
            if s.js("return !!document.querySelector(\"[data-controller-node='character-start']\")"):
                if s.js("""const e = document.querySelector("[data-controller-node='character-start']");
                           return !!(e.offsetWidth || e.offsetHeight);"""):
                    break
            s.js(CLICK_TEXT, "[data-controller-node='settings-nav-back'], [data-controller-node='settings']",
                 "Go back")
            time.sleep(1)
        calls = os.path.join(state, "proton-calls.log")
        before_calls = os.path.getsize(calls)
        start_through_proton(s, game, state, "debug launch")
        with open(calls) as f:
            f.seek(before_calls)
            chunk = f.read()
        if "WINEDEBUG +timestamp,+pid,+tid,+seh,+loaddll" not in chunk:
            fail("debug launch: Proton got %r" % [l for l in chunk.splitlines() if l.startswith("WINEDEBUG")])
        if "(debug launch: WINEDEBUG=" not in read("game.log"):
            fail("game.log does not mark the debug launch")
        game_call = chunk[chunk.index("ARGS runinprefix"):]
        got = [l[len("PROTONLOG "):].split("|") for l in game_call.splitlines() if l.startswith("PROTONLOG ")]
        want = ["1", os.path.realpath(logs), "hunsterverse"]
        if (not got or [got[0][0], os.path.realpath(got[0][1]), got[0][2]] != want) or "PROTON_LOG=1: Proton's output in steam-hunsterverse.log" not in read("game.log"):
            fail("debug launch: Proton log variables %r (want %r)" % (got, want))
        if "PROTONLOG ||" not in open(calls).read()[:before_calls]:
            fail("PROTON_LOG was set on a start that was not a debug launch")
        ok("debug launch: Proton got WINEDEBUG=+timestamp,+pid,+tid,+seh,+loaddll and PROTON_LOG=1 "
           "(log in the log folder, SteamGameId=hunsterverse); game.log says so")
    finally:
        s.close()
    shown = report_path
    reports = sorted(n for n in os.listdir(logs) if n.startswith("problem-report-") and n.endswith(".txt"))
    if not reports or os.path.basename(shown) != reports[-1]:
        fail("report file %r, page shows %r" % (reports, shown))
    text = read(reports[-1])
    for want in ("== System\n", "Launcher: ", "env MEZEPORTA_PROTON_CMD: ", "== Launcher settings\n",
                 "Wine prefix mode: ", "Server: Hunsterverse (127.0.0.1:", "== mezeporta.log", "login ok: ",
                 "starting the game: ", "proton", "== game.log", "game process ended, exit code 0",
                 "== Last game start (game.log)\n", "Verdict: ended early (within 60 s)", "== Game files in ",
                 "mhfo-hd.dll: ", "Mezeporta/bin/meze-deps.exe: "):
        if want not in text:
            fail("report lacks %r" % want)
    ok("report %s: system, settings, last game start, game files, launcher logs, game.log" % reports[-1])
    # Two opens: the early-exit message's Save report, then Settings'.
    end = time.time() + 10
    opened = []
    while time.time() < end:
        if os.path.exists(browser_log):
            opened = open(browser_log).read()[len(before):].split()
            if len(opened) >= 2:
                break
        time.sleep(0.3)
    if len(opened) != 2 or any(os.path.realpath(o) != os.path.realpath(logs) for o in opened):
        fail("Save report (message, then Settings) opened %r, not the log folder twice" % opened)
    ok("both Save report buttons opened the log folder (xdg-open %s)" % opened[-1])
    launcher_logs = [n for n in os.listdir(logs) if n.startswith("mezeporta") and n.endswith(".log")]
    if not 2 <= len(launcher_logs) <= 5:
        fail("launcher log files: %r" % launcher_logs)
    for name in os.listdir(logs):
        content = read(name)
        if "secret" in content:
            fail("the password is in %s: %r" % (name, [l for l in content.splitlines() if "secret" in l][:3]))
    ok("%d launcher log files (at most 5); the password is in none of %s" % (len(launcher_logs), sorted(os.listdir(logs))))


CANCEL_FILE = "dat/zz-cancel-test.pac"
ORIGINALS = {"mhfo-hd.dll": "original mhfo-hd\n", os.path.join("dat", "a.pac"): "original a.pac\n"}


def add_last_file(state):
    """Adds CANCEL_FILE (1 MiB, made-up bytes, new to the patch cache) to the
    "mods" slot, with content whose sha256 sorts after every other file of the
    slot: the wrapper's /check is sorted by hash and the launcher downloads in
    that order, so this file comes last, after the others are in tmp/."""
    slot = os.path.join(state, "slots", "mods")
    others = []
    for dirpath, _d, names in os.walk(slot):
        for n in names:
            full = os.path.join(dirpath, n)
            if os.path.relpath(full, slot) != os.path.normpath(CANCEL_FILE):
                others.append(sha(full))
    top = max(others)
    for i in range(100000):
        data = (b"cancel test %d\n" % i) * (1 << 16)
        if hashlib.sha256(data).hexdigest() > top:
            break
    path = os.path.join(slot, CANCEL_FILE)
    with open(path, "wb") as f:
        f.write(data)
    return path


def originals_only(game, what):
    """The game folder after a cancel: the original files (the run had already
    put them back before downloading), nothing of the cancelled patch."""
    for rel, text in ORIGINALS.items():
        with open(os.path.join(game, rel)) as f:
            got = f.read()
        if got != text:
            fail("%s: %s is %r, expected the original file (half-patched folder)" % (what, rel, got[:40]))
    for rel in ("hvmods.dll", CANCEL_FILE):
        if os.path.exists(os.path.join(game, rel)):
            fail("%s: %s of the cancelled patch is in the game folder (size %d)"
                 % (what, rel, os.path.getsize(os.path.join(game, rel))))
    if os.path.exists(os.path.join(game, "tmp")):
        fail("%s: tmp/ left in the game folder" % what)


def start_game(s, state, what):
    """Start (no patch dialog clicked); the stand-in Proton records the call and
    exits at once, like a game that was closed; the launcher closes too."""
    calls = os.path.join(state, "proton-calls.log")
    before = os.path.getsize(calls) if os.path.exists(calls) else 0
    s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Start button (%s)" % what, 30,
           "[data-controller-node='character-start']", "")
    end = time.time() + 60
    while time.time() < end:
        if os.path.exists(calls):
            with open(calls) as f:
                f.seek(before)
                if "END" in f.read():
                    ok("%s: the game started (stand-in Proton called) and exited" % what)
                    return
        time.sleep(0.5)
    fail("%s: the game was not started" % what)


JAPANESE_FILES = ("dat/localize-dat/localize-jpn-mhfpac.bin", "dat/localize-dat/localize-jpn-mhfinf.bin",
                  "dat/localize-dat/localize-jpn-mhfdat.bin", "dat/localize-dat/localize-jpn-mhfsqd.bin",
                  "dat/localize-dat/localize-jpn-mhfrcc.bin")
LANG_INI = "[SCREEN]\r\nBRIGHT=0\r\n; kept comment\r\n[SOUND]\r\nSOUND_SE=7\r\n"


def store_locale(game, value=None):
    """The launcher's own locale in Mezeporta/config.json (set it with value)."""
    path = os.path.join(game, "Mezeporta", "config.json")
    with open(path) as f:
        cfg = json.load(f)
    if value is not None:
        cfg["locale"] = value
        with open(path, "w") as f:
            json.dump(cfg, f, indent=2)
    return cfg.get("locale")


def wait_file(path, want, what, timeout=20):
    end = time.time() + timeout
    got = None
    while time.time() < end:
        if os.path.exists(path):
            with open(path, "rb") as f:
                got = f.read()
            if got == want:
                return
        time.sleep(0.3)
    fail("%s: %s is %r, expected %r" % (what, os.path.basename(path), got, want))


def close_early_exit(s, what):
    """The stand-in game ends at once, so the next launcher start shows hv6's
    early-exit message; close it (its last button, Close in any locale) so the
    screenshots show what is under it."""
    s.wait("""const p = document.querySelector('.hv-panel[role=dialog] h2');
              if (!p) return false;
              const b = [...p.closest('.hv-panel').querySelectorAll('button')].pop();
              b.click(); return true;""", "the early-exit message (%s)" % what, 30)
    s.wait("return !document.querySelector('.hv-panel[role=dialog] h2');", "the message to close", 10)


def scenario_lang(game, state):
    """hv11: the game language question before the first start (hv_lang.rs).
    Without the Japanese files nothing is asked or written; with them Start
    asks "Game language / ゲームの言語", 日本語 writes mhf.ini [LOCALIZATION]
    LANGUAGE=2 (every other line kept) and hvmods-lang.dat "HVL1"+1, the
    launcher turns Japanese, and the game starts; the next start asks
    nothing; Settings, Game language back to English writes 0 and "HVL1"+0."""
    exe = os.path.join(game, "mezeporta-bin")
    ini = os.path.join(game, "mhf.ini")
    dat = os.path.join(game, "hvmods-lang.dat")
    locale_before = store_locale(game)
    with open(ini, "wb") as f:
        f.write(LANG_INI.encode())
    for p in [dat] + [os.path.join(game, r) for r in JAPANESE_FILES]:
        if os.path.exists(p):
            os.remove(p)
    try:
        s = Session(exe)
        try:
            login(s)
            start_game(s, state, "no Japanese files")
        finally:
            s.close()
        if open(ini, "rb").read() != LANG_INI.encode() or os.path.exists(dat):
            fail("no Japanese files: mhf.ini or hvmods-lang.dat written")
        ok("no Japanese files: no question, mhf.ini unchanged, no hvmods-lang.dat")

        for rel in JAPANESE_FILES:
            os.makedirs(os.path.dirname(os.path.join(game, rel)), exist_ok=True)
            with open(os.path.join(game, rel), "wb") as f:
                f.write(b"stand-in Japanese text\n")
        calls = os.path.join(state, "proton-calls.log")
        before = os.path.getsize(calls) if os.path.exists(calls) else 0
        s = Session(exe)
        try:
            login(s)
            close_early_exit(s, "before the question")
            s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Start button", 60,
                   "[data-controller-node='character-start']", "")
            title = s.wait("""const b = document.querySelector("[data-hv-game-language='ja']");
                              if (!b || !(b.offsetWidth || b.offsetHeight)) return null;
                              return document.querySelector('.launcher-dialog-info-panel').innerText;""",
                           "the game language question", 30)
            if "Game language / ゲームの言語" not in title or "ゲームの言語を選んでください" not in title:
                fail("question text %r" % title)
            time.sleep(1)
            if os.path.exists(calls) and os.path.getsize(calls) != before:
                fail("the game started before the question was answered")
            ok("first start: the question is shown (%r) and the game waits" % title.splitlines()[0])
            if os.environ.get("SHOTS"):
                s.screenshot(os.path.join(os.environ["SHOTS"], "game-language-question.png"))
            s.js(CLICK_TEXT, "[data-hv-game-language='ja']", "日本語")
            end = time.time() + 60
            while time.time() < end:
                with open(calls) as f:
                    f.seek(before)
                    if "END" in f.read():
                        break
                time.sleep(0.5)
            else:
                fail("日本語: the game was not started")
        finally:
            s.close()
        want = LANG_INI + "[LOCALIZATION]\r\nLANGUAGE=2\r\n"
        wait_file(ini, want.encode(), "日本語")
        wait_file(dat, b"HVL1\x01", "日本語")
        if store_locale(game) != "jp":
            fail("日本語: launcher locale is %r, expected jp" % store_locale(game))
        ok("日本語: mhf.ini LANGUAGE=2 added (other lines kept), hvmods-lang.dat HVL1+1, launcher locale jp, game started")

        s = Session(exe)
        try:
            login(s)
            start_game(s, state, "second start (answered)")
        finally:
            s.close()

        s = Session(exe)
        try:
            login(s)
            s.wait("return !!document.querySelector(\"[data-controller-node='character-start']\")", "the character page", 90)
            close_early_exit(s, "before Settings")
            s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Settings button", 10,
                   "[data-controller-node='settings']", "")
            s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Settings tab", 10,
                   "[data-controller-node='settings-nav-settings']", "")
            label = s.wait("""const e = document.querySelector("[data-controller-node='settings-hv-game-language']");
                              return e && !e.disabled ? e.textContent.trim() : null;""", "the Game language setting", 20)
            if label != "日本語":
                fail("Game language setting shows %r, expected 日本語" % label)
            s.js("document.querySelector(\"[data-controller-node='settings-hv-game-language']\").scrollIntoView({block: 'center'});")
            s.js("document.querySelector(\"[data-controller-node='settings-hv-game-language']\").click();")
            s.wait(CLICK_TEXT, "the English option", 10, ".settings-dropdown-option", "English")
            wait_file(ini, (LANG_INI + "[LOCALIZATION]\r\nLANGUAGE=0\r\n").encode(), "Settings, English")
            wait_file(dat, b"HVL1\x00", "Settings, English")
            s.wait("""const e = document.querySelector("[data-controller-node='settings-hv-game-language']");
                      return e && e.textContent.trim() === 'English';""", "the setting showing English", 10)
            if os.environ.get("SHOTS"):
                s.wait("return !document.querySelector('.launcher-loading');", "the loading screen to go", 30)
                time.sleep(1)
                s.screenshot(os.path.join(os.environ["SHOTS"], "settings-game-language.png"))
        finally:
            s.close()
        ok("Settings, Game language: showed 日本語; English writes LANGUAGE=0 and HVL1+0")
    finally:
        for p in [dat] + [os.path.join(game, r) for r in JAPANESE_FILES]:
            if os.path.exists(p):
                os.remove(p)
        with open(ini, "wb") as f:
            f.write(LANG_INI.encode())
        store_locale(game, locale_before or "en")


def scenario_cancel(game, state):
    """The owner's report (2026-11-23): choose the pre-release, Cancel its
    update, start the game anyway, close it back to the launcher; from then on
    every update failed at once until the launcher was restarted (Windows: the
    game ran inside the launcher's process; WebDriver cannot follow a window
    reopened in the same process, so here the launcher closes with the game
    and opens again). Then the update cancelled while it downloads, and the
    login after that."""
    exe = os.path.join(game, "mezeporta-bin")
    stall, stalled = os.path.join(state, "stall"), os.path.join(state, "stalled")
    # Start from Stable, as a player who never tried the pre-release (the
    # account's choice set the way the website does).
    with open(os.path.join(state, "channel"), "w") as f:
        f.write("stable\n")
    with open(os.path.join(state, "eligible"), "w") as f:
        f.write("no\n")
    add_last_file(state)
    s = Session(exe)
    try:
        login(s)
        end = time.time() + 90
        while time.time() < end and not s.js("return !!document.querySelector('.hv-chip')"):
            s.js(CLICK_TEXT, "button", "Install")  # Stable, if the folder holds something else
            time.sleep(0.5)
        chip(s, "Patch: Stable v1.30", "start of the cancel scenario")
        files_are(game, os.path.join(state, "stable"), extra_absent=["hvmods.dll", CANCEL_FILE])
        ok("game folder holds the stable patch")

        # 1. Choose the pre-release; Cancel its update dialog and start the game anyway.
        open_panel(s)
        s.wait(CLICK_TEXT, "the mods choice", 10, ".hv-panel .hv-choices button", "Pre-release mods")
        s.wait("return !!document.querySelector('.hv-confirm')", "the pre-release explanation", 20)
        s.wait(CLICK_TEXT, "I understand", 10, ".hv-confirm button", "I understand")
        s.wait(CLICK_TEXT, "the update dialog's Cancel", 60, "dialog button", "Cancel")
        ok("pre-release chosen; the Server Updates dialog cancelled")
        files_are(game, os.path.join(state, "stable"), extra_absent=["hvmods.dll", CANCEL_FILE])
        ok("game folder still holds the stable patch: the game starts on a complete file set")
        start_game(s, state, "after the cancelled update")
    finally:
        s.close()

    # 2. The game closed, the launcher again. Log in: the update is offered;
    # Install, and Cancel while its last file downloads (the fake server
    # stalls it).
    s = Session(exe)
    try:
        with open(stall, "w") as f:
            f.write("/prerelease/mods/" + CANCEL_FILE + "\n")
        if os.path.exists(stalled):
            os.remove(stalled)
        login(s)
        install_patch_dialog(s, "back from the game")
        end = time.time() + 60
        while time.time() < end and not os.path.exists(stalled):
            time.sleep(0.2)
        if not os.path.exists(stalled):
            fail("the download of %s never started" % CANCEL_FILE)
        time.sleep(1)  # the first half is written to tmp/
        s.wait(CLICK_TEXT, "the patcher's Cancel", 10, "button", "Cancel")
        s.wait("return !!document.querySelector('#username_input') && "
               "!!document.querySelector('#username_input').offsetWidth", "the login page after the cancel", 20)
        ok("update cancelled during the last file's download; back on the login page")
        time.sleep(4)  # a run that ignored the cancel would move files now
        os.remove(stall)
        originals_only(game, "after the cancel")
        ok("after the cancel: no tmp/, nothing of the cancelled patch moved in; "
           "the game folder holds the original game files")

        # 3. Log in again: the update is offered again and installs completely.
        login(s)
        install_patch_dialog(s, "after the cancel")
        chip(s, "Patch: Pre-release mods v1.31-pre2", "after the cancel")
        files_are(game, os.path.join(state, "slots", "mods"))
        ok("next login patched normally: the game folder holds the whole mods patch (%s included)" % CANCEL_FILE)
    finally:
        s.close()


def set_style(game, style):
    """Sets the launcher style; returns the previous one (1, classic, if unset)."""
    path = os.path.join(game, "Mezeporta", "config.json")
    with open(path) as f:
        cfg = json.load(f)
    before = cfg.get("style", 1)
    cfg["style"] = style
    with open(path, "w") as f:
        json.dump(cfg, f, indent=2)
    return before


def launcher_pids(exe):
    pids = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            target = os.readlink("/proc/%s/exe" % pid)
        except OSError:
            continue
        if target.replace(" (deleted)", "") == exe:
            pids.append(int(pid))
    return pids


def scenario_update(game, state):
    exe = os.path.join(game, "mezeporta-bin")
    release = os.path.join(state, "release")
    good = os.path.join(release, "mezeporta-bin")
    before = sha(exe)
    # Serve a tampered binary first: the signature in latest.json is for the good one.
    os.rename(good, good + ".good")
    with open(good + ".good", "rb") as f:
        data = bytearray(f.read())
    data[len(data) // 2] ^= 0xFF
    with open(good, "wb") as f:
        f.write(data)
    s = Session(exe)
    try:
        s.wait("const e = document.querySelector('.hv-update-bar'); return e ? e.textContent : null;",
               "the update bar", 60)
        text = s.js(TEXT_OF, ".hv-update-bar strong")
        if text != "Launcher update " + NEXT_VERSION:
            fail("update bar says %r" % text)
        ok("update bar offers %s, %s" % (NEXT_VERSION, s.js(TEXT_OF, ".hv-update-bar span").strip("() ")))
        pids = launcher_pids(exe)
        if len(pids) != 1:
            fail("expected one launcher process, found %s" % pids)
        s.wait(CLICK_TEXT, "Update and restart", 10, ".hv-update-bar button", "Update and restart")
        err = s.wait("const e = document.querySelector('.hv-update-bar .hv-error'); return e ? e.textContent : null;",
                     "the refusal of the tampered file", 60)
        if "signature" not in err or sha(exe) != before or os.path.exists(exe + ".new"):
            fail("tampered update: %r, binary changed: %s" % (err, sha(exe) != before))
        ok("tampered download refused (%s), launcher file unchanged" % err.strip())

        os.replace(good + ".good", good)
        s.js(CLICK_TEXT, ".hv-update-bar button", "Update and restart")
        end = time.time() + 120
        while time.time() < end and not same(exe, good):
            time.sleep(0.5)
        if not same(exe, good):
            fail("the launcher file was not replaced")
        ok("signed update installed: the launcher file is now the %s build" % NEXT_VERSION)
        # The new binary removes <exe>.old at start-up: proof that it runs.
        end = time.time() + 60
        while time.time() < end and os.path.exists(exe + ".old"):
            time.sleep(0.5)
        if os.path.exists(exe + ".old"):
            fail("mezeporta-bin.old still there: the new launcher did not start")
        now = launcher_pids(exe)
        if now != pids:
            fail("launcher processes before %s, after %s (exec should keep the PID)" % (pids, now))
        ok("restarted in place (same PID %d, exec), the new launcher started and removed the old file" % pids[0])
        # The new launcher's window loads and checks for updates again (now up to date).
        log = os.path.join(state, "requests.log")
        end = time.time() + 60
        while time.time() < end:
            with open(log) as f:
                if sum(" GET /latest.json 200" in line for line in f) >= 2:
                    break
            time.sleep(0.5)
        else:
            fail("the restarted launcher did not check latest.json again")
    finally:
        s.close()


# --- hv11: the server list's Add / Edit / Remove dialog ----------------------

SERVER_DIALOG_OPEN = "return !!document.querySelector('[data-hv-server-dialog]');"
SERVER_DIALOG_CLOSED = "return !document.querySelector('[data-hv-server-dialog]');"
# Readable on the parchment: light labels on the dark panel (hv10's labels had
# the parchment's own colour).
SERVER_DIALOG_READABLE = """
const panel = document.querySelector('[data-hv-server-dialog]');
const label = panel && panel.querySelector('.hv-server-label');
if (!panel || !label) return null;
const rgb = (t) => (t.match(/[\\d.]+/g) || []).map(Number);
const [r, g, b] = rgb(getComputedStyle(label).color);
const bg = rgb(getComputedStyle(panel).backgroundColor);
const alpha = bg.length > 3 ? bg[3] : 1;
const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
const bgLum = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255;
return {lum, bgLum, alpha, labels: [...panel.querySelectorAll('.hv-server-label')].map(e => e.textContent.trim().replace(/\\s+/g, ' '))};
"""
SERVER_FIELDS = """
const v = (id) => { const e = document.getElementById(id); return e ? {value: e.value, disabled: e.disabled, placeholder: e.placeholder} : null; };
return {name: v('hv-server-name'), address: v('hv-server-address'), launcherPort: v('hv-server-launcher-port'),
        gamePort: v('hv-server-game-port'),
        hint: (document.querySelector('[data-hv-server-mode-hint]') || {}).textContent,
        restore: !!document.querySelector('[data-hv-server-restore]'),
        remove: !!document.querySelector('[data-hv-server-remove]')};
"""
# Fluent puts invisible isolation marks (U+2068, U+2069) around { $name }.
SERVER_ERROR = """
const e = document.querySelector('[data-hv-server-error]');
const text = e ? e.textContent.replace(/[\u2068\u2069]/g, '').trim() : '';
if (e && arguments.length && !text.includes(arguments[0])) return null;
return e && (e.offsetWidth || e.offsetHeight) ? text : null;
"""
# The launcher is ready: its "Now loading" overlay is gone (screenshots taken
# before that show only the overlay).
LAUNCHER_READY = """
const l = document.querySelector('.launcher-loading');
return !!document.querySelector('[data-hv-edit-current-server]') && !(l && (l.offsetWidth || l.offsetHeight));
"""
PICK_LOCAL = """
const [name, gear] = arguments;
for (const b of document.querySelectorAll("[data-controller-node^='server-local-main-']")) {
  if (b.textContent.trim() !== name) continue;
  const node = b.getAttribute('data-controller-node');
  const target = gear ? document.querySelector("[data-controller-node='" + node.replace('-main-', '-gear-') + "']") : b;
  if (target) { target.click(); return true; }
}
return false;
"""


def read_config(game):
    with open(os.path.join(game, "Mezeporta", "config.json")) as f:
        return json.load(f)


def wait_config(game, check, what, timeout=15):
    end = time.time() + timeout
    cfg = None
    while time.time() < end:
        try:
            cfg = read_config(game)
            if check(cfg):
                return cfg
        except (OSError, ValueError):
            pass
        time.sleep(0.3)
    fail("config.json: %s (endpoints %r, current %r)" % (
        what, [(e.get("name"), e.get("url")) for e in (cfg or {}).get("endpoints", [])],
        (cfg or {}).get("current_endpoint", {}).get("name")))


def open_picker(s):
    s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the server picker", 10,
           "[data-controller-node='server']", "")
    s.wait("return !!document.querySelector(\"[data-controller-node='server-add']\").offsetParent;", "the open picker", 10)


def server_error(s, what):
    got = s.wait(SERVER_ERROR, "the message for %s" % what, 10)
    return got


def type_server(s, **fields):
    ids = {"name": "hv-server-name", "address": "hv-server-address",
           "launcher_port": "hv-server-launcher-port", "game_port": "hv-server-game-port"}
    for key, value in fields.items():
        if not s.js(TYPE, "#" + ids[key], value):
            fail("no %s box in the server dialog" % key)


def click_dialog(s, text, what):
    s.wait(CLICK_TEXT, what, 10, "dialog button", text)


def servers_flow(s, game, style, shots):
    tag = "classic" if style == 1 else "ps4"
    gp = read_config(game)["endpoints"][0]["launcherPort"]

    # Edit the selected server (Hunsterverse) from the gear beside Server Selection.
    s.wait(LAUNCHER_READY, "the launcher to finish loading", 90)
    time.sleep(1)
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-0-login-edit-button.png" % tag))
    s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Edit button beside Server Selection", 90,
           "[data-hv-edit-current-server]", "")
    s.wait(SERVER_DIALOG_OPEN, "the edit dialog", 10)
    look = s.wait(SERVER_DIALOG_READABLE, "the dialog's labels", 10)
    if look["lum"] < 0.75 or look["alpha"] < 0.5 or look["bgLum"] > 0.3:
        fail("%s: labels not readable: %r" % (tag, look))
    want = ["Name", "Address (IP or host name)", "Launcher Port", "Game Port", "Sign-in:"]
    if [l.split(" (kept")[0] for l in look["labels"]] != want:
        fail("%s: labels %r, expected %r" % (tag, look["labels"], want))
    f = s.js(SERVER_FIELDS)
    if not (f["name"]["value"] == "Hunsterverse" and f["name"]["disabled"] and f["restore"] and not f["remove"]):
        fail("%s: Hunsterverse entry: name kept, Restore and no Remove expected: %r" % (tag, f))
    if "API: via the server's launcher service" not in (f["hint"] or ""):
        fail("%s: toggle hint %r" % (tag, f["hint"]))
    ok("%s: Edit on the selected server; light labels on the dark panel (%r); Hunsterverse: name fixed, Restore defaults, no Remove"
       % (tag, look["labels"]))
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-1-edit-hunsterverse.png" % tag))
    s.js(CLICK_TEXT, "[data-hv-server-restore]", "")
    f = s.wait("const f = (" + "() => {" + SERVER_FIELDS + "})(); return f.address.value === 'frontier-server.hunsterverse.net' ? f : null;",
               "Restore defaults", 10)
    if (f["launcherPort"]["value"], f["gamePort"]["value"]) != ("8080", "53310"):
        fail("%s: Restore defaults ports %r" % (tag, f))
    ok("%s: Restore defaults fills frontier-server.hunsterverse.net, 8080, 53310 (not saved: Cancel)" % tag)
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-2-hunsterverse-restored.png" % tag))
    click_dialog(s, "Cancel", "Cancel")
    s.wait(SERVER_DIALOG_CLOSED, "the dialog to close", 10)
    if read_config(game)["endpoints"][0]["url"] != "127.0.0.1":
        fail("%s: Cancel saved the restored address" % tag)

    # Add: the messages, then a good server.
    open_picker(s)
    s.wait(CLICK_TEXT, "Add Server", 10, "[data-controller-node='server-add']", "Add Server")
    s.wait(SERVER_DIALOG_OPEN, "the add dialog", 10)
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-3-add-empty.png" % tag))
    click_dialog(s, "Add", "the Add button")
    checks = [
        ({}, "Enter a name for the server."),
        ({"name": "Hunsterverse"}, 'You already have a server named "Hunsterverse"'),
        ({"name": "Test server"}, "Enter the server's address"),
        ({"address": "local host"}, "Not a valid address"),
        ({"address": "localhost:9000"}, "Put the port in the Launcher port box"),
        ({"address": "localhost", "launcher_port": "80a"}, "The launcher port must be a number"),
        ({"launcher_port": str(gp), "game_port": "70000"}, "The game port must be a number"),
    ]
    for fields, want_msg in checks:
        type_server(s, **fields)
        click_dialog(s, "Add", "the Add button")
        s.wait(SERVER_ERROR, "the message %r" % want_msg, 10, want_msg)
        if want_msg == "The launcher port must be a number" and shots:
            s.screenshot(os.path.join(shots, "servers-%s-4-add-message.png" % tag))
    ok("%s: Add shows each message on the panel (no name, name taken, no address, bad address, port in the address, bad ports)" % tag)
    # The switch changes only this server, and its hint and default port.
    s.js(CLICK_TEXT, "[data-hv-server-mode-toggle]", "")
    f = s.wait("const f = (() => {" + SERVER_FIELDS + "})(); return f.hint.includes('SignV1') ? f : null;", "the SignV1 hint", 10)
    if f["launcherPort"]["placeholder"] != "53312":
        fail("%s: SignV1 launcher port placeholder %r" % (tag, f["launcherPort"]["placeholder"]))
    if read_config(game)["launcher_prefs"].get("serverMode") != "api":
        fail("%s: the dialog's switch changed the launcher-wide Server Mode" % tag)
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-5-add-signv1.png" % tag))
    s.js(CLICK_TEXT, "[data-hv-server-mode-toggle]", "")
    type_server(s, game_port="")
    click_dialog(s, "Add", "the Add button")
    s.wait(SERVER_DIALOG_CLOSED, "the dialog to close after Add", 10)
    cfg = wait_config(game, lambda c: any(e.get("name") == "Test server" for e in c.get("endpoints", []))
                      and c.get("current_endpoint", {}).get("name") == "Test server", "Test server added and selected")
    new = [e for e in cfg["endpoints"] if e["name"] == "Test server"][0]
    if (new["url"], new["launcherPort"], new["gamePort"], new["serverMode"]) != ("localhost", gp, 53310, "api"):
        fail("%s: saved %r" % (tag, new))
    if cfg["launcher_prefs"].get("serverMode") != "api":
        fail("%s: launcher-wide Server Mode changed to %r" % (tag, cfg["launcher_prefs"].get("serverMode")))
    ok("%s: switch to SignV1 shows its hint and port 53312 and leaves Settings' Server Mode; added Test server "
       "(localhost, %d, empty game port -> 53310) and selected it" % (tag, gp))

    # Edit the selected server: rename and a port; it stays selected.
    s.wait(LAUNCHER_READY, "the launcher to load the new server", 60)
    s.wait(CLICK_TEXT.replace("e.textContent.trim().startsWith(text)", "true"), "the Edit button", 20,
           "[data-hv-edit-current-server]", "")
    s.wait(SERVER_DIALOG_OPEN, "the edit dialog", 10)
    f = s.js(SERVER_FIELDS)
    if f["name"]["value"] != "Test server" or f["name"]["disabled"] or not f["remove"] or f["restore"]:
        fail("%s: editing Test server: %r" % (tag, f))
    type_server(s, name="Test server 2", game_port="54001")
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-6-edit.png" % tag))
    click_dialog(s, "Save", "the Save button")
    s.wait(SERVER_DIALOG_CLOSED, "the dialog to close after Save", 10)
    cfg = wait_config(game, lambda c: [e.get("name") for e in c.get("endpoints", [])] == ["Hunsterverse", "Test server 2"]
                      and c.get("current_endpoint", {}).get("name") == "Test server 2", "renamed and still selected")
    if cfg["endpoints"][1]["gamePort"] != 54001:
        fail("%s: game port not saved: %r" % (tag, cfg["endpoints"][1]))
    ok("%s: Edit renamed the selected server and its game port (54001); it stays selected" % tag)

    # Select Hunsterverse, then the gear of Test server 2 in the picker: the
    # picker leaves the selected server out, so before hv11 this gear opened
    # the list's first entry (Hunsterverse) instead.
    open_picker(s)
    if not s.js(PICK_LOCAL, "Hunsterverse", False):
        fail("%s: Hunsterverse not in the picker" % tag)
    wait_config(game, lambda c: c.get("current_endpoint", {}).get("name") == "Hunsterverse", "Hunsterverse selected")
    open_picker(s)
    if not s.js(PICK_LOCAL, "Test server 2", True):
        fail("%s: no gear for Test server 2" % tag)
    s.wait(SERVER_DIALOG_OPEN, "the edit dialog from the picker", 10)
    f = s.js(SERVER_FIELDS)
    if f["name"]["value"] != "Test server 2":
        fail("%s: the picker's gear opened %r, not Test server 2" % (tag, f["name"]["value"]))
    ok("%s: the picker's gear edits that server (Test server 2), not the list's first" % tag)

    # Remove asks first.
    s.js(CLICK_TEXT, "[data-hv-server-remove]", "")
    q = s.wait(TEXT_OF, "the remove question", 10, "[data-hv-server-remove-question]").replace("\u2068", "").replace("\u2069", "")
    if 'Remove "Test server 2" from your server list?' not in q:
        fail("%s: remove question %r" % (tag, q))
    if shots:
        s.screenshot(os.path.join(shots, "servers-%s-7-remove-confirm.png" % tag))
    s.js(CLICK_TEXT, "[data-hv-server-remove-keep]", "")
    s.wait("return !!document.getElementById('hv-server-name');", "the form again after No", 10)
    if len(read_config(game)["endpoints"]) != 2:
        fail("%s: No removed the server" % tag)
    s.js(CLICK_TEXT, "[data-hv-server-remove]", "")
    s.wait(CLICK_TEXT, "Yes, remove", 10, "[data-hv-server-remove-confirm]", "")
    s.wait(SERVER_DIALOG_CLOSED, "the dialog to close after Remove", 10)
    wait_config(game, lambda c: [e.get("name") for e in c.get("endpoints", [])] == ["Hunsterverse"]
                and c.get("current_endpoint", {}).get("name") == "Hunsterverse", "Test server 2 removed, Hunsterverse kept")
    ok("%s: Remove asks (No keeps it), Yes removes it; Hunsterverse stays selected" % tag)


def scenario_servers(game, state):
    """hv11: the server dialog. In both looks: Edit beside Server Selection
    opens the selected server (Hunsterverse: name fixed, Restore defaults to
    the host name, no Remove), labels light on the dark panel; Add shows a
    message for each mistake on the panel; the API/SignV1 switch changes
    only the server; a server is added, selected, renamed (stays selected),
    edited from the picker's gear (the right one), and removed after the
    question. The list saved by the run before (and the test's
    installer-style entry) loads at each start. Screenshots with SHOTS."""
    exe = os.path.join(game, "mezeporta-bin")
    shots = os.environ.get("SHOTS")
    before_style = None
    for style in (1, 3):
        prev = set_style(game, style)
        before_style = prev if before_style is None else before_style
        s = Session(exe)
        try:
            servers_flow(s, game, style, shots)
        finally:
            s.close()
    set_style(game, before_style)
    # Saved lists load: the list as left above, plus an entry as launchers
    # before hv11 saved it (no serverMode, port as in the installer).
    path = os.path.join(game, "Mezeporta", "config.json")
    cfg = read_config(game)
    cfg["endpoints"].append({"url": "10.0.0.5", "name": "Old entry", "launcherPort": 53312, "gamePort": 53310,
                             "version": "ZZ", "isRemote": False, "gameFolder": None})
    with open(path, "w") as f:
        json.dump(cfg, f, indent=2)
    s = Session(exe)
    try:
        s.wait(LAUNCHER_READY, "the launcher to finish loading", 90)
        open_picker(s)
        names = s.js("return [...document.querySelectorAll(\"[data-controller-node^='server-local-main-']\")].map(b => b.textContent.trim());")
        if names != ["Old entry"]:
            fail("picker after a restart shows %r, expected the old entry (Hunsterverse is selected)" % names)
        s.js(PICK_LOCAL, "Old entry", True)
        s.wait(SERVER_DIALOG_OPEN, "the old entry's dialog", 10)
        f = s.js(SERVER_FIELDS)
        if (f["address"]["value"], f["launcherPort"]["value"]) != ("10.0.0.5", "53312"):
            fail("old entry shows %r" % f)
        click_dialog(s, "Cancel", "Cancel")
        ok("after a restart: Hunsterverse selected, the entry saved without serverMode loads and opens")
    finally:
        s.close()


# hv12: a classic header taller than the 525 x 109 slot (src/hvHeader.js),
# and the launcher version and "<user>@<server> | Disconnect" in the footer
# (they were in the header beside the logo). The made-up header is 525 x 150,
# transparent but for an opaque block where a logo centred above the login
# form would be (x 164-376, all its height).
TALL_HEADER = (525, 150, (164, 0, 376, 150))
HEADER_PARTS = """
const r = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
const leaf = (start) => [...document.querySelectorAll('.launcher-content *')].find(
  (e) => e.children.length === 0 && e.offsetWidth && e.textContent.trim().startsWith(start));
const button = (text) => [...document.querySelectorAll('.launcher-content button')].find(
  (e) => e.offsetWidth && e.textContent.trim() === text);
return {
  header: r([...document.querySelectorAll('.launcher-content img')].find((e) => (e.getAttribute('src') || '').includes('tall-header'))),
  remember: r(leaf('Remember Me')),
  log: r([...document.querySelectorAll('.launcher-content div')].find((e) => e.offsetWidth && e.className.includes('bg-[#00000099]'))),
  start: r(button('START GAME')), settings: r(document.querySelector('.launcher-content .settings-btn')),
};
"""
# The footer: the version, the account line and Disconnect, everything else
# drawn in the bar (logos, status, Patch button, Settings, event badges), and
# any "release ver." or "Disconnect" text left outside the bar.
FOOTER_PARTS = """
const r = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
const vis = (e) => {
  if (!e) return false;
  for (let n = e; n && n !== document.documentElement; n = n.parentElement) {
    const st = getComputedStyle(n);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
  }
  const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0;
};
const one = (sel) => [...document.querySelectorAll(sel)].find(vis) || null;
const brand = one('.classic-footer-brand, .ps4-footer-brand');
const bar = brand && brand.parentElement;
const version = one('.hv-footer-version'), account = one('.hv-footer-account'), disconnect = one('.hv-footer-disconnect');
const mine = [version, account].filter(Boolean);
const others = bar ? [...bar.querySelectorAll('img, button, .classic-footer-status, .ps4-footer-tag')].filter(
  (e) => vis(e) && !mine.some((m) => m.contains(e) || e.contains(m))) : [];
let hit = false;
if (disconnect) {
  const b = disconnect.getBoundingClientRect();
  const t = document.elementFromPoint((b.left + b.right) / 2, (b.top + b.bottom) / 2);
  hit = !!t && disconnect.contains(t);
}
const outside = [...document.querySelectorAll('.launcher-content *')].filter((e) => e.children.length === 0 && vis(e)
  && /release ver\\.|Disconnect/.test(e.textContent) && !(bar && bar.contains(e))).map((e) => e.textContent.trim());
return {
  bar: r(bar), version: r(version), versionText: version && version.textContent.trim(), account: r(account),
  versionCut: !!version && (version.scrollWidth > version.clientWidth + 1 || (() => {
    const range = document.createRange(); range.selectNodeContents(version);
    return new Set([...range.getClientRects()].map((b) => Math.round(b.top))).size !== 1; })()),
  disconnect: r(disconnect), disconnectHit: hit, outside, win: [innerWidth, innerHeight],
  others: others.map((e) => ({ what: (typeof e.className === 'string' && e.className.split(' ')[0]) || e.getAttribute('src') || e.tagName, r: r(e) })),
};
"""


def png_rgba(path, width, height, block):
    """A PNG (standard library only): transparent, with an opaque red block."""
    import struct
    import zlib
    rows = b"".join(b"\x00" + b"".join(b"\xc8\x30\x30\xff" if block[0] <= x < block[2] and block[1] <= y < block[3]
                                        else b"\x00\x00\x00\x00" for x in range(width)) for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def overlaps(a, b):
    return a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1


def inside(a, b):
    return a[0] >= b[0] - 1 and a[1] >= b[1] - 1 and a[2] <= b[2] + 1 and a[3] <= b[3] + 1


def check_footer(s, where, character_page):
    """The version (and on the character page the account line) in the footer
    bar, inside the window, clear of each other and of everything else drawn
    there; nothing of them left in the header; Disconnect not cut off or
    covered."""
    f = s.js(FOOTER_PARTS)
    if f["outside"]:
        fail("%s: still outside the footer: %r" % (where, f["outside"]))
    win = [0, 0] + f["win"]
    mine = [("version", f["version"])] + ([("account line", f["account"])] if character_page else [])
    for name, box in mine:
        if not box:
            fail("%s: no %s in the footer" % (where, name))
        if not inside(box, f["bar"]) or not inside(box, win):
            fail("%s: %s %r outside the footer %r or the window" % (where, name, box, f["bar"]))
        for o in f["others"]:
            if overlaps(box, o["r"]):
                fail("%s: %s %r overlaps %s %r" % (where, name, box, o["what"], o["r"]))
    if f["versionCut"]:
        fail("%s: the version %r is cut off or wraps (%r)" % (where, f["versionText"], f["version"]))
    want = os.environ.get("NEW_VERSION")
    if not f["versionText"].startswith("release ver. ") or (want and f["versionText"] != "release ver. " + want):
        fail("%s: version %r" % (where, f["versionText"]))
    if character_page:
        if overlaps(f["version"], f["account"]):
            fail("%s: version %r overlaps the account line %r" % (where, f["version"], f["account"]))
        d = f["disconnect"]
        if not d or d[2] - d[0] < 20 or not inside(d, f["account"]) or not f["disconnectHit"]:
            fail("%s: Disconnect %r cut off or covered (account line %r)" % (where, d, f["account"]))
    ok("%s: %s in the footer, clear of %d other parts (%s); none left in the header"
       % (where, "version and account line" if character_page else "version", len(f["others"]),
          ", ".join(sorted({o["what"] for o in f["others"]}))))


def click_element(s, css):
    """A WebDriver click (fails when something else would get it)."""
    el = call("POST", "/session/%s/element" % s.id, {"using": "css selector", "value": css})
    call("POST", "/session/%s/element/%s/click" % (s.id, list(el.values())[0]), {})


def to_character_page(s):
    login(s)
    end = time.time() + 90
    while time.time() < end and not s.js("return !!document.querySelector('.hv-footer-disconnect')"):
        s.js(CLICK_TEXT, "button", "Install")
        time.sleep(0.5)
    s.wait("return document.querySelectorAll('.classic-event-badge-button, .ps4-event-badge-button').length >= %d"
           % len(HV_BADGES), "the %d event badges of the fixture (test-e2e.sh)" % len(HV_BADGES), 30)
    time.sleep(2)  # the character card's fade-in and the badges' pop-in


def disconnect(s, where):
    click_element(s, ".hv-footer-disconnect")
    s.wait("const e = document.querySelector('#username_input'); return !!e && e.offsetWidth > 0",
           "the login page after Disconnect", 30)
    ok("%s: Disconnect (clicked) goes back to the login page" % where)


def drawn_block(header):
    """Where the block is drawn in the header <img> (object-fit: contain)."""
    w, h, (x0, y0, x1, y1) = TALL_HEADER
    rw, rh = header[2] - header[0], header[3] - header[1]
    s = min(rw / w, rh / h)
    left, top = header[0] + (rw - w * s) / 2, header[1] + (rh - h * s) / 2
    return [left + x0 * s, top + y0 * s, left + x1 * s, top + y1 * s]


def scenario_header(game, state):
    """hv12: a 525 x 150 classic header. Login page: shown at its own size,
    the log box still there (at least 40 px) between Remember Me and
    Configure Settings. Character page: scaled into the 109 px slot, START
    GAME clear of Configure Settings. In both looks, on both pages: the
    version (and the account line) in the footer, clear of everything there
    (the 8 event badges of e2e/events-current.json, which test-e2e.sh puts
    in place, too); Disconnect, clicked, goes back to the login page.
    Screenshots with SHOTS."""
    w, h, block = TALL_HEADER
    folder = os.path.join(state, "img", "ClientImages", "hv", "headers")
    os.makedirs(folder, exist_ok=True)
    png_rgba(os.path.join(folder, "tall-header.png"), w, h, block)
    with open(os.path.join(state, "launcher.json"), "w") as f:
        json.dump({"banners": [], "messages": [], "links": [],
                   "headers": {"zz": "/ClientImages/hv/headers/tall-header.png"}}, f)
    shots = os.environ.get("SHOTS")
    before = set_style(game, 1)
    s = Session(os.path.join(game, "mezeporta-bin"))
    try:
        s.wait("return !!document.querySelector('#username_input')", "the login form", 90)
        p = s.wait("const p = (() => {%s})(); return p.header && p.header[3] - p.header[1] > 0 ? p : null;" % HEADER_PARTS,
                   "the tall header", 30)
        if shots:
            screenshot(s, shots, "header-tall-login.png")
        size = (round(p["header"][2] - p["header"][0]), round(p["header"][3] - p["header"][1]))
        if size != (w, h):
            fail("login page: header shown %dx%d, expected its own size %dx%d" % (size + (w, h)))
        if not (p["remember"][3] <= p["log"][1] and p["log"][3] - p["log"][1] >= 40 and p["log"][3] <= p["settings"][1]):
            fail("login page: Remember Me %r, log box %r, Configure Settings %r" % (p["remember"], p["log"], p["settings"]))
        ok("login page: header %dx%d, log box %d px above Configure Settings" % (size + (round(p["log"][3] - p["log"][1]),)))
        check_footer(s, "classic login page", False)
        to_character_page(s)
        p = s.wait("const p = (() => {%s})(); return p.start && p.header && p.header[3] - p.header[1] < %d ? p : null;"
                   % (HEADER_PARTS, h), "the character page with the header in its slot", 30)
        if shots:
            screenshot(s, shots, "header-tall-character.png")
        size = (round(p["header"][2] - p["header"][0]), round(p["header"][3] - p["header"][1]))
        if size != (w, 109):
            fail("character page: header %dx%d, expected %dx109" % (size + (w,)))
        if p["start"][3] > p["settings"][1]:
            fail("character page: START GAME %r runs into Configure Settings %r" % (p["start"], p["settings"]))
        ok("character page: header scaled into 525x109, START GAME above Configure Settings")
        check_footer(s, "classic character page", True)
        disconnect(s, "classic")
    finally:
        s.close()
    set_style(game, 3)
    s = Session(os.path.join(game, "mezeporta-bin"))
    try:
        s.wait("return !!document.querySelector('#username_input')", "the login form (PS4)", 90)
        time.sleep(2)
        check_footer(s, "PS4 login page", False)
        to_character_page(s)
        if shots:
            screenshot(s, shots, "header-ps4-character.png")
        check_footer(s, "PS4 character page", True)
        disconnect(s, "PS4")
    finally:
        s.close()
        set_style(game, before)
        os.remove(os.path.join(state, "launcher.json"))


def main():
    scenario, game, state = sys.argv[1:4]
    if scenario == "events":
        shots = os.path.abspath(sys.argv[4]) if len(sys.argv) > 4 else None
        return scenario_events(os.path.abspath(game), os.path.abspath(state), shots)
    {"patch": scenario_patch, "proton": scenario_proton, "cancel": scenario_cancel,
     "report": scenario_report, "ping": scenario_ping, "update": scenario_update,
     "lang": scenario_lang, "servers": scenario_servers, "header": scenario_header}[scenario](os.path.abspath(game), os.path.abspath(state))


if __name__ == "__main__":
    main()
