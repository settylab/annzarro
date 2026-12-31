// What Admin asks again after each change: an answer, or a failure, that comes after that of a newer question is not shown.
// Run: `node --test annzarro/tests/js/admin-newest-answer.test.mjs`.
import assert from "node:assert/strict";
import test, { beforeEach, afterEach } from "node:test";
import { installFakeDocument, uninstallFakeDocument } from "./fake-dom.mjs";
import dataRoots from "../../../static/js/admin/data-roots.js";
import shareLinks from "../../../static/js/admin/share-links.js";
import users from "../../../static/js/admin/users.js";

let doc;
beforeEach(() => { doc = installFakeDocument(); });
afterEach(() => { uninstallFakeDocument(); });

const settled = () => new Promise((go) => { setTimeout(go, 0); });
const row = (username, is_admin) => ({ username, is_admin, last_login: null, locked: [], panel_sets: 0, last_seen: null });
const agent = (id) => ({ id, user: "alice", name: "Claude Code", status: "allowed", created: "2026-12-11T14:00:00Z", last_used: null, last_address: null, datasets: [], paused: false });
const link = (state) => ({ id: "one", state, owner: "alice", for: "Ann", dataset: "a.zarr", last: null, opened: 0, usage: null, ends: "2026-12-31" });

// what each section asks: the api around `ask`, an older answer, a newer one, and a word that only one of them shows
const CASES = {
  "the user table": [users, (ask) => ({ users: { list: ask } }), [row("alice", true), row("old", false)], [row("alice", true), row("new", false)]],
  "the access column": [users, (ask) => ({ users: { list: async () => [row("alice", true)] }, access: { overview: ask } }),
    { users: { alice: { restricted: true, grants: 7, active: 7 } } }, { users: { alice: { restricted: false } } }, /7 grants/, /all/],
  "the agents of a user": [users, (ask) => ({ users: { list: async () => [row("alice", true)] }, access: { overview: async () => ({ users: {} }) }, agents: { list: ask } }),
    { agents: [agent("g1"), agent("g2"), agent("g3")] }, { agents: [agent("g1"), agent("g2")] }, /3Access/, /2Access/],
  "the data directories": [dataRoots, (ask) => ({ dataRoots: { list: ask } }),
    { parents: [], roots: [{ path: "/srv/old", active: true }] }, { parents: [], roots: [{ path: "/srv/new", active: true }] }],
  "the shared links": [shareLinks, (ask) => ({ adminFetch: ask }), { links: [link("open")] }, { links: [link("ended")] }, /End all links/, /Never opened/],
};

for (const [what, [section, api, older, newer, old = /old/, now = /new/]] of Object.entries(CASES)) {
  for (const how of ["comes", "fails"]) {
    test(`${what}: an older answer that ${how} last changes nothing`, async () => {
      const el = doc.createElement("div");
      const plain = doc.querySelector;
      doc.querySelector = (s) => (String(s).includes("annzarro-agents") ? {} : plain(s));       // the page says that the server has agents
      const asked = [];
      let answer = async () => older;
      await section.mount(el, api(() => answer()), { toast: () => {}, me: { username: "alice" } });
      assert.match(el.textContent, old);
      answer = () => new Promise((resolve, reject) => { asked.push({ resolve, reject }); });
      const both = [section.refresh()];
      await settled();
      both.push(section.refresh());
      await settled();
      asked[1].resolve(newer);
      await both[1];
      const shown = el.textContent;
      assert.match(shown, now);
      assert.doesNotMatch(shown, old);
      if (how === "comes") asked[0].resolve(older);
      else asked[0].reject(new Error("no answer"));
      await both[0];
      assert.equal(el.textContent, shown);
    });
  }
}
