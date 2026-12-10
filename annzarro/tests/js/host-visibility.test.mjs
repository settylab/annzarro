/**
 * A host is not "on screen" until its observer says so (static/js/utils/host-binding.js isVisible / watchVisibility).
 *
 * The page computes a plot only while it is on screen. A host that started as visible would have its job started at the
 * first pump, before the observer's first report, so an off-screen plot would be computed anyway (and say "waiting for the
 * server" meanwhile). Where there is no observer a host stays visible.
 *
 * Run:  node --test annzarro/tests/js/host-visibility.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { isVisible, watchVisibility, seeEverything } = await import('../../../static/js/utils/host-binding.js');

function fakeObserver(t) {
    const made = [];
    const saved = globalThis.IntersectionObserver;
    globalThis.IntersectionObserver = class {
        constructor(fn) { this.fn = fn; made.push(this); }
        observe() {}
        disconnect() {}
    };
    t.after(() => { globalThis.IntersectionObserver = saved; });
    return { report: (...flags) => made[made.length - 1].fn(flags.map((isIntersecting) => ({ isIntersecting }))) };
}

test('a watched host is not seen until the observer reports it, and its listener is told then', (t) => {
    const obs = fakeObserver(t);
    const host = { isConnected: true };
    let told = 0;
    watchVisibility(host, () => { told++; });
    assert.equal(isVisible(host), false, 'before the first report');
    obs.report(true);
    assert.equal(isVisible(host), true);
    assert.equal(told, 1);
    obs.report(true);
    assert.equal(told, 1, 'a repeated report tells nobody');
});

test('a host the observer reports off screen stays not seen, and scrolling in tells the listener', (t) => {
    const obs = fakeObserver(t);
    const host = { isConnected: true };
    let told = 0;
    watchVisibility(host, () => { told++; });
    obs.report(false);
    assert.equal(isVisible(host), false);
    assert.equal(told, 0, 'false is what it already was');
    obs.report(true);
    assert.equal(told, 1);
    assert.equal(isVisible(host), true);
});

test('a host that is not in the page is not seen whatever the observer says', (t) => {
    const obs = fakeObserver(t);
    const host = { isConnected: false };
    watchVisibility(host, () => {});
    obs.report(true);
    assert.equal(isVisible(host), false);
});

test('without an observer a watched host in the page is seen', () => {
    const saved = globalThis.IntersectionObserver;
    delete globalThis.IntersectionObserver;
    try {
        const host = { isConnected: true };
        watchVisibility(host, () => {});
        assert.equal(isVisible(host), true);
    } finally {
        if (saved) globalThis.IntersectionObserver = saved;
    }
});

test('a host nobody watches is seen while it is in the page', () => {
    assert.equal(isVisible({ isConnected: true }), true);
    assert.equal(isVisible({ isConnected: false }), false);
});

test('seeEverything (a headless export) makes an off-screen host seen at once and tells its listener; off puts it back', (t) => {
    const obs = fakeObserver(t);
    const host = { isConnected: true };
    let told = 0;
    watchVisibility(host, () => { told++; });
    obs.report(false);
    assert.equal(isVisible(host), false);
    seeEverything(true);
    t.after(() => seeEverything(false));
    assert.equal(isVisible(host), true);
    assert.equal(told, 1, 'the plot that waited for its place is told');
    assert.equal(isVisible({ isConnected: false }), false, 'a host outside the page is still not seen');
    seeEverything(false);
    assert.equal(isVisible(host), false);
});
