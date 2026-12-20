// What the page says of an agent's way and name, and a text with two codes (contract 0.10.0, section 10 and 6.3).
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const { arrivalCards } = await import('../../../static/js/agents/panel-requests.js');
const { agentsSection } = await import('../../../static/js/agents/panel-agents.js');
const { createGiveSection } = await import('../../../static/js/agents/panel-give.js');
const { readRequestCode, checkCharacters } = await import('../../../static/js/agents/request-code.js');

const WAYS = { encrypted: 'encrypted', http: 'not encrypted (http)', https: 'through this site\u2019s https' };
const LONG = { encrypted: 'encrypted.', http: 'not encrypted (http): others on the network can read what it sends and receives.', https: 'through this site\u2019s https: the site can read what it sends and receives.' };
const grant = (over = {}) => ({ id: 'a1', name: 'Claude Code', status: 'allowed', created: '2026-12-19T10:00:00Z', datasets: [], scopes: {}, page: 'here', version: '1', same_name_as: null,
    connected: { what: 'connected', at: '2026-12-19T10:00:00Z', address: '192.0.2.7' }, ...over });
const ctx = { act() {}, names: {}, told: { agent: { has: () => false }, request: { has: () => false } } };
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

test('an agent named like another one is said to be another one', () => {
    const state = { grants: [grant({ way: 'http', same_name_as: 'b2' }), grant({ id: 'b2', way: 'http', page: 'open' })], policy: {} };
    assert.match(text(arrivalCards(state, ctx)), /You already have an agent named .*Claude Code.*This is another one\./);
});

test('a page that came over plain http from another computer says so above the prompt, and no other does', async () => {
    const connect = 'AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF';
    for (const [protocol, said] of [['http:', true], ['https:', false]]) {
        const location = { hostname: 'lab.example.org', protocol, origin: `${protocol}//lab.example.org`, port: '' };
        const section = createGiveSection({ api: { makePrompt: async () => ({ connect }) }, getState: () => ({ policy: { reach: {} } }), instance: () => 'x', isOpen: () => true, paste: async () => null, location, copy: async () => true });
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
