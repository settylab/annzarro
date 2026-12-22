/**
 * The place words before the page has asked the server anything (static/js/utils/place-facts.js).
 *
 * Run:  node --test annzarro/tests/js/place-facts.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.document = { documentElement: { hasAttribute: (name) => name === 'data-desktop' } };
const { currentPlaceTexts, setPlaceFacts } = await import('../../../static/js/utils/place-facts.js');

test('the desktop app says "On this computer" from the start, and other facts do not change that', () => {
    assert.equal(currentPlaceTexts().server.heading, 'On this computer');
    setPlaceFacts({ login: false });
    assert.equal(currentPlaceTexts().server.heading, 'On this computer');
});
