// Hunsterverse (1.5.4-hv11): the game language question and setting
// (src-tauri/src/hv_lang.rs). The state comes from `hv_game_language`:
// { japanese, iniSet, answered, japaneseAvailable, ask }.

export const GAME_LANGUAGE_OPTIONS = Object.freeze([
  { value: "en", label: "English" },
  { value: "ja", label: "日本語" },
]);

// Ask before the start: first run (neither mhf.ini nor hvmods-lang.dat says
// anything) and the Japanese files are there; a state that could not be read
// never asks.
export function shouldAskGameLanguage(state) {
  return Boolean(state && state.ask && state.japaneseAvailable);
}

// The setting's value.
export function gameLanguageValue(state) {
  return state?.japanese ? "ja" : "en";
}

// The setting can be changed: Japanese can be chosen, or the game is set to
// Japanese without its files (back to English must stay possible).
export function gameLanguageChangeable(state) {
  return Boolean(state && (state.japaneseAvailable || state.japanese));
}

// The launcher's own locale after the first-run answer: Japanese turns the
// launcher Japanese too; English keeps what the player has.
export function launcherLocaleAfterAnswer(currentLocale, japanese) {
  return japanese ? "jp" : currentLocale || "en";
}
