// Unit tests of src/hvHeader.js (hv12: a classic header taller than its slot).
//   node --test hunsterverse/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import {
  CLASSIC_HEADER_MAX_HEIGHT,
  CLASSIC_HEADER_SLOT_HEIGHT,
  classicHeaderStyle,
  footerBadgeReserve,
  isTallClassicHeader,
} from "../../src/hvHeader.js";

test("a header that fits the 525 x 109 slot keeps its own size on every page", () => {
  assert.equal(CLASSIC_HEADER_SLOT_HEIGHT, 109);
  for (const natural of [{ width: 525, height: 109 }, { width: 400, height: 64 }]) {
    assert.equal(isTallClassicHeader(natural), false);
    assert.equal(classicHeaderStyle(natural, false), null);
    assert.equal(classicHeaderStyle(natural, true), null);
  }
});

test("not loaded yet: natural size", () => {
  assert.equal(isTallClassicHeader(null), false);
  assert.equal(classicHeaderStyle(null, true), null);
  assert.equal(classicHeaderStyle(undefined, false), null);
});

test("a taller header: its own size on the login page, the slot on the character page", () => {
  const natural = { width: 525, height: 150 };
  assert.equal(isTallClassicHeader(natural), true);
  assert.deepEqual(classicHeaderStyle(natural, false), { width: "525px", height: "150px", objectFit: "contain" });
  assert.deepEqual(classicHeaderStyle(natural, true), { width: "525px", height: "109px", objectFit: "contain" });
});

test("a very tall header is held to the maximum on the login page, keeping its width", () => {
  assert.equal(CLASSIC_HEADER_MAX_HEIGHT, 170);
  const natural = { width: 525, height: 400 };
  assert.deepEqual(classicHeaderStyle(natural, false), { width: "525px", height: "170px", objectFit: "contain" });
  assert.deepEqual(classicHeaderStyle(natural, true), { width: "525px", height: "109px", objectFit: "contain" });
});

test("the footer keeps room for the event badges at its right end", () => {
  const classic = { badgeWidth: 42, gap: 4, edge: 24, space: 16 };
  assert.equal(footerBadgeReserve(0, classic), 0);
  assert.equal(footerBadgeReserve(1, classic), 24 + 42 + 16);
  assert.equal(footerBadgeReserve(5, classic), 24 + 5 * 42 + 4 * 4 + 16);
  const ps4 = { badgeWidth: 55, gap: 8, edge: 12, space: 16 };
  assert.equal(footerBadgeReserve(3, ps4), 12 + 3 * 55 + 2 * 8 + 16);
});
