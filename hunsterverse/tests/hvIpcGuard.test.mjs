// Unit tests of src/hvIpcGuard.js (hv9: the page without Tauri's IPC bridge).
//   node --test hunsterverse/tests/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import {
  HV_IPC_NOTICE_ID,
  ipcMissing,
  ipcNoticeLines,
  showIpcNotice,
} from "../../src/hvIpcGuard.js";

test("missing only in the release build without __TAURI_IPC__", () => {
  assert.equal(ipcMissing({}, true), true);
  assert.equal(ipcMissing({ __TAURI_IPC__: undefined }, true), true);
  assert.equal(ipcMissing({ __TAURI_IPC__: {} }, true), true);
  assert.equal(ipcMissing({ __TAURI_IPC__: () => {} }, true), false);
  // dev server in a browser uses the local bridge: no notice
  assert.equal(ipcMissing({}, false), false);
  assert.equal(ipcMissing(undefined, true), false);
});

test("the notice says how to close on each system", () => {
  assert.match(ipcNoticeLines(true).join("\n"), /Task Manager/);
  assert.match(ipcNoticeLines(false).join("\n"), /mezeporta-bin/);
  for (const w of [true, false]) {
    assert.match(ipcNoticeLines(w).join("\n"), /__TAURI_IPC__/);
    assert.match(ipcNoticeLines(w).join("\n"), /problem report/);
  }
});

// A minimal document stand-in (no DOM library in this repo's tests).
function fakeDocument() {
  const byId = new Map();
  const el = (tag) => ({
    tag,
    id: "",
    style: {},
    attrs: {},
    children: [],
    textContent: "",
    setAttribute(k, v) {
      this.attrs[k] = v;
    },
    appendChild(c) {
      this.children.push(c);
      if (c.id) byId.set(c.id, c);
      return c;
    },
  });
  return {
    body: el("body"),
    createElement: el,
    getElementById: (id) => byId.get(id) ?? null,
  };
}

test("showIpcNotice adds one notice covering the page", () => {
  const doc = fakeDocument();
  assert.equal(showIpcNotice(doc, true), true);
  assert.equal(showIpcNotice(doc, true), false);
  assert.equal(doc.body.children.length, 1);
  const box = doc.body.children[0];
  assert.equal(box.id, HV_IPC_NOTICE_ID);
  assert.equal(box.attrs.role, "alert");
  assert.match(box.style.cssText, /position:fixed;inset:0;z-index:2147483647/);
  assert.equal(box.children.length, ipcNoticeLines(true).length);
  assert.equal(box.children[0].textContent, ipcNoticeLines(true)[0]);
  assert.equal(showIpcNotice({}, true), false);
});
