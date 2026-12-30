// What the page says of an agent's way and name, and a text with two codes (contract 0.10.0, section 10 and 6.3).
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const { arrivalCards, elsewhereLines } = await import('../../../static/js/agents/panel-requests.js');
const { agentsSection } = await import('../../../static/js/agents/panel-agents.js');
const { createPauseButtons } = await import('../../../static/js/agents/pause-button.js');
const { createGiveSection } = await import('../../../static/js/agents/panel-give.js');
const { requestsSection, allowedLines, messageCount } = await import('../../../static/js/agents/panel-requests.js');
const { openDialog, closeQuestions } = await import('../../../static/js/agents/modal.js');
const { readRequestCode, checkCharacters } = await import('../../../static/js/agents/request-code.js');

const WAYS = { encrypted: 'encrypted', http: 'not encrypted (http)', https: 'through this site\u2019s https' };
const LONG = { encrypted: 'encrypted.', http: 'not encrypted (http): others on the network can read what it sends and receives.', https: 'through this site\u2019s https: the site can read what it sends and receives.' };
const grant = (over = {}) => ({ id: 'a1', name: 'Claude Code', status: 'allowed', created: '2026-12-19T10:00:00Z', datasets: [], scopes: {}, page: 'here', version: '1', same_name_as: null,
    connected: { what: 'connected', at: '2026-12-19T10:00:00Z', address: '192.0.2.7' }, ...over });
const ctx = { act() {}, pauseButton: createPauseButtons(() => {}).make, names: {}, told: { agent: { has: () => false }, request: { has: () => false } } };
const text = (nodes) => nodes.map((n) => n.textContent).join('|');

beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; });

test('who came, and the agent\'s row, name the way of its last request', () => {
    for (const way of Object.keys(WAYS)) {
        const state = { grants: [grant({ way })], policy: {} };
        assert.ok(text(arrivalCards(state, ctx)).includes(` connected from 192.0.2.7, ${LONG[way]} Does your agent say so?`), way);
        assert.ok(text(arrivalCards({ ...state, grants: [grant({ way, connected: { what: 'readable', at: 'x', address: '192.0.2.7' } })] }, ctx)).includes(` now connects ${LONG[way]}`), way);
        assert.ok(text(agentsSection(state, ctx)).includes(`\u00b7 ${WAYS[way]}`), way);
    }
});

test('an agent that was allowed by all it is known by has one line with Remove, and nothing to answer or to count', () => {
    const acts = [], allowed = grant({ way: 'encrypted', connected: { what: 'allowed', at: 'x', address: '127.0.0.1' } });
    const state = { grants: [allowed], policy: {} };
    assert.deepEqual([arrivalCards(state, ctx).length, messageCount(state, ctx.told)], [0, 0]);
    const [line, ...more] = allowedLines(state, { ...ctx, act: (...a) => acts.push(a) });
    assert.match(line.textContent, /Claude Code.* may use this page, as you allowed it\.Remove$/);
    assert.equal(more.length, 0);
    const [remove, ...others] = line.querySelectorAll('button');
    assert.equal(others.length, 0);
    remove.listeners.click[0]({ stopPropagation() {} });
    assert.equal(acts[0][0], 'a1');
    assert.equal(allowedLines({ grants: [{ ...allowed, page: 'open' }, { ...allowed, status: 'pending' }, grant({ way: 'http' })] }, ctx).length, 0);
});

test('an agent named like another one is said to be another one', () => {
    const state = { grants: [grant({ way: 'http', same_name_as: 'b2' }), grant({ id: 'b2', way: 'http', page: 'open' })], policy: {} };
    assert.match(text(arrivalCards(state, ctx)), /You already have an agent named .*Claude Code.*This is another one\./);
});

test('a page that came over plain http from another computer says so above the prompt, and no other does', async () => {
    const connect = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF';
    for (const [protocol, said] of [['http:', true], ['https:', false]]) {
        const location = { hostname: 'lab.example.org', protocol, origin: `${protocol}//lab.example.org`, port: '' };
        const section = createGiveSection({ api: { makePrompt: async () => ({ connect }) }, getState: () => ({ policy: { reach: {} } }), instance: () => '3f9c21ab6d0e4c57a1b2c3d4e5f60718', isOpen: () => true, paste: async () => null, location, copy: async () => true });
        section.refresh();
        await new Promise((resolve) => setTimeout(resolve, 5));
        assert.ok(section.el.textContent.includes(connect));
        assert.equal(section.el.textContent.includes('This page reached you unencrypted.'), said, protocol);
    }
});

test('a text with two different codes is not read as either of them; the same code twice is one', () => {
    const made = (letter) => { const body = letter.repeat(40); return `AZA1-${(body + checkCharacters(body)).match(/.{1,4}/g).join('-')}`; };
    assert.deepEqual(readRequestCode(`${made('B')}\n${made('C')}`), { error: 'several_codes' });
    assert.deepEqual(readRequestCode(`${made('B')} and again ${made('B').toLowerCase()}`), { code: made('B') });
});

test('the tick for the view stands only in the agent\'s own page', () => {
    for (const [page, there] of [['here', true], [undefined, true], ['open', false], ['closed', false]]) {
        assert.equal(text(agentsSection({ grants: [grant({ way: 'http', page })], policy: {} }, ctx)).includes('Can see my current view'), there, page);
    }
});

test('a waiting code says to tell the agent; a code whose agent came already does not wait', () => {
    const request = { id: 'r1', request: 'AZA1-X', status: 'waiting', ended: null, came: false, here: true, expires: '2026-12-19T10:10:00Z' };
    assert.match(text(requestsSection({ requests: [request] }, ctx)), /Waiting for the agent with this code\..*Tell your agent that you allowed it\..*Deny/);
    const came = text(requestsSection({ requests: [{ ...request, came: true }] }, ctx));
    assert.match(came, /The agent with this code came already.*Dismiss/);
    assert.doesNotMatch(came, /Waiting|Deny/);
});

test('without an open dataset step 1 says so, and no longer once one is open; a refused paste marks the field', async () => {
    const location = { hostname: 'lab.example.org', protocol: 'https:', origin: 'https://lab.example.org', port: '' };
    let open = false;
    const section = createGiveSection({ api: { makePrompt: async () => { throw new Error('no'); } }, getState: () => ({ policy: { reach: {} } }), instance: () => '3f9c21ab6d0e4c57a1b2c3d4e5f60718', isOpen: () => true, paste: async () => 'Wrong.', location, hasDataset: () => open });
    section.refresh();
    assert.ok(section.el.textContent.includes('Open a dataset first, or press Choose datasets\u2026 when you allow the agent'));
    open = true;
    section.refresh();
    assert.ok(!section.el.textContent.includes('Open a dataset first'));
    const field = section.el.all().find((n) => n.attrs && n.attrs.id === 'agents-paste');
    section.el.all().find((n) => n.tagName === 'BUTTON' && n.textContent.startsWith('Continue')).click();
    await new Promise((resolve) => setTimeout(resolve, 5));
    assert.equal(field.attrs['aria-invalid'], 'true');
    section.forget();
    assert.equal(field.attrs['aria-invalid'], undefined);
});

test('a lock closes the open question, also one that is still fading in, and leaves the unlock dialog', () => {
    const fire = (el, type) => { for (const f of el.listeners[type] || []) f({ defaultPrevented: false }); };
    // Bootstrap refuses to hide a dialog before it is shown
    globalThis.bootstrap = { Modal: class { constructor(el) { this.el = el; el.modal = this; this.ready = false; } show() {} faded() { this.ready = true; fire(this.el, 'shown.bs.modal'); } dispose() {}
        hide() { if (this.ready) { fire(this.el, 'hide.bs.modal'); fire(this.el, 'hidden.bs.modal'); } } } };
    try {
        const gone = [];
        const make = (title, more) => { const d = openDialog({ title, body: [], footer: [], onHidden: () => gone.push(title), ...more }); d.show(); return d.el.modal; };
        make('shown').faded();
        const fading = make('fading');
        make('unlock', { stays: true }).faded();
        closeQuestions();
        assert.deepEqual(gone, ['shown']);
        fading.faded();
        assert.deepEqual(gone, ['shown', 'fading']);
    } finally { delete globalThis.bootstrap; }
});

test('a dataset whose values the agent may read says so in its own lines, and no other does', () => {
    const [one, two] = ['/data/x.zarr', '/data/y.zarr'], images = 'ask';
    const held = grant({ way: 'http', datasets: [one, two], scopes: { [one]: { images, values: true }, [two]: { images, values: false } } });
    const said = (policy) => agentsSection({ grants: [held], policy }, ctx)[1].querySelectorAll('.agents-one-dataset')
        .map((n) => n.textContent.includes('Also the values: exact coordinates and the numbers of plots.'));
    assert.deepEqual(said({ images: 'on', values: true }), [true, false]);
    assert.deepEqual(said({ images: 'on', values: false }), [false, false], 'the administrator allows none');
});

test('where the agent calls a dataset otherwise than the page, its row and the card that it connected say so', () => {
    const one = '/data/lab/x.zarr', two = '/more/lab/x.zarr', third = '/data/y.zarr';
    const names = { [one]: 'lab/x.zarr', [two]: 'more/lab/x.zarr', [third]: 'y.zarr' };
    const held = grant({ way: 'http', datasets: [one, two, third], agent_calls: { [one]: 'lab/x.zarr (2)', [two]: 'lab/x.zarr' } });
    const state = { grants: [held], policy: {} };
    const rows = agentsSection(state, { ...ctx, names })[1].querySelectorAll('.agents-one-dataset').map((n) => n.querySelector('summary').textContent);
    // the names may be crossed: the agent says for the second what the page says for the first
    assert.deepEqual(rows, ['lab/x.zarr: images as aboveThe agent calls it \u201clab/x.zarr (2)\u201d.', 'more/lab/x.zarr: images as aboveThe agent calls it \u201clab/x.zarr\u201d.', 'y.zarr: images as above']);
    const card = text(arrivalCards(state, { ...ctx, names }));
    assert.ok(card.includes('The agent calls lab/x.zarr \u201clab/x.zarr (2)\u201d.') && card.includes('The agent calls more/lab/x.zarr \u201clab/x.zarr\u201d.'), card);
    for (const calls of [{}, undefined]) {
        const same = { grants: [{ ...held, agent_calls: calls }], policy: {} };
        assert.ok(!/agent calls/.test(text(agentsSection(same, { ...ctx, names })) + text(arrivalCards(same, { ...ctx, names }))));
    }
    const odd = text(agentsSection({ grants: [grant({ way: 'http', datasets: [one], agent_calls: { [one]: `a\n\u202e${'b'.repeat(500)}\u201d` } })], policy: {} }, { ...ctx, names }));
    assert.ok(!/[\n\u202e]/.test(odd) && !odd.includes('b'.repeat(60)), 'on one line, and cut');
});

test('in the row each choice says what it is about, and what is seen is part of the name that is heard', () => {
    const one = '/data/lab/x.zarr';
    const state = { grants: [grant({ way: 'http', datasets: [one], level: 'ask', level_page: 'here', max_level: 'change' })], policy: { images: 'on' } };
    const [, shown] = agentsSection(state, { ...ctx, pageId: 'here', names: { [one]: 'lab/x.zarr' } });
    const words = shown.textContent;
    assert.match(words, /Images:.*Ask each time/);
    assert.match(words, /Without asking, this agent may\u2026nothing \u00b7 now/);
    assert.ok(!words.includes('Ask every time'));
    const away = shown.querySelectorAll('button').find((n) => n.textContent.startsWith('Take away'));
    assert.equal(away.textContent, 'Take away this dataset');
    assert.equal(away.getAttribute('aria-label'), 'Take away this dataset: lab/x.zarr, from \u201cClaude Code\u201d');
    const group = shown.querySelector('.agents-level');
    assert.equal(shown.querySelector(`#${group.getAttribute('aria-labelledby')}`).textContent, 'Without asking, this agent may\u2026');
});

test('a long name is cut only where no other dataset then reads the same', async () => {
    const { datasetWords } = await import('../../../static/js/agents/dataset-name.js');
    const long = 'a_folder_with_a_name_that_fills_the_line', [north, south] = ['north', 'south'].map((side) => `${long}/${side}/${long}/x.zarr`);
    assert.equal(datasetWords('/n', { '/n': north, '/y': 'y.zarr' }).length, 48);
    const both = { '/n': north, '/s': south };
    assert.deepEqual([datasetWords('/n', both), datasetWords('/s', both)], [north, south]);
});

test('"For you" says where an agent of another page belongs, with the button, and not that nothing waits', () => {
    const cases = { here: null, undefined: null, open: ['another page of yours. What it proposes waits there.', 'Move here'], closed: ['a page that was closed. What it proposes waits there.', 'Use here'],
        none: ['no page yet. What it proposes waits until it does.', 'Use here'] };
    for (const [page, said] of Object.entries(cases)) {
        const row = grant({ way: 'http', page: page === 'undefined' ? undefined : page });
        const lines = elsewhereLines({ grants: [row, { ...row, id: 'c3', status: 'revoked' }] }, ctx);
        assert.equal(lines.length, said ? 1 : 0, page);
        if (said) assert.ok(lines[0].textContent.includes(` belongs to ${said[0]}`) && lines[0].querySelector('button').textContent === said[1], lines[0].textContent);
    }
});

test('an agent\'s row is never drawn without its Pause: where that cannot be made, the building fails and the rows that stand are kept', () => {
    const { pauseButton, ...without } = ctx, state = { grants: [grant({ way: 'http' })], policy: {} };
    assert.ok(text(agentsSection(state, { ...without, pauseButton })).includes('Pause'));
    assert.throws(() => agentsSection(state, without), /pauseButton/);
});
