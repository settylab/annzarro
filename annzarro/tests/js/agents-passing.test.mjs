/** What of an agent's row can change under an open question without the question being about it (static/js/agents/panel.js). */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { withoutPassing } from '../../../static/js/agents/panel.js';

const row = (connected, more = {}) => JSON.stringify([{ id: 'g1', status: 'allowed', is_open: true, connected, ...more }], withoutPassing);
const told = { what: 'connected', at: '2026-12-11T14:00:00Z', address: '10.0.0.1' };

test('another address of an agent that is connected is no other question; what connected says else is', () => {
    assert.equal(row(told), row({ ...told, address: '10.0.0.2' }));
    assert.equal(row(told, { last_address: '10.0.0.1', last_used: 'a' }), row(told, { last_address: '10.0.0.2', last_used: 'b' }));
    assert.notEqual(row(told), row({ ...told, what: 'came back' }));
    assert.notEqual(row(told), row({ ...told, at: '2026-12-11T15:00:00Z' }));
    assert.notEqual(row(told), row(null));
    assert.notEqual(row(told, { address: 'x' }), row(told, { address: 'y' }), 'only inside connected');
});
