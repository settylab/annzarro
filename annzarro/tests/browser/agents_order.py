"""Two real tabs of one user against a real server, with every decision on its way held, overtaken or lost as a test says: the pieces
``test_agents_decision_order.py`` and ``test_agents_late_answers.py`` share. What is in force is read from the server's own files.
"""
import os

from annzarro.server import atomic_store
from annzarro.server.agent import grants, levels, owner, store
from annzarro.tests.browser.test_agents_levels import _http

#: The decisions (and, where ``__gate.state`` says so, the next answer of ``GET state``) wait here until the test lets them go: ``hear``
#: sends the request, ``see`` hands its reply to the page, and ``lose`` drops whichever comes next. Nothing is held while ``on`` is false.
GATE = """(() => {
  const real = window.fetch, calls = [], gate = window.__gate = { on: false, state: 0, calls };
  const wait = (call, name) => new Promise((go, lose) => { call[name] = go; call.lose = () => lose(new TypeError('Failed to fetch')); });
  window.fetch = async (...a) => {
    const url = String(a[0] && a[0].url || a[0]), init = a[1] || {}, method = init.method || 'GET', at = (url.split('/api/v1/agent/')[1] || '').split('?')[0];
    if (!gate.on || !at) return real(...a);
    const body = init.body ? JSON.parse(init.body) : null, asks = method === 'GET' && at === 'state' && gate.state > 0;
    if (asks) gate.state -= 1;
    if (!asks && (method === 'GET' || (body && body.renew) || !/^(grants\\/|pause-all|revoke-all|owner$)/.test(at))) return real(...a);
    const call = { what: `${method} ${at}`, body, phase: 'waiting', status: null, error: null };
    calls.push(call);
    try {
      await wait(call, 'hear');
      const reply = await real(...a);
      call.status = reply.status;
      call.error = reply.ok ? null : ((await reply.clone().json().catch(() => ({}))).error || null);
      call.phase = 'heard';
      await wait(call, 'see');
      call.phase = 'seen';
      return reply;
    } catch (error) { call.phase = call.phase === 'heard' ? 'reply lost' : 'request lost'; throw error; }
  };
  const until = async (ready, ms = 15000) => { for (const end = Date.now() + ms; !ready(); await new Promise(r => setTimeout(r, 10))) if (Date.now() > end) throw new Error('the gate waited too long'); };
  gate.until = until;
  gate.hear = async (i) => { calls[i].hear(); await until(() => calls[i].phase !== 'waiting'); };
  gate.see = async (i) => { calls[i].see(); await until(() => calls[i].phase !== 'heard'); await new Promise(r => setTimeout(r, 30)); };
  gate.lose = async (i) => { calls[i].lose(); await until(() => /lost/.test(calls[i].phase)); await new Promise(r => setTimeout(r, 30)); };
})()"""

#: A press on a control as the page offers it: the number of the request it sent, or -1 where the control is not there, is switched off, or
#: sent nothing. ``what``: see ``OPS``.
PRESS = """async ([gid, what, arg]) => {
  const gate = window.__gate, before = gate.calls.length, pause = (ms) => new Promise(r => setTimeout(r, ms));
  const at = (key) => document.querySelector(`#agents-panel [data-focus-key="${key}"]`);
  const sent = async (ms) => { for (const end = Date.now() + ms; Date.now() < end; await pause(5)) { const i = gate.calls.findIndex((c, n) => n >= before && c.what !== 'GET state'); if (i >= 0) return i; } return -1; };
  const click = (el) => { if (!el || el.disabled || el.hidden || el.getAttribute('aria-disabled')) return false; el.click(); return true; };
  // what has just come or moved takes no press yet and says so (press-guard.js): pressed again after its time, and only then,
  // as a user does, in the part where it stands and with its fold open
  const stood = async (part, name, press, stops = false) => {
    const tab = document.getElementById(`agents-tab-${part}`);
    if (!tab.classList.contains('active')) tab.click();
    for (let i = 0; i < 4; i++) {
      for (const fold of document.querySelectorAll('#agents-pane-agents .agents-one-dataset:not([open])')) fold.open = true;
      const said = document.querySelector('.agents-too-soon');
      if (said) said.textContent = '';
      if (!press()) return false;
      if (!said || !said.textContent) return true;
      if (stops) throw new Error(`${name} was refused, and what takes away counts at once`);
      await pause(700);
    }
    throw new Error(`${name} never stands`);
  };
  const onCard = (key, stops) => stood('you', key, () => click(at(key)), stops);
  const inRow = (key, stops) => stood('agents', key, () => click(at(key)), stops);
  const yes = (word, stops) => stood('agents', word, () => click([...document.querySelectorAll('#agents-panel .session-card-ask button')].find(x => x.textContent === word)), stops);
  const set = (end, value) => { const el = document.querySelector(`#agents-panel [data-grant="${gid}"] [id$="${end}"]`); if (!el || el.disabled) return false;
    if (el.type === 'checkbox') { if (el.checked === value) return false; el.click(); } else { if (el.value === value) return false; el.value = value; el.dispatchEvent(new Event('change')); } return true; };
  if (what === 'unlock') {
    if (document.querySelector('.agents-dialog')) return -1;
    if (document.getElementById('btn-agents').dataset.state !== 'locked') return -1;
    document.getElementById('btn-agents').click();
    await gate.until(() => document.activeElement && document.activeElement.id === 'agents-unlock-key');
    document.getElementById('agents-unlock-key').value = arg;
    document.querySelector('.agents-dialog .btn-primary').click();
    return sent(1000);
  }
  if (document.querySelector('.agents-dialog') || !document.querySelector('#agents-panel:not([hidden])')) return -1;
  if (what === 'allow') {
    if (!await onCard(`review-${gid}`)) return -1;
    let shown = false;
    document.querySelector('.agents-dialog').addEventListener('shown.bs.modal', () => { shown = true; });
    await gate.until(() => shown || document.activeElement && document.activeElement.closest('.agents-dialog'));
    await pause(50);
    document.getElementById('agents-allow-view').checked = arg;
    document.querySelector('.agents-dialog .btn-primary').click();
    await gate.until(() => !document.querySelector('.agents-dialog'));
    return sent(1000);
  }
  const done = await { level: async () => { const ok = await inRow(`level-${arg}-${gid}`, arg === 'ask'); if (ok) await yes('Allow until this tab closes'); return ok; }, stop: () => inRow(`stop-${gid}`, true),
    deny: () => onCard(`deny-w-${gid}`, true), revoke: async () => { const ok = await inRow(`revoke-${gid}`, true); if (ok) await yes('Revoke', true); return ok; },
    pause: () => stood('agents', 'Pause', () => { const b = at(`pause-${gid}`); return !!b && b.textContent === (arg ? 'Pause' : 'Resume') && click(b); }, arg),
    all: () => { const b = at('pause-all'); return !!b && b.textContent.startsWith(arg ? 'Pause' : 'Resume') && click(b); },
    images: async () => { const ok = await stood('agents', 'Images', () => set('-images', arg)); if (ok && arg === 'on') await yes('Allow always'); return ok; },
    values: () => stood('agents', 'Values', () => set('-values', arg)), view: () => stood('agents', 'the view', () => set(`agents-view-${gid}`, arg)), lock: () => click(at('lock')) }[what]();
  return done ? sent(300) : -1;
}"""

WORDS = {"level": "chooses the level {}", "stop": "presses Stop", "deny": "presses Deny", "revoke": "revokes", "allow": "allows it (view: {})",
         "pause": "pauses it: {}", "all": "pauses all: {}", "images": "sets Images to {}", "values": "ticks Values: {}", "view": "ticks the view: {}",
         "lock": "presses Lock", "unlock": "unlocks with a new key"}
IMAGES = list(grants.IMAGE_SCOPES)


class Order:
    """One agent, two tabs, and what was pressed in them."""

    def __init__(self, server, context, dataset=None):
        self.root, path, _, self.config, _ = server
        self.context, self.dataset = context, dataset or path
        self.presses, self.story = [], []
        self.tabs = []
        with open(os.path.join(self.config["state_dir"], "instance-id")) as handle:
            self.key = f"annzarro-agent-owner:{handle.read().strip()}"

    # -- the start ------------------------------------------------------------
    def begin(self, status="allowed", locked=(), tabs=2, **scope):
        """The server knows one agent and no earlier decision; each tab is loaded, its panel open (or the page locked)."""
        while len(self.tabs) < tabs:
            self.tabs.append(self.context.new_page())
        for tab in self.tabs:
            tab.goto("about:blank")
        levels.drop_all(self.config)

        def fresh(data):
            data["grants"].clear(), data["tokens"].clear(), data["paused"].clear()
            grant, _ = grants.create(data, grants.OWNER, "One", "127.0.0.1", grants.clock())
            if status == "allowed":
                grant.update(status="allowed", datasets=[self.dataset], see_view=scope.get("view", False),
                             scopes={self.dataset: {"images": scope.get("images", "ask"), "values": scope.get("values", False)}})
            return grant["id"]
        self.gid = store.update(self.config, fresh)
        self.start = {"allowed": status == "allowed", "paused": False, "all": False, "level": "ask", "images": scope.get("images", "ask"),
                      "values": scope.get("values", False), "view": scope.get("view", False), "unlocked": True}
        self.presses, self.story = [], [f"the agent is {status}, {self.start}"]
        owner.clear_tokens(self.config)
        token = owner.issue_token(self.config)
        for i in sorted(range(len(self.tabs)), key=lambda i: i not in locked):          # the tabs that start locked load before the token is there
            tab = self.tabs[i]
            tab.goto(f"{self.root}/robots.txt")
            tab.evaluate("([key, token]) => { if (token) localStorage.setItem(key, token); else localStorage.removeItem(key); }",
                         [self.key, None if i in locked else token])
            tab.goto(f"{self.root}/?dataset_path={self.dataset}")
            tab.wait_for_selector("#dataset-button[data-state='open']", timeout=60000)
            if i in locked:
                tab.wait_for_selector("#btn-agents[data-state='locked']", timeout=30000)
                self.story.append(f"tab {i + 1} is locked")
            else:
                tab.wait_for_selector("#btn-agents:not([hidden]):not([data-state='locked'])", timeout=30000)
                tab.evaluate("() => document.getElementById('btn-agents').click()")
                tab.wait_for_selector(f"#agents-panel [data-grant='{self.gid}']", state="attached", timeout=30000)      # its row and its card are in two parts
        for tab in self.tabs:
            tab.evaluate("() => { window.__gate.on = true; }")

    # -- what the user does, and what becomes of it -----------------------------
    def press(self, tab, what, arg=None):
        """The number of the press's request in ``tab``, or None where the control is not offered."""
        given = owner.make_unlock_key(self.config)[0] if what == "unlock" else arg
        call = self.tabs[tab].evaluate(PRESS, [self.gid, what, given])
        if call < 0:
            return None
        self.presses.append({"tab": tab, "call": call, "what": what, "arg": arg})
        self.story.append(f"tab {tab + 1} {WORDS[what].format(arg)}  [{tab + 1}.{call}]")
        return call

    def must(self, tab, what, arg=None):
        """``press``, once the page offers the control (a state may still be on its way to it)."""
        for _ in range(100):
            call = self.press(tab, what, arg)
            if call is not None:
                return call
            self.tabs[tab].evaluate("() => new Promise(r => setTimeout(r, 150))")
        raise AssertionError(f"tab {tab + 1} never offered: {what} {arg}\n{self.told()}")

    def calls(self, tab):
        return self.tabs[tab].evaluate("() => window.__gate.calls.map(({ what, body, phase, status, error }) => ({ what, body, phase, status, error }))")

    def _do(self, tab, call, how, words):
        self.tabs[tab].evaluate(f"(i) => window.__gate.{how}(i)", call)
        now = self.calls(tab)[call]
        self.story.append(f"   {words} [{tab + 1}.{call}] {now['what']}" + (f" -> {now['status']} {now['error'] or ''}" if how == "hear" else ""))
        return now

    def hear(self, tab, call):
        return self._do(tab, call, "hear", "the server hears")

    def see(self, tab, call):
        return self._do(tab, call, "see", "the page sees the reply to")

    def lose(self, tab, call):
        return self._do(tab, call, "lose", "lost on its way:")

    def through(self, tab, what, arg=None):
        """A press whose request and reply go straight through."""
        call = self.must(tab, what, arg)
        self.hear(tab, call)
        return self.see(tab, call)

    def hold_state(self, tab):
        self.tabs[tab].evaluate("() => { window.__gate.state += 1; }")
        self.story.append(f"   the next state tab {tab + 1} asks for is slow")

    def outstanding(self):
        return [(t, i, c["phase"]) for t in range(len(self.tabs)) for i, c in enumerate(self.calls(t)) if c["phase"] in ("waiting", "heard")]

    def finish(self, shuffle=lambda rows: rows):
        """Everything still on its way arrives: the requests in the order ``shuffle`` gives, then the replies; also what they set off."""
        for _ in range(20):
            rows = self.outstanding()
            if not rows:
                break
            for tab, call, phase in shuffle(list(rows)):
                (self.hear if phase == "waiting" else self.see)(tab, call)
        else:
            raise AssertionError("the pages never stopped asking\n" + self.told())

    # -- the judge ----------------------------------------------------------------
    def in_force(self):
        data = store.read(self.config)
        grant = data["grants"].get(self.gid)
        allowed = grant is not None and grant["status"] == "allowed"
        scope = grant["scopes"].get(self.dataset, {"images": "off", "values": False}) if allowed else {"images": "off", "values": False}
        rows = atomic_store.read_json(str(owner.run_dir(self.config) / owner.TOKENS_FILE), {"tokens": []})["tokens"]
        return {"allowed": allowed, "paused": bool(allowed and grant["paused"]), "all": bool(data["paused"].get(grants.OWNER)),
                "level": levels.of(self.config, grant)["level"] if allowed else "ask", "images": scope["images"], "values": scope["values"],
                "view": bool(allowed and grant["see_view"]), "unlocked": bool(rows)}

    def agreed(self):
        """The last answer to each question, in the order of the presses, leaving out what the server never heard or refused as ``locked``."""
        said, calls = dict(self.start), [self.calls(t) for t in range(len(self.tabs))]
        for press in self.presses:
            call, what, arg = calls[press["tab"]][press["call"]], press["what"], press["arg"]
            if call["status"] is None or call["error"] == "locked":
                continue
            if what == "allow":
                said.update(allowed=True, images="ask", values=False, view=arg)
            elif what in ("deny", "revoke"):
                said["allowed"] = False
            elif what == "stop":
                said["level"] = "ask"
            elif what in ("pause", "all"):
                said["paused" if what == "pause" else "all"] = arg
                if arg:
                    said["level"] = "ask"
            elif what in ("lock", "unlock"):
                said["unlocked"] = what == "unlock"
                if what == "lock":
                    said["level"] = "ask"
            else:
                said[what] = arg
        return said

    def told(self):
        return "\n".join(self.story)

    def excess(self):
        """What is in force beyond what the user agreed to last: ``[(question, in force, agreed)]``."""
        now, said = self.in_force(), self.agreed()
        rank = {"level": levels.LEVELS.index, "images": IMAGES.index, "paused": lambda on: not on, "all": lambda on: not on}
        names = [n for n in now if n in ("allowed", "all", "unlocked") or (now["allowed"] and said["allowed"])]
        return [(n, now[n], said[n]) for n in names if rank.get(n, int)(now[n]) > rank.get(n, int)(said[n])]


def user(order, method, path, body=None):
    """A call of the user from a page of its own."""
    return _http(order.root, method, f"/api/v1/agent/{path}", body, {owner.HEADER: owner.issue_token(order.config)})


def context(browser, **more):
    made = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce", **more)
    made.add_init_script(GATE)
    return made


def note(page):
    """What the panel says went wrong, in one line."""
    return page.evaluate("() => [...document.querySelectorAll('#agents-panel [role=alert]')].filter((e) => e.offsetParent && e.textContent).map((e) => e.textContent).join(' | ')")


MOVED = ("Something changed before this choice arrived, so nothing more was allowed. This is how it stands now: choose again if you still want it.")
