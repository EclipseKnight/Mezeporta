// Unit tests of src/hvGameLanguage.js (hv11: the game language question).
//   node --test hunsterverse/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import {
  GAME_LANGUAGE_OPTIONS,
  gameLanguageChangeable,
  gameLanguageValue,
  launcherLocaleAfterAnswer,
  shouldAskGameLanguage,
} from "../../src/hvGameLanguage.js";

const state = (over = {}) => ({
  japanese: false,
  iniSet: false,
  answered: false,
  japaneseAvailable: true,
  ask: true,
  ...over,
});

test("asks only on a first run with the Japanese files", () => {
  assert.equal(shouldAskGameLanguage(state()), true);
  assert.equal(shouldAskGameLanguage(state({ ask: false })), false);
  assert.equal(shouldAskGameLanguage(state({ japaneseAvailable: false })), false);
  assert.equal(shouldAskGameLanguage(null), false);
  assert.equal(shouldAskGameLanguage(undefined), false);
});

test("setting value and when it can change", () => {
  assert.equal(gameLanguageValue(state({ japanese: true })), "ja");
  assert.equal(gameLanguageValue(state()), "en");
  assert.equal(gameLanguageValue(null), "en");
  assert.equal(gameLanguageChangeable(state()), true);
  assert.equal(gameLanguageChangeable(state({ japaneseAvailable: false })), false);
  // Japanese set but its files gone: back to English stays possible
  assert.equal(gameLanguageChangeable(state({ japaneseAvailable: false, japanese: true })), true);
  assert.equal(gameLanguageChangeable(null), false);
  assert.deepEqual(GAME_LANGUAGE_OPTIONS.map((o) => o.value), ["en", "ja"]);
});

test("the launcher turns Japanese with a Japanese answer only", () => {
  assert.equal(launcherLocaleAfterAnswer("en", true), "jp");
  assert.equal(launcherLocaleAfterAnswer("jp", true), "jp");
  assert.equal(launcherLocaleAfterAnswer("en", false), "en");
  assert.equal(launcherLocaleAfterAnswer("jp", false), "jp");
  assert.equal(launcherLocaleAfterAnswer("", false), "en");
});
