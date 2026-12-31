/**
 * The Retry of a view that did not open (static/js/utils/subset-ask.js): the button of the notice on screen opens the view that
 * failed last, and a view that offers no Retry (a proposal) leaves the button of another as it is.
 *
 * Run:  node --test annzarro/tests/js/subset-ask.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const said = [];
globalThis.document = { dispatchEvent: (event) => { said.push(event.detail); return true; } };
globalThis.CustomEvent = globalThis.CustomEvent || class { constructor(type, init) { this.type = type; this.detail = init.detail; } };
const { askForSubset, viewRequest } = await import('../../../static/js/utils/subset-ask.js');

/** The notice of a view whose cells do not come. */
async function failed(what, retry) {
    const down = Object.assign(new Error('down'), { status: 500 });
    await assert.rejects(askForSubset(async () => { throw down; }, viewRequest({ n: 5, seed: 0 }, what, retry)));
    down.say('', 'down');
    return said.at(-1);
}

test('the Retry on screen opens the view that failed last', async () => {
    const opened = [];
    const first = await failed('view', () => opened.push('first'));
    await failed('view', () => opened.push('second'));
    first.action.run();
    assert.deepEqual(opened, ['second']);
});

test('a proposal that fails afterwards has no Retry and leaves the one on screen working', async () => {
    const opened = [];
    const notice = await failed('view', () => opened.push('view'));
    assert.equal((await failed('proposal', false)).action, undefined);
    notice.action.run();
    assert.deepEqual(opened, ['view']);
});
