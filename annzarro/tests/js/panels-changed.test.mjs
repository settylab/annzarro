/**
 * The page's "panels changed" notice (utils/panels-changed.js): one notice reaches every listener once; a notice sent from inside a
 * notice goes out after it, so a listener that causes another cannot overflow the stack, and a chain that never settles ends after a few rounds.
 * Run:  node --test annzarro/tests/js/panels-changed.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const document = new EventTarget();
globalThis.document = document;
const { announcePanelsChanged, MAX_ROUNDS } = await import('../../../static/js/utils/panels-changed.js');
const EVENT = 'annzarro:panels-changed';

test('one notice reaches each listener once', () => {
    const seen = [];
    const a = () => seen.push('a');
    const b = () => seen.push('b');
    document.addEventListener(EVENT, a);
    document.addEventListener(EVENT, b);
    announcePanelsChanged();
    document.removeEventListener(EVENT, a);
    document.removeEventListener(EVENT, b);
    assert.deepEqual(seen, ['a', 'b']);
});

test('a listener that sends a notice once more gets it after the first has gone to everyone', () => {
    const seen = [];
    let again = true;
    const first = () => { seen.push('first'); if (again) { again = false; announcePanelsChanged(); } };
    const second = () => seen.push('second');
    document.addEventListener(EVENT, first);
    document.addEventListener(EVENT, second);
    announcePanelsChanged();
    document.removeEventListener(EVENT, first);
    document.removeEventListener(EVENT, second);
    assert.deepEqual(seen, ['first', 'second', 'first', 'second'], 'the second round is after the first, not inside it');
});

test('a listener that always sends another notice ends after the rounds, and a later notice works again', () => {
    let calls = 0;
    const always = () => { calls++; announcePanelsChanged(); };
    document.addEventListener(EVENT, always);
    announcePanelsChanged();
    assert.equal(calls, MAX_ROUNDS);
    document.removeEventListener(EVENT, always);
    const seen = [];
    const plain = () => seen.push('x');
    document.addEventListener(EVENT, plain);
    announcePanelsChanged();
    document.removeEventListener(EVENT, plain);
    assert.deepEqual(seen, ['x']);
});
