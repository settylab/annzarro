// The prompt's Copy, and which version a pasted code carries (contract 0.10.0, 6.5 and 6.3 step 3).
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const { createGiveSection } = await import('../../../static/js/agents/panel-give.js');
const { createPasting } = await import('../../../static/js/agents/pasting.js');
const { createTold } = await import('../../../static/js/agents/told.js');
const { buttonState } = await import('../../../static/js/agents/button-state.js');
const { messageCount } = await import('../../../static/js/agents/panel-requests.js');

const CONNECT = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF';
const NEWER = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-AAAA-AAAA-AAAA-AAAA-AAAA-';
const CODE = 'AZA1-3R2D-ZG3B-9E67-MV38-RBPH-V47C-EXM4-FFN6-99A6-KEXC-JK';
const LOC = { hostname: 'lab.example.org', protocol: 'https:', origin: 'https://lab.example.org', port: '' };
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

const fire = (el, type) => { for (const f of el.listeners[type] || []) f({ defaultPrevented: false }); };

beforeEach(() => {
    const doc = install();
    globalThis.location = LOC;
    // Bootstrap's dialog as openDialog listens to it, and a box that is ticked where its attribute says so
    globalThis.bootstrap = { Modal: class { constructor(el) { this.el = el; } show() { fire(this.el, 'shown.bs.modal'); } hide() { fire(this.el, 'hide.bs.modal'); fire(this.el, 'hidden.bs.modal'); } dispose() {} } };
    const proto = Object.getPrototypeOf(doc.body);
    if (!('checked' in proto)) Object.defineProperty(proto, 'checked', { get() { return 'checked' in this.attrs; } });
});
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; delete globalThis.location; });

const { checkCharacters } = await import('../../../static/js/agents/request-code.js');
const newer = () => { const body = NEWER.slice(5).replace(/-/g, ''); return `${NEWER}${checkCharacters(body)}`; };

/** The section on a server that answers each question for the prompt with the next of `answers` (an Error: it refuses). */
async function give(answers, copies, env = {}) {
    const w = { asked: 0, copied: [], clock: 0 };
    const api = { makePrompt: async () => { const next = answers[Math.min(w.asked, answers.length - 1)]; w.asked += 1; if (next instanceof Error) throw next; return { connect: next, expires: '2099-01-01T00:00:00Z' }; } };
    w.section = createGiveSection({ api, getState: () => ({ policy: { reach: {} } }), instance: () => '3f9c21ab6d0e4c57a1b2c3d4e5f60718', isOpen: () => true, paste: async () => null, location: LOC,
        copy: async (text) => { w.copied.push(text); return copies ? copies.shift() : true; }, now: () => w.clock, ...env });
    globalThis.document.body.append(w.section.el);
    w.section.refresh();
    await settle();
    w.text = () => w.section.el.textContent;
    w.press = async (label) => { w.section.el.all().find((n) => n.tagName === 'BUTTON' && n.textContent === label).click(); await settle(); };
    return w;
}

test('Copy takes the prompt inside the press and asks for it anew; the same answer is not copied twice', async () => {
    const w = await give([CONNECT]);
    assert.ok(w.text().includes(CONNECT));
    await w.press('Copy');
    assert.equal(w.asked, 2);
    assert.equal(w.copied.length, 1);
    assert.match(w.text(), /Copied\. Paste it into your agent/);
});

test('the prompt names the other way on a hosted site, and to no visitor', async () => {
    for (const [state, named] of [[{ policy: { reach: { hosted: true } } }, true], [{ visitor: true, policy: { reach: { hosted: true } } }, false], [{ policy: { reach: {} } }, false]]) {
        const w = await give([CONNECT], null, { getState: () => state });
        assert.equal(w.text().includes('"Other ways to connect"'), named, JSON.stringify(state));
        w.section.el.remove?.();
    }
});

test('another answer is copied and shown', async () => {
    const w = await give([CONNECT, newer()]);
    await w.press('Copy');
    assert.deepEqual(w.copied.map((t) => /AZC1\S+/.exec(t)[0]), [CONNECT, newer()]);
    assert.ok(w.text().includes(newer()) && !w.text().includes(CONNECT));
});

test('a browser that copies only inside the press: what is shown stays what the clipboard holds', async () => {
    const w = await give([CONNECT, newer()], [true, false]);
    await w.press('Copy');
    assert.match(w.text(), /Copied/);
    assert.ok(w.text().includes(CONNECT) && !w.text().includes(newer()));
    const none = await give([CONNECT], [false]);
    await none.press('Copy');
    assert.match(none.text(), /Could not copy: select the prompt and copy it/);
});

test('a prompt is not asked for over and over where this computer\'s clock is wrong', async () => {
    let asked = 0;
    const section = createGiveSection({ api: { makePrompt: async () => { asked += 1; return { connect: CONNECT, expires: '2000-01-01T00:00:00Z' }; } }, getState: () => ({ policy: { reach: {} } }),
        instance: () => '3f9c21ab6d0e4c57a1b2c3d4e5f60718', isOpen: () => asked < 50, paste: async () => null, location: LOC, copy: async () => true });
    section.refresh();
    await settle();
    assert.equal(asked, 1);
    assert.ok(section.el.textContent.includes(CONNECT));
});

test('a prompt that stood too long is never copied as it is: the new one is, or the user is asked for one more press', async () => {
    const w = await give([CONNECT, newer()]);
    w.clock = 26 * 60 * 1000;
    await w.press('Copy');
    assert.deepEqual(w.copied.map((t) => /AZC1\S+/.exec(t)[0]), [newer()]);
    assert.match(w.text(), /Copied/);
    const strict = await give([CONNECT, newer()], [false, true]);
    strict.clock = 26 * 60 * 1000;
    await strict.press('Copy');
    assert.match(strict.text(), /press Copy once more/);
    assert.ok(strict.text().includes(newer()));
    await strict.press('Copy');
    assert.match(strict.text(), /Copied/);
});

test('nobody is asked where the agent runs, and the field for the code always stands there', async () => {
    const reach = { listen_loopback: true, server_port: 8050, local_connect: true };
    const w = await give([CONNECT], null, { location: { hostname: '127.0.0.1', protocol: 'http:', origin: 'http://127.0.0.1:8050', port: '8050' }, getState: () => ({ policy: { reach } }) });
    assert.equal(w.section.el.all().filter((n) => n.attrs.type === 'radio').length, 0);
    assert.ok(w.text().includes(CONNECT) && w.section.el.all().some((n) => n.attrs.id === 'agents-paste'));
    assert.match(w.text(), /under your account needs no code: its request appears under For you/);
    assert.doesNotMatch((await give([CONNECT])).text(), /needs no code/, 'not where such an agent needs one');
});

test('an answer without a prompt is said, and is not asked for again by itself', async () => {
    let asked = 0;
    const w = await give([CONNECT], null, { api: { makePrompt: async () => { asked += 1; if (asked > 20) throw new Error('over and over'); return {}; } } });
    assert.equal(asked, 1);
    assert.match(w.text(), /AnnZarro did not give a prompt/);
});

test('a server that does not answer is said, and Retry asks', async () => {
    const w = await give([new Error('x'), CONNECT]);
    assert.match(w.text(), /AnnZarro did not give a prompt/);
    await w.press('Retry');
    assert.ok(w.text().includes(CONNECT));
});

// ---- the paste
function pasting(state, answer) {
    const sent = [];
    const paste = createPasting({ state: () => state.now, datasets: () => [{ path: 'a.zarr', label: 'a' }], page: () => 'a'.repeat(16), look: async () => {}, shown: (id) => sent.push(`shown ${id}`), notDone: (e) => `not done ${e.code}`,
        ask: (call) => call({ paste: (body) => { sent.push(body.version); return answer(body); } }) });
    const press = async (code) => {
        const said = paste(code);
        await settle();
        const dialog = globalThis.document.body.all().find((n) => String(n.className).includes('agents-dialog'));
        dialog.all().find((n) => n.tagName === 'BUTTON' && n.textContent === 'Allow').click();
        return said;
    };
    return { sent, paste, press };
}
const refuse = (status, code, data = {}) => { throw Object.assign(new Error(code), { status, code, data }); };

test('a paste carries the user\'s version, and the request\'s own where this code waits already', async () => {
    const state = { now: { version: 'u1', grants: [], requests: [], policy: {} } };
    const p = pasting(state, async () => ({ id: 'r1' }));
    assert.equal(await p.press(CODE), null);
    state.now = { ...state.now, requests: [{ id: 'r1', request: CODE, version: 'r-v' }] };
    assert.equal(await p.press(CODE), null);
    assert.deepEqual(p.sent, ['u1', 'shown r1', 'r-v', 'shown r1']);
});

test('after a refusal the next press carries the version the refusal told, until the state shown is another', async () => {
    const state = { now: { version: 'u1', grants: [], requests: [], policy: {} } };
    const p = pasting(state, async (body) => (body.version === 'told' ? { id: 'r1' } : refuse(409, 'state_moved', { version: 'told' })));
    assert.match(await p.press(CODE), /Something changed before this choice arrived/);
    assert.equal(await p.press(CODE), null);
    assert.match(await p.press(CODE), /Something changed/);
    state.now = { ...state.now, version: 'u2' };
    await p.press(CODE);
    assert.deepEqual(p.sent.filter((v) => !v.startsWith('shown')), ['u1', 'told', 'u1', 'u2']);
});

test('each refusal has its sentence, and a locked page says nothing here', async () => {
    const state = { now: { version: 'u1', grants: [], requests: [], policy: {} } };
    for (const [status, code, said] of [[409, 'no_invitation', /This prompt is too old/], [403, 'too_many_agents', /Five agents are allowed or waiting/], [400, 'copied_wrongly', /copied wrongly/], [500, 'boom', /not done boom/], [403, 'locked', /^$/]]) {
        assert.match(await pasting(state, async () => refuse(status, code)).press(CODE), said, code);
    }
    assert.match(await pasting(state).paste('hello'), /That is not a request code/);
});

// ---- what waits for the user's word
test('a line counts until it is dismissed, in this tab or after a reload, and again when the agent comes another way', () => {
    const held = {};
    const storage = { getItem: (k) => held[k] ?? null, setItem: (k, v) => { held[k] = v; } };
    const told = () => ({ request: createTold(storage, 'x'), agent: createTold(storage, 'y') });
    const row = { id: 'g1', status: 'allowed', page: 'here', way: 'encrypted', connected: { what: 'connected', at: 't1', address: '127.0.0.1' } };
    const state = { grants: [row, { ...row, id: 'g2', page: 'open' }], requests: [{ id: 'r1', status: 'ended', ended: 'page_closed' }, { id: 'r2', status: 'ended', ended: 'not_allowed' }, { id: 'r3', status: 'waiting', ended: null }] };
    assert.equal(messageCount(state, told()), 2);
    told().agent.add('g1 t1');
    told().request.add('r1 ended');
    assert.equal(messageCount(state, told()), 0);
    assert.equal(messageCount({ ...state, grants: [{ ...row, connected: { ...row.connected, what: 'readable', at: 't2' } }] }, told()), 1);
    assert.equal(buttonState({ grants: [] }, Date.now(), null, 1).label, 'Agents: 1 message is waiting');
    const paused = { grants: [{ id: 'g1', status: 'allowed', paused: true }] };
    assert.equal(buttonState(paused, Date.now()).state, 'paused');
    assert.equal(buttonState(paused, Date.now(), null, 1).badge, 1, 'a pause hides no message');
    const refusing = createTold({ getItem() { throw new Error('no'); }, setItem() { throw new Error('no'); } }, 'x');
    refusing.add('a');
    assert.equal(refusing.has('a'), true, 'for this load');
});
