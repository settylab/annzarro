/**
 * The restore marker in the browser's storage (static/js/utils/session-marker.js markerStore): whose it is, and when it names its window.
 * The tabs themselves are in annzarro/tests/browser/test_tab_lives.py.
 *
 * Run:  node --test annzarro/tests/js/marker-store.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

// (config.js asks for the server's settings as it loads)
globalThis.fetch = async () => new Response('{}', { status: 404 });
const kept = new Map();
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: (k) => (kept.has(k) ? kept.get(k) : null), setItem: (k, v) => kept.set(k, String(v)), removeItem: (k) => kept.delete(k) } });
const { markerStore } = await import('../../../static/js/utils/session-marker.js');

test('the marker names the window only while the page holds its lock', () => {
    let own = null;
    const m = markerStore(new EventTarget(), 'p1', () => own);
    m.write({ page: 'p1', at: 1 });
    assert.deepEqual(m.read(), { page: 'p1', at: 1 });
    own = 'w';
    m.write({ page: 'p1', at: 1 });
    assert.deepEqual(m.read(), { page: 'p1', at: 1, wid: 'w' });
    m.clear();
    assert.equal(m.read(), null);
});

test('a page takes away its own marker only, or the one it says is gone', () => {
    const one = markerStore(new EventTarget(), 'p1', () => 'w1'), two = markerStore(new EventTarget(), 'p2', () => 'w2');
    one.write({ page: 'p1' });
    two.clear();
    assert.equal(one.read().page, 'p1');
    two.clear('p0');
    assert.equal(one.read().page, 'p1', 'another page wrote its marker since it was read');
    two.clear('p1');
    assert.equal(one.read(), null);
});

test('a page that goes takes the window off its own marker, and writes it no more when it is back', () => {
    const t1 = new EventTarget(), t2 = new EventTarget();
    const one = markerStore(t1, 'p1', () => 'w1');
    markerStore(t2, 'p2', () => 'w2');
    one.write({ page: 'p1', at: 1 });
    t2.dispatchEvent(new Event('pagehide'));
    assert.equal(one.read().wid, 'w1', "another page's is left alone");
    t1.dispatchEvent(new Event('pagehide'));
    assert.deepEqual(one.read(), { page: 'p1', at: 1, left: true });
    one.write({ page: 'p1', at: 2 });
    assert.deepEqual(one.read(), { page: 'p1', at: 2 }, 'in the back/forward cache it may have lost its lock');
});
