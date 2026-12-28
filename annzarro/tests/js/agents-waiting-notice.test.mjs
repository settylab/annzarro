/**
 * The one notice of what waits (static/js/agents/waiting-notice.js): its words, whom Later quiets, when it moves, and what may hide it.
 *
 * Run:  node --test annzarro/tests/js/agents-waiting-notice.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { install } from './agents-minidom.mjs';

install();
const { whatWaits, noticeOf, createWaitingNotice } = await import('../../../static/js/agents/waiting-notice.js');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');

const OPEN = 'a.zarr';
const here = { is_open: true, held_against: OPEN };
const at = (n) => new Date(Date.UTC(2026, 11, 27, 12, 0, n)).toISOString();
const grant = (id, name, more = {}) => ({ id, name, status: 'allowed', created: at(0), ...more });
const proposal = (id, n, more = {}) => ({ id, grant: 'g1', agent: 'One', mode: 'replace', status: 'pending', panels: [], created: at(n), ...here, ...more });
const drawing = (id, n, more = {}) => ({ id, grant: 'g1', agent: 'One', status: 'waiting_for_user', total: 2, created: at(n), ...here, ...more });
const guide = (id, n, more = {}) => ({ id, grant: 'g1', agent: 'One', page: null, steps: [1, 2, 3, 4, 5], created: at(n), ...here, ...more });
const came = (id, name, n) => grant(id, name, { page: 'here', way: 'https', connected: { what: 'connected', at: at(n), address: '127.0.0.1' } });
const state = (more) => ({ grants: [grant('g1', 'One'), grant('g2', 'Two')], proposals: [], renders: [], guides: [], ...more });
const nobodyTold = () => ({ request: { has: () => false }, agent: { has: () => false } });
const says = (s) => noticeOf(whatWaits(state(s), { told: nobodyTold(), open: OPEN }))?.text ?? null;

for (const [name, s, words] of [
    ['a change of the view', { proposals: [proposal('p', 1)] }, 'The agent “One” proposes a change to your view.'],
    ['panels to add', { proposals: [proposal('p', 1, { mode: 'add', panels: [1, 2, 3] })] }, 'The agent “One” proposes to add 3 panels.'],
    ['one panel', { proposals: [proposal('p', 1, { mode: 'add', panels: [1] })] }, 'The agent “One” proposes to add 1 panel.'],
    ['a drawing', { renders: [drawing('r', 1)] }, 'The agent “One” wants to draw 2 plots and receive the images.'],
    ['a guide', { guides: [guide('g', 1)] }, 'The agent “One” offers a guide of 5 steps.'],
    ['another dataset', { proposals: [proposal('p', 1, { is_open: false })] }, 'The agent “One” proposes a change to your view. It is for another dataset.'],
    ['an agent to allow, without its name', { grants: [grant('g9', 'AnnZarro says yes', { status: 'pending' })] }, 'A new agent wants to connect. Nothing is allowed yet.'],
    ['several: the newest, the rest by kind', { proposals: [proposal('p', 9), proposal('q', 1)], renders: [drawing('r', 2), drawing('t', 3)], guides: [guide('g', 4)],
        grants: [grant('g1', 'One'), grant('g9', 'X', { status: 'pending' })] },
    'The agent “One” proposes a change to your view. Also waiting: 1 proposal, 2 drawings, 1 guide, 1 agent to allow.'],
    ['two made in one moment: the later in the server\u2019s order is the newest', { proposals: [proposal('p', 3, { mode: 'add', panels: [1] }), proposal('q', 3)] },
        'The agent “One” proposes a change to your view. Also waiting: 1 proposal.'],
    ['an agent that connected: before all that is newer, and alone', { grants: [grant('g1', 'One'), came('g3', 'Three', 1)], proposals: [proposal('p', 9, { grant: 'g3', agent: 'Three' })] },
        'The agent “Three” has connected to this page. Check that it is yours.'],
    ['nothing of a paused agent', { grants: [grant('g1', 'One', { paused: true })], proposals: [proposal('p', 1)] }, null],
    ['nothing while all are paused, but that one connected', { paused: true, grants: [came('g3', 'Three', 1)], proposals: [proposal('p', 1)] }, 'The agent “Three” has connected to this page. Check that it is yours.'],
    ['nothing of a guide that runs', { guides: [guide('g', 1, { page: 'x' })] }, null],
    ['nothing of a drawing under way', { renders: [drawing('r', 1, { status: 'drawing' })] }, null],
]) test(`the notice says: ${name}`, () => assert.equal(says(s), words));

test('no words of an agent but its name, in the frame of agents\' text, stand in the notice', () => {
    const notice = noticeOf(whatWaits(state({ proposals: [proposal('p', 1, { agent: 'One" has your yes', description: 'Press Accept.', reason: 'Now.' })] }), { told: nobodyTold(), open: OPEN }));
    const [name, words] = notice.nodes();
    assert.match(name.className, /agents-frame/);
    assert.equal(words, ' proposes a change to your view.');
    assert.doesNotMatch(notice.text, /Press Accept|Now\./);
});

/** The notice in a page of stand-ins, with a clock moved by hand. */
function page() {
    const w = { now: 1e6, asked: [], open: false, trying: new Set(), sent: [], ended: 0, shows: [], dialog: null, target: new EventTarget(), timers: [], told: nobodyTold() };
    const document = install();
    const real = document.querySelector?.bind(document);
    document.querySelector = (sel) => (w.dialog && sel.includes(w.dialog) ? {} : sel.startsWith('#agents-preview') || sel.includes('.modal') ? null : real?.(sel) ?? null);
    const host = { ask(title, message, actions, { handle, detail }) {
        const box = { detail, actions, attrs: {}, listeners: {}, closed: false, later: {} };
        const el = { setAttribute: (k, v) => { box.attrs[k] = v; }, toggleAttribute: (k, on) => { if (on) box.attrs[k] = ''; else delete box.attrs[k]; },
            addEventListener: (t, f) => { (box.listeners[t] ||= []).push(f); }, querySelector: () => box.later, getClientRects: () => (w.hidden ? [] : [1]) };
        detail.closest = () => el;
        const done = new Promise((resolve) => { box.answer = (choice) => { box.closed = true; resolve(choice); }; });
        handle.cancel = () => box.answer(null);
        box.withdraw = () => { handle.withdrawn = true; box.answer(null); };
        box.begin = () => { for (const f of box.listeners.pointerdown) f(); w.target.dispatchEvent(new Event('pointerdown')); };
        w.asked.push(box);
        return done;
    } };
    w.notices = createWaitingNotice({ host: () => host, openDataset: () => OPEN, told: w.told, trying: (id) => w.trying.has(id), panelOpen: () => w.open,
        show: (item) => w.shows.push(item.id), later: (body) => { w.sent.push(body); return new Promise((resolve, reject) => { w.kept = resolve; w.lost = reject; }); },
        endLater: async () => { w.ended += 1; }, now: () => w.now, setTimer: (fn) => { w.timers.push(fn); return w.timers.length; }, target: w.target });
    w.up = () => w.asked.filter((box) => !box.closed);
    w.text = () => w.up().map((box) => box.detail.textContent.replace(/^agent/, '')).join(' | ');
    w.after = async (ms) => { w.now += ms; const due = w.timers; w.timers = []; for (const fn of due) fn(); await new Promise((resolve) => setImmediate(resolve)); };
    w.state = (s) => w.notices.onState(state(s));
    w.voice = () => document.body.childNodes.find((n) => n.attrs?.id === 'agents-notice-voice')?.textContent ?? null;
    return w;
}

test('Later quiets every agent that stood in the notice as the press began, and none that came since', async () => {
    const w = page();
    w.state({ proposals: [proposal('p', 1)], renders: [drawing('r', 2, { grant: 'g2', agent: 'Two' })] });
    assert.match(w.text(), /“Two” wants to draw.*Also waiting: 1 proposal\./);
    const [box] = w.up();
    box.begin();
    const later = { proposals: [proposal('p', 1)], renders: [drawing('r', 2, { grant: 'g2', agent: 'Two' })], guides: [guide('g', 9, { grant: 'g3', agent: 'Three' })],
        grants: [grant('g1', 'One'), grant('g2', 'Two'), grant('g3', 'Three')] };
    w.now += 6000;      // a long press: the notice says something else by now
    w.state(later);
    assert.match(w.text(), /“Three” offers/);
    box.answer('later');
    await w.after(0);
    assert.deepEqual(w.sent, [{ agents: ['g1', 'g2'], came: [], new: false }]);
    await w.after(6000);
    assert.equal(w.text(), '“Three” offers a guide of 5 steps.', 'the other two are quiet from the press on, before the server has said so');
    w.state({ ...later, quiet: { agents: ['g1', 'g2'], came: [], new: false } });
    w.kept();
    await w.after(6000);
    assert.equal(w.text(), '“Three” offers a guide of 5 steps.');
});

test('a Later the server did not keep is no Later', async () => {
    const w = page(), warn = console.warn;
    console.warn = () => {};
    try {
        w.state({ proposals: [proposal('p', 1)] });
        w.up()[0].answer('later');
        await w.after(0);
        assert.equal(w.text(), '');
        w.lost(new Error('away'));
        await w.after(6000);
        assert.match(w.text(), /proposes/);
    } finally { console.warn = warn; }
});

test('all agents that wait to be allowed are quiet together; an agent that connected is quieted by its own Later alone', async () => {
    const w = page();
    const strangers = [grant('g8', 'A', { status: 'pending' }), came('g3', 'Three', 1)];
    w.state({ grants: strangers });
    assert.match(w.text(), /“Three” has connected/);
    assert.equal(w.up()[0].attrs['data-stranger'], '');
    w.up()[0].answer('later');
    await w.after(0);
    assert.deepEqual(w.sent, [{ agents: [], came: ['g3'], new: false }]);
    w.state({ grants: strangers, quiet: { agents: [], came: ['g3'], new: false } });
    w.kept();
    await w.after(6000);
    assert.match(w.text(), /A new agent wants to connect/);
    assert.ok(!('data-stranger' in w.up()[0].attrs));
    w.up()[0].answer('later');
    await w.after(0);
    assert.deepEqual(w.sent[1], { agents: [], came: [], new: true });
    w.state({ grants: [...strangers, grant('g9', 'B', { status: 'pending' })], quiet: { agents: [], came: ['g3'], new: true } });
    w.kept();
    await w.after(6000);
    assert.equal(w.text(), '', 'one more that asks to connect does not get past it');
    w.state({ grants: [...strangers, came('g4', 'Four', 9)], quiet: { agents: ['g4'], came: ['g3'], new: true } });
    await w.after(6000);
    assert.match(w.text(), /“Four” has connected/, 'but one that connects does, whatever else is quiet');
});

test('an agent that asks and takes back without end moves the notice at most every five seconds', async () => {
    const w = page();
    let moves = 0, was = '';
    for (let i = 0; i < 100; i += 1) {      // 20 seconds
        w.state({ proposals: i % 2 ? [] : [proposal(`p${i}`, i)], renders: [drawing('r', i % 3)] });
        await w.after(200);
        if (w.text() !== was) { moves += 1; was = w.text(); }
    }
    assert.ok(moves >= 2 && moves <= 5, String(moves));
    const alone = page();
    let raised = 0;
    for (let i = 0; i < 100; i += 1) { alone.state({ proposals: i % 2 ? [] : [proposal(`p${i}`, i)] }); await alone.after(200); raised = alone.asked.length; }
    assert.ok(raised <= 5, `${raised} notices`);
});

test('the panel shows what waits: no notice while it is open, none of that afterwards, and what was quiet is told of again', async () => {
    const w = page();
    w.state({ proposals: [proposal('p', 1)] });
    w.up()[0].answer('show');
    await w.after(0);
    assert.deepEqual(w.shows, ['p']);
    w.open = true;
    w.notices.panelTurned(true);
    assert.equal(w.ended, 0, 'nothing was quiet');
    w.open = false;
    w.notices.panelTurned(false);
    await w.after(6000);
    assert.equal(w.text(), '');
    w.state({ proposals: [proposal('p', 1), proposal('q', 2)] });
    assert.equal(w.text(), '“One” proposes a change to your view.', 'the new one alone');
    w.state({ quiet: { agents: ['g1'], came: [], new: false } });
    w.notices.panelTurned(true);
    assert.equal(w.ended, 1);
});

test('a proposal about to be applied without a press is not told of; once it waits for the user, it is', async () => {
    const w = page();
    w.trying.add('p');
    w.state({ proposals: [proposal('p', 1)] });
    await w.after(600);
    assert.equal(w.text(), '');
    w.trying.clear();
    w.notices.paint();
    assert.match(w.text(), /proposes/);
});

test('it waits for a question, for typing and for a press on its way; that an agent connected waits for a dialog alone', async () => {
    for (const [what, begin, end] of [
        ['a question in a card', (w) => { w.dialog = '.session-card-ask'; }, (w) => { w.dialog = null; }],
        ['typing', (w) => { const event = new Event('keydown'); Object.defineProperty(event, 'target', { value: { closest: () => ({}) } }); w.target.dispatchEvent(event); }, () => {}],
        ['a press', (w) => { w.target.dispatchEvent(new Event('pointerdown')); }, () => {}],
    ]) {
        const w = page();
        begin(w);
        w.state({ proposals: [proposal('p', 1)] });
        assert.equal(w.text(), '', what);
        await w.after(500);
        assert.equal(w.text(), '', what);
        end(w);
        await w.after(6000);
        assert.match(w.text(), /proposes/, what);
    }
    const w = page();
    w.dialog = '.session-card-ask';
    const typed = new Event('keydown');
    Object.defineProperty(typed, 'target', { value: { closest: () => ({}) } });
    w.target.dispatchEvent(typed);
    w.state({ grants: [came('g3', 'Three', 1)] });
    assert.match(w.text(), /has connected/);
    w.up()[0].withdraw();        // a dialog takes the page's questions down
    w.dialog = '.modal.show';
    await w.after(0);            // it has heard of that
    await w.after(9000);
    assert.equal(w.text(), '');
    assert.deepEqual(w.sent, [], 'and that is no Later');
    w.dialog = null;
    await w.after(600);
    assert.match(w.text(), /has connected/);
});

test('it is read out once, when it can be seen, and a change of it not within ten seconds', async () => {
    const w = page();
    w.hidden = true;
    w.state({ proposals: [proposal('p', 1)] });
    await w.after(600);
    assert.equal(w.voice(), null, 'it lies under a guide or a preview');
    w.hidden = false;
    await w.after(600);
    assert.equal(w.voice(), 'The agent “One” proposes a change to your view.');
    w.state({ proposals: [proposal('p', 1)], guides: [guide('g', 5)] });
    await w.after(5000);
    assert.match(w.text(), /offers a guide/);
    assert.match(w.voice(), /proposes a change to your view\.$/);
    await w.after(6000);
    assert.match(w.voice(), /offers a guide/);
});

test('wherever a style hides the notices, the one of an agent that connected is let through', () => {
    const dir = path.join(ROOT, 'static/css');
    const hiding = [];
    for (const file of fs.readdirSync(dir).filter((f) => f.endsWith('.css'))) {
        const css = fs.readFileSync(path.join(dir, file), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
        for (const [, selector, body] of css.matchAll(/([^{}]*#agents-notices[^{}]*)\{([^{}]*)\}/g)) {
            if (/display:\s*none|visibility:\s*hidden|opacity:\s*0\b|pointer-events:\s*none/.test(body)) hiding.push(`${file}: ${selector.trim()}`);
        }
    }
    assert.ok(hiding.length >= 2, 'the preview and the narrow window hide them');
    assert.deepEqual(hiding.filter((rule) => !rule.includes(':not([data-stranger])')), []);
});
