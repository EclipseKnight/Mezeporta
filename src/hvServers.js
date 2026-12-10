// Hunsterverse (1.5.4-hv11): the saved server list's Add / Edit / Remove
// dialog (both looks). Plain functions so `node --test` can check them; the
// store (src/store.js) and the dialogs (classic/ps4 Launcher.vue) call them.
//
// A saved server is the launcher's `Endpoint` (src-tauri/src/endpoint.rs):
// { name, url, launcherPort, gamePort, gameFolder, version, isRemote,
//   serverMode }. The format did not change in hv11, so lists saved by older
// launchers and by the installers load as they are.

// The entry our installers write (hvmhfz_ops/player-installer: name
// "Hunsterverse", found by its name). "Restore defaults" puts these values
// back; the installer's repair run does the same.
export const HUNSTERVERSE_SERVER_NAME = "Hunsterverse";
export const HUNSTERVERSE_DEFAULT_ADDRESS = "frontier-server.hunsterverse.net";
// The address before hv11 (still a valid address, kept working everywhere:
// HUNSTERVERSE_HOSTS in hv_patch.rs lists both).
export const HUNSTERVERSE_IP_ADDRESS = "129.213.54.221";

export const DEFAULT_LAUNCHER_PORT = 8080; // the launcher API (wrapper)
export const DEFAULT_SIGNV1_PORT = 53312; // Erupe's sign server
export const DEFAULT_GAME_PORT = 53310; // Erupe's entrance server

export const HUNSTERVERSE_DEFAULTS = Object.freeze({
  url: HUNSTERVERSE_DEFAULT_ADDRESS,
  launcherPort: DEFAULT_LAUNCHER_PORT,
  gamePort: DEFAULT_GAME_PORT,
  serverMode: "api",
});

export function isSignV1(entry) {
  return String(entry?.serverMode ?? "").trim().toLowerCase() === "signv1";
}

// The launcher port used when the box is left empty: the sign server's for
// SignV1 (as login, main.rs, and Check connection, hv_ping.rs, use), else
// the wrapper's.
export function defaultLauncherPort(entry) {
  return isSignV1(entry) ? DEFAULT_SIGNV1_PORT : DEFAULT_LAUNCHER_PORT;
}

// The built-in Hunsterverse entry: its name stays (the installer and its
// repair find it by name), it is not removed (the installer would add it
// again), and it can be put back to the defaults.
export function isHunsterverseEntry(entry) {
  return Boolean(entry) && !entry.isRemote && entry.name === HUNSTERVERSE_SERVER_NAME;
}

export function restoreHunsterverseDefaults(entry) {
  return { ...entry, ...HUNSTERVERSE_DEFAULTS, name: HUNSTERVERSE_SERVER_NAME };
}

// A port box: "" or nothing -> null (use the default), a whole number
// 1-65535 -> that number, anything else -> NaN (invalid).
export function parsePort(value) {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  if (!text) return null;
  if (!/^\d+$/.test(text)) return NaN;
  const port = Number(text);
  return port >= 1 && port <= 65535 ? port : NaN;
}

// What a player typed as the address, without spaces around it and without
// a trailing "/".
export function cleanAddress(text) {
  return String(text ?? "").trim().replace(/\/+$/, "");
}

const HOST_NAME = /^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.?$/;

// The address as the launcher reads it (endpoint.rs `parsed_url`): an IP or
// host name, optionally with http:// or https://. A port or a path in it is
// refused with its own message: the launcher puts the Launcher port box over
// a port in the address, and the game only gets the host.
export function addressProblem(text) {
  const address = cleanAddress(text);
  if (!address) return "hv-server-error-address-empty";
  if (/\s/.test(address)) return "hv-server-error-address-invalid";
  const schemeMatch = /^([A-Za-z][A-Za-z0-9+.-]*):\/\//.exec(address);
  if (schemeMatch && !/^https?$/i.test(schemeMatch[1])) {
    return "hv-server-error-address-invalid";
  }
  let url;
  try {
    url = new URL(schemeMatch ? address : `http://${address}`);
  } catch (_error) {
    return "hv-server-error-address-invalid";
  }
  if (url.username || url.password || url.search || url.hash) {
    return "hv-server-error-address-invalid";
  }
  if (url.port) return "hv-server-error-address-port";
  if (url.pathname && url.pathname !== "/") return "hv-server-error-address-path";
  const host = url.hostname;
  if (host.startsWith("[")) return null; // IPv6 literal, URL() checked it
  return HOST_NAME.test(host) ? null : "hv-server-error-address-invalid";
}

// The first problem of a server about to be saved, as
// { key, args } (a locale message), or null when it can be saved.
// `others` is the rest of the list (the entry being edited left out).
export function serverEntryProblem(entry, others = []) {
  const name = String(entry?.name ?? "").trim();
  if (!name) return { key: "hv-server-error-name-empty" };
  if (others.some((other) => String(other?.name ?? "").trim() === name)) {
    return { key: "hv-server-error-name-taken", args: { name } };
  }
  if (entry?.isRemote) return null; // from the server list URL: read only
  const addressKey = addressProblem(entry?.url);
  if (addressKey) return { key: addressKey };
  if (Number.isNaN(parsePort(entry?.launcherPort))) {
    return { key: "hv-server-error-launcher-port" };
  }
  if (Number.isNaN(parsePort(entry?.gamePort))) {
    return { key: "hv-server-error-game-port" };
  }
  return null;
}

// The entry as it is saved: trimmed name and address, empty ports filled
// with the defaults of its mode.
export function cleanServerEntry(entry) {
  const cleaned = { ...entry, name: String(entry?.name ?? "").trim() };
  if (entry?.isRemote) return cleaned;
  cleaned.url = cleanAddress(entry?.url);
  cleaned.serverMode = isSignV1(entry) ? "signv1" : "api";
  cleaned.launcherPort = parsePort(entry?.launcherPort) ?? defaultLauncherPort(cleaned);
  cleaned.gamePort = parsePort(entry?.gamePort) ?? DEFAULT_GAME_PORT;
  return cleaned;
}

// Where an entry is in its list. Entries are told apart by name (endpoint.rs
// `PartialEq`: name and isRemote; each list holds one kind).
export function endpointIndex(list, entry) {
  if (!Array.isArray(list) || !entry) return -1;
  return list.findIndex((other) => other?.name === entry.name);
}

// The list with `entry` saved: in place of the one named `originalName`, or
// at the end when there is none (a new server).
export function withEndpointSaved(list, originalName, entry) {
  const next = Array.isArray(list) ? [...list] : [];
  const index = originalName == null ? -1 : next.findIndex((e) => e?.name === originalName);
  if (index === -1) next.push(entry);
  else next[index] = entry;
  return next;
}

export function withEndpointRemoved(list, name) {
  return (Array.isArray(list) ? list : []).filter((entry) => entry?.name !== name);
}
