// Unit tests of src/hvServers.js (hv11: the server list's Add / Edit / Remove).
//   node --test hunsterverse/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import {
  HUNSTERVERSE_DEFAULT_ADDRESS,
  HUNSTERVERSE_SERVER_NAME,
  addressProblem,
  cleanServerEntry,
  defaultLauncherPort,
  endpointIndex,
  isHunsterverseEntry,
  parsePort,
  restoreHunsterverseDefaults,
  serverEntryProblem,
  withEndpointRemoved,
  withEndpointSaved,
} from "../../src/hvServers.js";

// What the installers write (hvmhfz_ops/player-installer, merge-config) and
// what launchers before hv11 saved: the format hv11 still reads.
const installerEntry = () => ({
  url: "129.213.54.221",
  name: "Hunsterverse",
  launcherPort: 8080,
  gamePort: 53310,
  version: "ZZ",
  isRemote: false,
  serverMode: "api",
  gameFolder: null,
});
const friendEntry = () => ({
  url: "10.0.0.5",
  name: "Friend's server",
  launcherPort: 53312,
  gamePort: 53310,
  version: "ZZ",
  isRemote: false,
  serverMode: "signv1",
  gameFolder: "/games/mhf",
});

test("ports: empty is the default, 1-65535 is taken, anything else is invalid", () => {
  for (const empty of [null, undefined, "", "  "]) assert.equal(parsePort(empty), null);
  assert.equal(parsePort(8080), 8080);
  assert.equal(parsePort(" 53310 "), 53310);
  assert.equal(parsePort("65535"), 65535);
  for (const bad of ["0", "65536", "80a", "-1", "8080.5", "abc", 0]) {
    assert.ok(Number.isNaN(parsePort(bad)), String(bad));
  }
});

test("addresses: IPs and host names, with or without http(s)://", () => {
  for (const good of [
    "129.213.54.221",
    "frontier-server.hunsterverse.net",
    "  frontier-server.hunsterverse.net  ",
    "localhost",
    "http://play.example.com",
    "https://play.example.com/",
    "[::1]",
  ]) {
    assert.equal(addressProblem(good), null, good);
  }
  assert.equal(addressProblem(""), "hv-server-error-address-empty");
  assert.equal(addressProblem("   "), "hv-server-error-address-empty");
  assert.equal(addressProblem("play example.com"), "hv-server-error-address-invalid");
  assert.equal(addressProblem("play_example.com"), "hv-server-error-address-invalid");
  assert.equal(addressProblem("ftp://play.example.com"), "hv-server-error-address-invalid");
  assert.equal(addressProblem("-bad-.example.com"), "hv-server-error-address-invalid");
  assert.equal(addressProblem("129.213.54.221:8080"), "hv-server-error-address-port");
  assert.equal(addressProblem("http://play.example.com/launcher"), "hv-server-error-address-path");
});

test("checks before saving, each with its own message", () => {
  const others = [installerEntry()];
  assert.equal(serverEntryProblem(friendEntry(), others), null);
  assert.deepEqual(serverEntryProblem({ ...friendEntry(), name: "  " }, others), {
    key: "hv-server-error-name-empty",
  });
  assert.deepEqual(serverEntryProblem({ ...friendEntry(), name: " Hunsterverse " }, others), {
    key: "hv-server-error-name-taken",
    args: { name: "Hunsterverse" },
  });
  assert.equal(serverEntryProblem({ ...friendEntry(), url: "" }, others).key, "hv-server-error-address-empty");
  assert.equal(serverEntryProblem({ ...friendEntry(), launcherPort: "99999" }, others).key, "hv-server-error-launcher-port");
  assert.equal(serverEntryProblem({ ...friendEntry(), gamePort: "x" }, others).key, "hv-server-error-game-port");
  // Ports left empty are fine (the defaults are used).
  assert.equal(serverEntryProblem({ ...friendEntry(), launcherPort: "", gamePort: null }, others), null);
});

test("saved entry: trimmed, empty ports get the defaults of its mode", () => {
  const api = cleanServerEntry({ name: " Mine ", url: " play.example.com/ ", launcherPort: "", gamePort: "", serverMode: "api" });
  assert.equal(api.name, "Mine");
  assert.equal(api.url, "play.example.com");
  assert.equal(api.launcherPort, 8080);
  assert.equal(api.gamePort, 53310);
  assert.equal(api.serverMode, "api");
  const sign = cleanServerEntry({ name: "S", url: "10.0.0.5", launcherPort: null, gamePort: "54001", serverMode: "SignV1" });
  assert.equal(sign.launcherPort, 53312, "SignV1's default is the sign server port, as login uses");
  assert.equal(sign.gamePort, 54001);
  assert.equal(sign.serverMode, "signv1");
  // Fields the dialog does not show are kept (game folder, version).
  assert.equal(cleanServerEntry(friendEntry()).gameFolder, "/games/mhf");
  assert.equal(cleanServerEntry(friendEntry()).version, "ZZ");
  assert.equal(defaultLauncherPort({ serverMode: "api" }), 8080);
  assert.equal(defaultLauncherPort({ serverMode: "signv1" }), 53312);
});

test("add, edit (also renamed) and remove find entries by name", () => {
  const list = [installerEntry(), friendEntry()];
  const added = withEndpointSaved(list, null, { ...friendEntry(), name: "New" });
  assert.deepEqual(added.map((e) => e.name), ["Hunsterverse", "Friend's server", "New"]);
  assert.equal(list.length, 2, "the old list is not changed");

  const edited = withEndpointSaved(added, "Friend's server", { ...friendEntry(), name: "Renamed", url: "10.0.0.6" });
  assert.deepEqual(edited.map((e) => e.name), ["Hunsterverse", "Renamed", "New"]);
  assert.equal(edited[1].url, "10.0.0.6");
  assert.equal(endpointIndex(edited, { name: "New" }), 2);
  assert.equal(endpointIndex(edited, { name: "Friend's server" }), -1);

  const removed = withEndpointRemoved(edited, "Renamed");
  assert.deepEqual(removed.map((e) => e.name), ["Hunsterverse", "New"]);
  assert.deepEqual(withEndpointRemoved(removed, "missing").map((e) => e.name), ["Hunsterverse", "New"]);
  assert.deepEqual(withEndpointRemoved(undefined, "x"), []);
});

test("the Hunsterverse entry: found by name, restorable to the host name", () => {
  assert.equal(isHunsterverseEntry(installerEntry()), true);
  assert.equal(isHunsterverseEntry({ ...installerEntry(), isRemote: true }), false);
  assert.equal(isHunsterverseEntry(friendEntry()), false);
  assert.equal(isHunsterverseEntry(null), false);
  const edited = { ...installerEntry(), url: "1.2.3.4", launcherPort: 9999, gamePort: 1, serverMode: "signv1" };
  const restored = restoreHunsterverseDefaults(edited);
  assert.equal(restored.name, HUNSTERVERSE_SERVER_NAME);
  assert.equal(restored.url, HUNSTERVERSE_DEFAULT_ADDRESS);
  assert.equal(restored.url, "frontier-server.hunsterverse.net");
  assert.equal(restored.launcherPort, 8080);
  assert.equal(restored.gamePort, 53310);
  assert.equal(restored.serverMode, "api");
  assert.equal(restored.gameFolder, null, "other fields kept");
  assert.equal(serverEntryProblem(restored, [friendEntry()]), null);
});

test("lists saved before hv11 load and save unchanged", () => {
  // The installer's entry, opened in the dialog and saved without changes,
  // is the same entry (same keys and values): no migration is needed.
  const before = installerEntry();
  assert.deepEqual(cleanServerEntry({ ...before }), before);
  const sign = friendEntry();
  assert.deepEqual(cleanServerEntry({ ...sign }), sign);
});
