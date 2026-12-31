// M3 levels-owner, the page's side of the levels above Ask (M3-CONTRACT 8.1, 8.2, 8.4).
// Run: `node --test annzarro/tests/js/agents-levels.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
const PAGE = 'a'.repeat(16);
const OTHER = 'b'.repeat(16);
const tick = () => new Promise((resolve) => setImmediate(resolve));

beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });

function fakeApi(answer = (grant, level, page) => ({ id: grant, level, level_page: level === 'ask' ? null : page })) {
    const calls = [];
    return { calls, level: async (grant, level, page, options = {}) => { calls.push({ grant, level, page, ...options }); return answer(grant, level, page, options); } };
}

function timers() {
    const due = [];
    return { due, set: (fn, ms) => { due.push({ fn, ms }); return due.length; }, clear: () => {}, fire: async () => { const t = due.pop(); if (t) await t.fn(); } };
}

async function holder(api, t = timers()) {
    const { createLevelHolder, RENEW_MS } = await load('agents/levels-hold.js');
    const target = new EventTarget();
    // as the controller does it: the answer is shown, and what is shown is what the page holds
    const ask = async (call) => { const row = await call(); h.shown([{ id: 'g1', ...row }]); };
    const h = createLevelHolder({ api, page: PAGE, ask, target, setTimer: t.set, clearTimer: t.clear });
    return { t, target, RENEW_MS, h };
}
const row = (id, level, page = PAGE) => ({ id, level, level_page: level === 'ask' ? null : page });

test('a held level is renewed every 30 seconds with renew, and an answer shown meanwhile does not put the renewal off', async () => {
    const api = fakeApi();
    const { h, t, RENEW_MS } = await holder(api);
    h.shown([row('g1', 'change')]);
    h.shown([row('g1', 'change')]);
    assert.equal(RENEW_MS, 30000);
    assert.deepEqual(t.due.map((d) => d.ms), [30000]);
    await t.fire();
    assert.deepEqual(api.calls, [{ grant: 'g1', level: 'change', page: PAGE, renew: true }]);
    assert.equal(h.holds('g1'), 'change');
    assert.equal(t.due.length, 1, 'and the next one is due');
});

test('an agent that left for another page is not renewed here, also where the answer comes during the renewals', async () => {
    const api = fakeApi();
    const { h, t } = await holder(api);
    h.shown([{ ...row('g1', 'change'), page: 'here' }]);
    assert.equal(h.holds('g1'), 'change');
    for (const page of ['open', 'closed', 'none']) {
        h.shown([{ ...row('g1', 'change'), page }]);          // the lease names this page until it lapses
        assert.equal(h.holds('g1'), undefined, page);
    }
    await t.fire();
    assert.deepEqual(api.calls, [], 'nothing is renewed, and nothing is given back');

    const asked = [];
    const late = await holder({ level: async (grant) => { asked.push(grant); late.h.shown([{ ...row('g2', 'add'), page: 'open' }]); return { level: 'change', level_page: PAGE }; } });
    late.h.shown([{ ...row('g1', 'change'), page: 'here' }, { ...row('g2', 'add'), page: 'here' }]);
    await late.t.fire();
    assert.deepEqual(asked, ['g1'], 'the move was shown before its turn');
});

test('a renewal the server answers with another page or ask ends the holding here', async () => {
    for (const lost of [{ level: 'ask', level_page: null }, { level: 'change', level_page: OTHER }]) {
        let renews = 0;
        const api = fakeApi((grant, level, page, options) => (options.renew ? (renews += 1, lost) : { level, level_page: page }));
        const { h, t } = await holder(api);
        h.shown([row('g1', 'change')]);
        await t.fire();
        assert.equal(h.holds('g1'), undefined);
        await t.fire();
        assert.equal(renews, 1, 'and nothing is renewed again');
    }
});

test('the page holds what the last answer shown says it has, and nothing of another page', async () => {
    const { h } = await holder(fakeApi());
    h.shown([row('g1', 'add'), row('g2', 'change', OTHER), row('g3', 'ask')]);
    assert.deepEqual(['g1', 'g2', 'g3'].map(h.holds), ['add', undefined, undefined]);
    h.shown([row('g1', 'add', OTHER), row('g2', 'change')]);
    assert.deepEqual(['g1', 'g2'].map(h.holds), [undefined, 'change']);
    h.clear();
    assert.equal(h.holds('g2'), undefined);
});

test('a renewal refused for good ends the holding here; one without an answer does not', async () => {
    for (const [status, held] of [[404, undefined], [undefined, 'change'], [500, 'change']]) {
        const { h, t } = await holder(fakeApi(() => { throw Object.assign(new Error('no'), { status }); }));
        h.shown([row('g1', 'change')]);
        await t.fire();
        assert.equal(h.holds('g1'), held, String(status));
    }
});

test('a page that goes gives its levels back with keepalive; a level set to ask stops the renewals', async () => {
    const api = fakeApi();
    const { h, target } = await holder(api);
    h.shown([row('g1', 'add'), row('g2', 'change')]);
    h.shown([row('g1', 'add'), row('g2', 'ask')]);
    target.dispatchEvent(new Event('pagehide'));
    assert.deepEqual(api.calls, [{ grant: 'g1', level: 'ask', page: PAGE, renew: true, keepalive: true }]);
    assert.equal(h.holds('g1'), undefined);
});

// ---- applying unasked -----------------------------------------------------------------------------------------------------

async function world(over = {}) {
    const { createAutoApply } = await load('agents/proposal-auto.js');
    const { createViewWatch } = await load('agents/view-watch.js');
    const w = {
        state: { paused: false, grants: [{ id: 'g1', level: 'change', level_page: PAGE, paused: false }], proposals: [], renders: [] },
        visible: true, blocked: false, dataset: 'a.zarr', idle: true, accepted: [], refused: [], chosen: [], notices: [], asked: [], position: 3, steps: [], removed: [], ids: ['cell-plot-a'],
        now: 1000, user: new EventTarget(), still: true, waits: 0,
    };
    w.step = (by) => { w.position += by; for (const fn of w.steps) fn({ said: '' }); };
    w.open = () => w.asked.filter((n) => n.open);
    w.act = () => { w.user.dispatchEvent(new Event('keydown')); };
    const host = {
        dataset: () => w.dataset, position: () => w.position, recorded: () => w.recorded !== false, turning: () => false, seen: () => ({ view: w.view ?? `entry ${w.position}`, position: w.position, still: w.still }), onStep: (fn) => { w.steps.push(fn); return () => {}; },
        notify: (title, message) => w.notices.push(message),
        ask: (title, message, choices, options) => {
            if (w.afterFirst) { const then = w.afterFirst; w.afterFirst = null; then(w); }
            return new Promise((resolve) => {
                const notice = { message, choices: choices.map((c) => c.key), options, open: true, answer: (key) => { notice.open = false; resolve(key); } };
                options.handle.cancel = () => notice.answer(null);
                w.asked.push(notice);
            });
        },
        written: async () => { if (w.unwritable) { w.unwritable = false; throw new Error('not written'); } if (w.unwritten) { w.unwritten = false; w.step(1); } },
        undo: async (at) => { if (w.stepping) { w.stepping = false; return false; } w.position = at - 1; w.step(0); },
        panelIds: () => [...w.ids], removePanels: (ids) => { w.removed.push(...ids); w.ids = w.ids.filter((i) => !ids.includes(i)); },
    };
    const released = [];
    const gate = { whenIdle: async (stopped) => { while (!w.idle) { if (stopped()) return false; await new Promise((r) => released.push(r)); } return !stopped(); } };
    w.goIdle = () => { w.idle = true; released.splice(0).forEach((r) => r()); };
    const holder = { holds: () => 'change', choose: async (grant, level) => w.chosen.push([grant, level]) };
    w.auto = createAutoApply({
        api: {}, page: PAGE, holder, gate, state: () => w.state, host: () => host, visible: () => w.visible, blocked: () => w.blocked || !!w.guide, guiding: () => !!w.guide,
        changed: () => { w.changed = (w.changed || 0) + 1; }, noted: () => { if (w.breaks) throw new Error('a repaint that fails'); },
        now: () => w.now, setTimer: (fn) => { w.waits += 1; if (w.landed && w.waits > 3) { w.landed(w); w.landed = null; } setImmediate(fn); },
        watch: createViewWatch({ target: w.user, view: () => host.seen() }),
        accept: async (proposal, options) => {
            const { still, undisturbed, opened, ...rest } = options;
            if (w.answered) { w.answered(w); w.answered = null; }
            if (!still()) { w.refused.push(proposal.id); return { status: 'changed' }; }
            w.accepted.push({ id: proposal.id, ...rest });
            if (w.result) return w.result;
            if (proposal.mode === 'add') { w.ids.push('cell-plot-new'); return { status: 'accepted', position: null }; }
            w.step(1);
            const at = w.position;
            opened();
            if (w.meanwhile) w.meanwhile(w);
            return { status: 'accepted', position: at, told: w.lines ? { filters: w.filters || [], reach: [], losses: [], others: w.lines } : null };
        },
    });
    Object.assign(w, over);
    w.propose = async (id = 'p1', mode = 'replace', extra = {}) => {
        const proposal = { id, grant: 'g1', agent: 'Claude', description: 'bigger points', mode, dataset: 'a.zarr', is_open: true, held_against: 'a.zarr', ...extra };
        w.state.proposals = [proposal];
        w.auto.arrived(proposal);
        await tick();
        return proposal;
    };
    return w;
}

test('a proposal under a level of this page is accepted with auto, announced with Undo and Review, and the button says so for 3 s', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    assert.deepEqual(w.accepted, [{ id: 'p1', auto: true }]);
    assert.match(w.asked[0].message, /changed this view: “bigger points”/);
    assert.deepEqual(w.asked[0].choices, ['undo', 'review']);
    assert.equal(w.asked[0].options.focus, '', 'the notice takes no focus: the next Enter is not its Undo');
    assert.equal(w.auto.acting(), 'Claude');
    w.now += 3001;
    assert.equal(w.auto.acting(), null);
});

test('what the user changes once the change stands, before the server has heard of it, is not the agent\'s: Undo in the notice leaves it', async () => {
    const w = await world({ meanwhile: (it) => { it.view = 'the change, and a size of the user\'s'; } });
    await w.propose();
    await w.auto.settled();
    const at = w.position;
    w.asked[0].answer('undo');
    await tick();
    assert.equal(w.position, at, 'no step back');
    assert.deepEqual(w.open().map((n) => n.choices), [['review']], 'the notice stands, without its Undo');
});

test('why a proposal was not applied when it came is kept: what stood in its way then, also where that ended since', async () => {
    const grant = (level) => ({ paused: false, grants: [{ id: 'g1', level, level_page: PAGE, paused: false }], proposals: [], renders: [] });
    for (const [word, over] of [['before', { state: grant('ask') }], ['before', { state: grant('add') }], ['guide', { guide: true }], ['background', { visible: false }], ['asked', { blocked: true }]]) {
        const w = await world(over);
        await w.propose();
        Object.assign(w, { guide: false, visible: true, blocked: false });
        w.state.grants[0].level = 'change';
        await w.auto.settled();
        assert.deepEqual([w.auto.why('p1'), w.accepted], [word, []]);
    }
    const w = await world({ idle: false });
    await w.propose();
    assert.equal(w.auto.why('p1'), 'trying', 'nothing is said while the page waits for its moment');
    w.guide = true;
    w.goIdle();
    await w.auto.settled();
    assert.equal(w.auto.why('p1'), 'guide', 'a guide began meanwhile');
    const applied = await world();
    await applied.propose();
    await applied.auto.settled();
    assert.equal(applied.auto.why('p1'), 'trying', 'its card does not say that it waits until the next answer takes it away');
    const old = await world();
    old.auto.arrived({ id: 'p0', grant: 'g1', mode: 'add', dataset: 'a.zarr' }, true);
    assert.deepEqual([old.auto.why('p0'), old.accepted], ['before', []], 'one that was there before the page');
});

test('a change that was stopped on its way does not say afterwards that it came before the user allowed it', async () => {
    const stops = { 'a pause': (state, on) => { state.grants[0].paused = on; }, 'a pause of all': (state, on) => { state.paused = on; }, 'a lower choice': (state, on) => { state.grants[0].level = on ? 'ask' : 'change'; } };
    for (const [by, stop] of Object.entries(stops)) {
        const w = await world({ idle: false });
        await w.propose();
        stop(w.state, true);
        w.goIdle();
        await w.auto.settled();
        stop(w.state, false);
        assert.deepEqual([w.auto.why('p1'), w.accepted], ['other', []], by);
    }
});

test('a repaint that fails when a reason is noted keeps no proposal from being applied', async (t) => {
    t.mock.method(console, 'warn', () => {});
    const w = await world({ breaks: true, result: { status: 'names' } });
    await w.propose('p1');
    await w.auto.settled();
    w.result = null;
    await w.propose('p2');
    await w.auto.settled();
    assert.deepEqual(w.accepted.map((a) => a.id), ['p1', 'p2']);
});

test('a proposal that comes before the panels stand waits as a card for good, and its card says no change of the view until there is one', async () => {
    const { createViewWatch } = await load('agents/view-watch.js');
    const w = await world({ view: '', still: false, idle: false });
    await w.propose();
    let shown = { view: '', position: 0, still: false };
    const watch = createViewWatch({ target: new EventTarget(), view: () => shown });
    const came = watch.look();
    assert.equal(watch.differs(came), false, 'not known yet');
    Object.assign(w, { view: 'the link of the user', still: true });       // the page has come to rest
    shown = { view: 'the link of the user', position: 0, still: true };
    w.goIdle();
    await w.auto.settled();
    assert.deepEqual(w.accepted, [], 'it was made for a view this page did not know');
    assert.equal(watch.differs(came), false, 'the first view that is known is the one it came to, for the sentence');
    assert.equal(watch.same(came), false, 'and not for going in without a press');
    shown = { ...shown, view: 'another colour' };
    assert.equal(watch.differs(came), true);
});

test('the notice names what the page found changed, three of them, beside the words of the agent; Review has them all', async () => {
    const w = await world({ lines: ['a', 'b', 'c', 'd', 'e'] });
    await w.propose();
    await w.auto.settled();
    const own = w.asked[0].options.detail;
    assert.match(w.asked[0].message, /changed this view: “bigger points”$/, 'nothing of the page runs on from the words of the agent');
    assert.equal(own.querySelector('strong').textContent, 'What AnnZarro found changed');
    assert.deepEqual(own.querySelectorAll('li').map((li) => li.textContent), ['a', 'b', 'c', 'and 2 more']);
    const other = await world({ lines: [] });
    await other.propose();
    await other.auto.settled();
    assert.equal(other.asked[0].options.detail.textContent, 'AnnZarro found nothing changed.');
});

test('nothing is tried in a hidden tab, on another dataset, under a question, without the holding page, or above the level', async () => {
    const cases = {
        hidden: { visible: false }, 'other dataset': { dataset: 'b.zarr' }, asking: { blocked: true },
        'another page holds it': { state: { grants: [{ id: 'g1', level: 'change', level_page: OTHER }], proposals: [] } },
        'level ask': { state: { grants: [{ id: 'g1', level: 'ask', level_page: null }], proposals: [] } },
        'all paused': { state: { paused: true, grants: [{ id: 'g1', level: 'change', level_page: PAGE }], proposals: [] } },
    };
    for (const [name, over] of Object.entries(cases)) {
        const w = await world(over);
        await w.propose();
        await w.auto.settled();
        assert.deepEqual(w.accepted, [], name);
    }
    const w = await world();
    w.state.grants[0].level = 'add';
    await w.propose('p1', 'replace');
    await w.auto.settled();
    assert.deepEqual(w.accepted, [], 'add does not replace');
    await w.propose('p2', 'add');
    await w.auto.settled();
    assert.deepEqual(w.accepted.map((a) => a.id), ['p2']);
});

test('a page with input waits until idle, and applies nothing if the tab was hidden or the proposal ended while it waited', async () => {
    for (const change of [null, (w) => { w.visible = false; }, (w) => { w.state.proposals = []; }]) {
        const w = await world({ idle: false });
        await w.propose();
        assert.deepEqual(w.accepted, [], 'not while the user is at work');
        if (change) change(w);
        w.goIdle();
        await w.auto.settled();
        assert.equal(w.accepted.length, change ? 0 : 1);
    }
});

test('a refused accept leaves the card and says nothing', async () => {
    const w = await world({ result: { status: 'level', why: 'subset' } });
    await w.propose();
    await w.auto.settled();
    assert.equal(w.asked.length, 0);
    assert.equal(w.auto.acting(), null);
});

test('what is about to be applied unasked is known as such, until it is applied, refused, or held up for long', async () => {
    const asks = await world();
    asks.state.grants[0].level = 'ask';
    assert.equal(asks.auto.trying((await asks.propose()).id), false, 'one the user is asked about waits from the start');

    const refused = await world({ idle: false, result: { status: 'level', why: 'subset' } });
    await refused.propose();
    assert.equal(refused.auto.trying('p1'), true);
    refused.goIdle();
    await refused.auto.settled();
    assert.equal(refused.auto.trying('p1'), false, 'it waits for the user from here on');
    assert.equal(refused.changed, 1, 'and the page draws again, so the notice comes now');

    const held = await world({ idle: false });
    await held.propose();
    held.now += 60000;
    assert.equal(held.auto.trying('p1'), false, 'a hand that never rests does not keep it from being told of');
});

test('one at a time: the second waits for the first', async () => {
    const w = await world({ idle: false });
    const one = await w.propose('p1');
    const two = { ...one, id: 'p2' };
    w.state.proposals = [one, two];
    w.auto.arrived(two);
    w.goIdle();
    await w.auto.settled();
    assert.deepEqual(w.accepted.map((a) => a.id), ['p1', 'p2']);
});

test('a change made after a proposal came makes it wait as a card, unless it was that agent’s own, applied unasked', async () => {
    const two = (one, grant) => ({ ...one, id: 'p2', grant });
    for (const [name, second, meanwhile, applied] of [
        ['two of one agent in a row', 'g1', null, ['p1', 'p2']],
        ['the second of another agent', 'g2', null, ['p1']],
        ['the user undid the first', 'g1', (w) => { w.position -= 1; w.act(); }, ['p1']],
        ['the user undid the first and changed something else', 'g1', (w) => { w.view = 'another view with the same number'; w.act(); }, ['p1']],
        ['the user changed something since', 'g1', (w) => { w.position += 1; w.act(); }, ['p1']],
        ['another view came, and nobody pressed anything since', 'g1', (w) => { w.view = 'a link pasted long before'; }, ['p1']],
        ['panels only arrive, closed', 'g2', (w) => { w.position += 1; w.act(); }, ['p1', 'p2']],
    ]) {
        const w = await world({ idle: false });
        w.state.grants.push({ ...w.state.grants[0], id: 'g2' });
        const one = await w.propose('p1');
        const next = { ...two(one, second), mode: name.startsWith('panels') ? 'add' : 'replace' };
        w.state.proposals = [one, next];
        w.auto.arrived(next);
        w.afterFirst = meanwhile;
        w.goIdle();
        await w.auto.settled();
        assert.deepEqual(w.accepted.map((a) => a.id), applied, name);
    }
});

test('without a press a change goes in only where the page knows that the view is the one the proposal came to', async () => {
    const other = (w) => { w.view = 'another view'; };
    for (const [name, came, meanwhile, landed, applied] of [
        ['nothing happened', {}, () => {}, null, ['p1']],
        ['the user typed on', {}, (w) => { other(w); w.act(); }, null, []],
        ['what was typed before reached the view late', {}, other, null, []],
        ['the same view in another entry', {}, (w) => { w.position += 1; }, null, []],
        ['a view was on its way when it came', { still: false }, (w) => { w.still = true; }, null, []],
        ['a view was on its way when it came, and its plots still draw', { still: false }, (w) => { w.still = true; w.position += 1; other(w); }, null, []],
        ['a view on its way since is waited for, and is another one', {}, (w) => { w.still = false; }, (w) => { w.still = true; w.position += 1; other(w); }, []],
        ['what was on its way did not come', {}, (w) => { w.still = false; }, (w) => { w.still = true; }, ['p1']],
        ['the view it came to had no entry in the history yet', {}, (w) => { w.recorded = false; }, (w) => { w.recorded = true; }, ['p1']],
        ['that entry never came', {}, (w) => { w.recorded = false; }, (w) => { w.state.proposals = []; }, []],
    ]) {
        const w = await world({ idle: false, view: 'the view', landed, ...came });
        await w.propose('p1');
        meanwhile(w);
        w.goIdle();
        await w.auto.settled();
        assert.deepEqual(w.accepted.map((a) => a.id), applied, name);
    }
});

test('the same is asked again once the server has said yes: what the user did meanwhile is not replaced', async () => {
    for (const [name, answered] of [['a key, not in the view yet', (w) => w.act()], ['another view', (w) => { w.view = 'another'; }],
        ['a step begun', (w) => { w.still = false; }], ['another entry', (w) => { w.position += 1; }]]) {
        const w = await world({ view: 'the view', answered });
        await w.propose('p1');
        await w.auto.settled();
        assert.deepEqual([w.accepted, w.refused, w.asked.length], [[], ['p1'], 0], name);
    }
    const adds = await world({ view: 'the view', answered: (w) => w.act() });
    await adds.propose('p1', 'add');
    await adds.auto.settled();
    assert.deepEqual(adds.accepted.map((a) => a.id), ['p1'], 'added panels replace nothing');
});

test('what the user does while a change opens is not taken for the agent\u2019s: its next proposal is a card', async () => {
    const w = await world({ idle: false });
    const one = await w.propose('p1');
    const next = { ...one, id: 'p2' };
    w.state.proposals = [one, next];
    w.auto.arrived(next);
    Object.defineProperty(w, 'result', { get() { w.act(); return null; } });
    w.goIdle();
    await w.auto.settled();
    assert.deepEqual(w.accepted.map((a) => a.id), ['p1']);
});

test('three Undos within an hour set that agent to ask and say so; Undos an hour apart do not', async () => {
    for (const [gap, lowered] of [[60, true], [31 * 60, false]]) {
        const w = await world();
        for (let i = 1; i <= 3; i++) {
            await w.propose(`p${i}`);
            await w.auto.settled();
            w.now += gap * 1000;
            w.position -= 1;                         // the user's Undo, by whatever control
            for (const fn of w.steps) fn({ said: '' });
            for (const fn of w.steps) fn({ said: '' });       // counted once
            await tick();
        }
        assert.deepEqual(w.chosen, lowered ? [['g1', 'ask']] : [], `${gap}`);
        assert.equal(w.notices.some((m) => /asks again: you undid its last 3 changes/.test(m)), lowered);
    }
});

test('the notice’s Undo of added panels removes exactly the ids that arrived', async () => {
    const w = await world();
    await w.propose('p1', 'add');
    await w.auto.settled();
    assert.match(w.asked[0].message, /added 1 panel, closed/);
    w.step(1);
    w.open()[0].answer('undo');
    await tick();
    assert.deepEqual(w.removed, ['cell-plot-new']);
    assert.deepEqual(w.ids, ['cell-plot-a']);
    assert.equal(w.open().length, 0);
});

test('the notice’s Undo of a change steps back to before it, and not further once the user has gone there', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    w.position = 1;                                  // the user went back past it themselves
    w.open()[0].answer('undo');
    await tick();
    assert.equal(w.position, 1);
});

for (const way of ['unwritable', 'stepping']) {
    test(`an Undo of the notice that could not step leaves its button working: ${way}`, async () => {
        const w = await world();
        await w.propose();
        await w.auto.settled();
        w[way] = true;
        w.open()[0].answer('undo');
        await tick();
        assert.equal(w.position, 4);
        assert.equal(w.notices.includes('Undo did nothing: a step is still under way. Press it again.'), way === 'stepping');
        assert.deepEqual(w.open().map((n) => n.choices), [['undo', 'review']]);
        w.open()[0].answer('undo');
        await tick();
        assert.deepEqual([w.position, w.open().length], [3, 0]);
    });
}

const SINCE = /The view was changed since\. Undo at the top goes back step by step\./;
const lines = (notice) => notice.options.detail.querySelectorAll('li').map((li) => li.textContent);

test('the notice’s Undo takes back its change alone: it goes with the next step, whoever made it, and comes back with the way back', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    w.step(1);
    assert.equal(w.open().length, 1);
    assert.deepEqual(w.open()[0].choices, ['review']);
    assert.match(w.open()[0].options.detail.textContent, SINCE);
    const shown = w.asked.length;
    w.step(1);
    assert.equal(w.asked.length, shown, 'not raised anew at every step');
    w.step(-2);
    assert.deepEqual(w.open()[0].choices, ['undo', 'review']);
    w.open()[0].answer('undo');
    await tick();
    assert.deepEqual([w.position, w.open().length], [3, 0], 'one step, and nothing is left to say');
});

test('a press on Undo in the moment of another change takes nothing back and says so', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    w.unwritten = true;                             // on screen, with no entry of the history yet
    w.open()[0].answer('undo');
    await tick();
    assert.equal(w.position, 5);
    assert.deepEqual(w.open().map((n) => n.choices), [['review']]);
    assert.match(w.open()[0].options.detail.textContent, SINCE);
});

test('an edit that went into the entry of the agent’s change is not taken back with it', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    w.view = 'the change of the agent and an edit';
    w.open()[0].answer('undo');
    await tick();
    assert.equal(w.position, 4);
    assert.deepEqual(w.open().map((n) => n.choices), [['review']]);
    assert.match(w.open()[0].options.detail.textContent, SINCE);
});

test('nor after a step more and a step back: what the agent’s change left is noted once', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    w.view = 'the change of the agent and an edit';
    w.step(1);
    w.step(-1);
    w.open()[0].answer('undo');
    await tick();
    assert.equal(w.position, 4);
    assert.deepEqual(w.open().map((n) => n.choices), [['review']]);
    assert.match(w.open()[0].options.detail.textContent, SINCE);
});

test('a change undone at the top takes its notice with it; the one before it is told again, with its Undo', async () => {
    const w = await world();
    for (const id of ['p1', 'p2']) { await w.propose(id, 'replace', { description: id }); await w.auto.settled(); }
    assert.deepEqual(w.open().map((n) => [n.message.includes('“p2”'), n.choices.length]), [[true, 2]], 'one notice for the agent');
    w.step(-1);
    assert.deepEqual(w.open().map((n) => [n.message.includes('“p1”'), n.choices[0]]), [[true, 'undo']]);
    w.step(-1);
    assert.equal(w.open().length, 0);
});

test('a later change does not hide what an earlier one did to a filter; what is left out is counted, with the way to it', async () => {
    const w = await world({ lines: ['a size'], filters: ['Filter of “Cells” taken away: grp < 7.'] });
    await w.propose('p1');
    await w.auto.settled();
    w.filters = [];
    await w.propose('p2');
    await w.auto.settled();
    assert.deepEqual(lines(w.open()[0]), ['a size', 'Filter of “Cells” taken away: grp < 7.', '1 more change: Review']);
    await w.propose('p3');
    await w.auto.settled();
    assert.deepEqual(lines(w.open()[0]), ['a size', 'Filter of “Cells” taken away: grp < 7.', '2 more changes: Review']);
    w.filters = ['b', 'c', 'd', 'e'];
    await w.propose('p4');
    await w.auto.settled();
    w.filters = [];
    await w.propose('p5');
    await w.auto.settled();
    assert.deepEqual(lines(w.open()[0]), ['a size', 'b', 'c', 'd', '6 more changes: Review']);
    w.open()[0].answer(null);                       // the cross
    await tick();
    await w.propose('p6');
    await w.auto.settled();
    assert.deepEqual(lines(w.open()[0]), ['a size'], 'what the user pressed away is not told again');
});

test('a dialog that opens answers nothing: once it is gone the notice is back, with the filters', async () => {
    const w = await world({ lines: [], filters: ['Filter of “Cells” taken away: grp < 7.'] });
    await w.propose();
    await w.auto.settled();
    const [notice] = w.open();
    notice.options.handle.withdrawn = true;         // as main.js `_askNotification` does
    notice.answer(null);
    await tick();
    assert.equal(w.open().length, 0);
    for (const fn of globalThis.document.listeners['hidden.bs.modal']) fn();
    assert.deepEqual(lines(w.open()[0]), ['Filter of “Cells” taken away: grp < 7.']);
});

test('each agent has its own notice; the other’s change is a step after it, and an Undo counts for the one it names', async () => {
    const w = await world();
    w.state.grants.push({ id: 'g2', level: 'change', level_page: PAGE, paused: false });
    for (let i = 0; i < 3; i++) {
        await w.propose(`a${i}`);
        await w.auto.settled();
        await w.propose(`b${i}`, 'replace', { grant: 'g2', agent: 'Other' });
        await w.auto.settled();
        const [first, second] = [/Claude/, /Other/].map((name) => w.open().find((n) => name.test(n.message)));
        assert.deepEqual([first.choices, second.choices], [['review'], ['undo', 'review']]);
        second.answer('undo');
        await tick();
    }
    assert.deepEqual(w.chosen, [['g2', 'ask']], 'three of its changes, and none of the other’s');
});

// ---- the button, the row, the imports ---------------------------------------------------------------------------------------

test('the button says which agent changed the view, over waiting and paused, and nothing when none did', async () => {
    const { buttonState } = await load('agents/button-state.js');
    const state = { grants: [{ status: 'allowed', name: 'x', paused: true }] };
    assert.equal(buttonState(state, 0, 'Claude').label, 'Agents: “Claude” changed this view');
    assert.equal(buttonState(state, 0).state, 'paused');
});

test('of the levels this page holds the strongest is told, whatever their order', async () => {
    const { h } = await holder();
    assert.equal(h.strongest(), undefined);
    for (const [levels, told] of [[['add'], 'add'], [['change', 'add'], 'change'], [['add', 'change'], 'change'], [['ask'], undefined]]) {
        h.shown(levels.map((level, i) => row(`g${i}`, level)));
        assert.equal(h.strongest(), told);
    }
    h.clear();
    assert.equal(h.strongest(), undefined);
});

test('no agents module saves, deletes or renames, or reaches Settings or the administrator (contract 8.4)', () => {
    const dir = new URL('../../../static/js/agents/', import.meta.url);
    const forbidden = /save|delete|write-flag|session-manager-dialog|inline-rename|admin|account|panelset-load-ui/i;
    const calls = /\b(savePanelSet|deletePanelSet|renamePanelSet|saveDatasetPanelSet|setDefaultPanelSet|saveSession|deleteSession)\b/;
    for (const name of fs.readdirSync(dir).filter((f) => f.endsWith('.js'))) {
        const source = fs.readFileSync(new URL(name, dir), 'utf8');
        const imported = [...source.matchAll(/^import[^;]*?from\s+'([^']+)'/gms)].map((m) => m[1]);
        assert.deepEqual(imported.filter((p) => forbidden.test(p)), [], name);
        assert.ok(!calls.test(source), name);
    }
});

test('whether the user did anything is known also while the page opens a view: neither that nor the entry it stands on counts', async () => {
    const { createViewWatch } = await load('agents/view-watch.js');
    const user = new EventTarget();
    let shown = { view: 'mine', position: 3, still: true };
    const watch = createViewWatch({ target: user, view: () => shown });
    const stood = watch.look();
    shown = { view: 'mine', position: 4, still: false };
    assert.deepEqual([watch.undisturbed(stood), watch.untouched(stood)], [true, false]);
    shown = { ...shown, view: 'mine, changed' };
    assert.equal(watch.undisturbed(stood), false, 'the view is another');
    shown = { ...shown, view: 'mine' };
    user.dispatchEvent(new Event('keydown'));
    assert.equal(watch.undisturbed(stood), false, 'typed, and perhaps not in the view yet');
});
