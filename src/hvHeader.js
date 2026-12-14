// Hunsterverse (hv12): the classic look's header image (headers.<version> of
// the server's launcher data). The art brief's slot is 525 x 109 and the
// launcher shows the file at its own size, so a bigger logo needs a taller
// file. A file taller than the slot is shown at its own size (at most
// CLASSIC_HEADER_MAX_HEIGHT) on the login and patch pages, where the log box
// below gives way; the character page has no room to spare (START GAME would
// run into Configure Settings), so there it is scaled into the slot. Files
// that fit the slot are shown as before.

export const CLASSIC_HEADER_SLOT_HEIGHT = 109;
export const CLASSIC_HEADER_MAX_HEIGHT = 170;

// True when the loaded header is taller than the slot.
export function isTallClassicHeader(natural) {
  return Boolean(natural && natural.height > CLASSIC_HEADER_SLOT_HEIGHT);
}

// Inline style for the header <img>, or null for its natural size. `natural`
// is { width, height } of the loaded file; `characterPage` is true on the
// character page. The width stays the file's own, so the column keeps its width.
export function classicHeaderStyle(natural, characterPage) {
  if (!isTallClassicHeader(natural)) return null;
  const height = characterPage
    ? CLASSIC_HEADER_SLOT_HEIGHT
    : Math.min(natural.height, CLASSIC_HEADER_MAX_HEIGHT);
  return { width: `${natural.width}px`, height: `${height}px`, objectFit: "contain" };
}

// hv12: the header holds only the logo; the launcher version and, on the
// character page, "<user>@<server> | Disconnect" are in the footer, left of
// the event badges at its right end. Pixels to keep free at the right end for
// `count` badges `badgeWidth` wide, `gap` apart, `edge` from the window's edge,
// plus `space` before the first one (0 when there is no badge).
export function footerBadgeReserve(count, { badgeWidth, gap, edge, space }) {
  if (!count) return 0;
  return edge + count * badgeWidth + (count - 1) * gap + space;
}
