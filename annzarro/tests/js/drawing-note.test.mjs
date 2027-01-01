/**
 * The tab's note of the page that draws in it (static/js/utils/session-marker.js drawingNote): who writes it, who takes it away, and when a
 * reload believes it. The crashes themselves are in annzarro/tests/browser/test_tab_killed.py.
 *
 * Run:  node --test annzarro/tests/js/drawing-note.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

// (config.js asks for the server's settings as it loads)
globalThis.fetch = async () => new Response('{}', { status: 404 });
const { drawingNote } = await import('../../../static/js/utils/session-marker.js');

const KEY = 'annzarro_drawing';
const MARKER = { page: 'p1', at: 1, source: 'switch', session: 's', failed: ['cell-plot-1'] };

function tab({ kept = {}, navigation = 'reload' } = {}) {
    const m = new Map(Object.entries(kept));
    const target = new EventTarget();
    target.sessionStorage = { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, v), removeItem: (k) => m.delete(k) };
    target.performance = { getEntriesByType: () => [{ type: navigation }] };
    return { target, note: () => JSON.parse(m.get(KEY) || 'null'), copy: () => Object.fromEntries(m) };
}
const locks = (own = 'w', gone = true) => ({ own: () => own, isGone: async () => gone });

test('a reload after a crash gets the whole marker, once', async () => {
    const t = tab();
    drawingNote(t.target, 'p1', locks()).write(MARKER);
    assert.deepEqual(t.note(), { ...MARKER, wid: 'w' });
    const next = tab({ kept: t.copy() });
    const reader = drawingNote(next.target, 'p2', locks());
    assert.deepEqual(await reader.take(), { ...MARKER, wid: 'w' });
    assert.equal(await reader.take(), null);
});

test('a page that holds no lock writes no note, and one that lost it takes its own away', () => {
    const t = tab();
    let own = null;
    const note = drawingNote(t.target, 'p1', { own: () => own, isGone: async () => true });
    note.write(MARKER);
    assert.equal(t.note(), null);
    own = 'w';
    note.write(MARKER);
    assert.equal(t.note().page, 'p1');
    own = null;
    note.write(MARKER);
    assert.equal(t.note(), null);
});

test('the note is believed on a reload only, and only when its window is gone; it is dropped either way', async () => {
    const kept = { [KEY]: JSON.stringify({ ...MARKER, wid: 'w' }) };
    for (const [navigation, gone] of [['reload', false], ['navigate', true], ['back_forward', true]]) {
        const t = tab({ kept, navigation });
        assert.equal(await drawingNote(t.target, 'p2', locks('v', gone)).take(), null, `${navigation}, gone ${gone}`);
        assert.equal(t.note(), null);
    }
    assert.equal(await drawingNote(tab({ kept: { [KEY]: 'no json' } }).target, 'p2', locks()).take(), null);
});

test('a page that goes takes away its own note, not one it has not read, and writes none when it is back', () => {
    const t = tab({ kept: { [KEY]: JSON.stringify(MARKER) } });
    drawingNote(t.target, 'p2', locks());
    t.target.dispatchEvent(new Event('pagehide'));
    assert.equal(t.note().page, 'p1');
    const own = tab();
    const note = drawingNote(own.target, 'p1', locks());
    note.write(MARKER);
    own.target.dispatchEvent(new Event('pagehide'));
    assert.equal(own.note(), null);
    note.write(MARKER);
    assert.equal(own.note(), null, 'in the back/forward cache it may have lost its lock');
});

test('the page a reload follows: from the entry, else the one that saved, but not where the tab opens a link', async () => {
    const { noteReloadForLink, pageBefore } = await import('../../../static/js/utils/session-marker.js');
    const kept = new Map();
    const tab = (azPage, type = 'reload') => ({
        history: { state: azPage ? { azPage } : null },
        performance: { getEntriesByType: () => [{ type }] },
        sessionStorage: { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) }
    });
    const own = { page: 'saved' };
    assert.equal(pageBefore(own, 'now', tab('entry')), 'entry');
    assert.equal(pageBefore(own, 'now', tab(null)), 'saved', 'the browser forgot the entry');
    assert.equal(pageBefore(null, 'now', tab(null)), null);
    assert.equal(pageBefore(own, 'now', tab(null, 'navigate')), null, 'no reload');
    noteReloadForLink(tab(null));
    assert.equal(pageBefore(own, 'now', tab(null)), null, 'a link was opened over the view');
    assert.equal(pageBefore(own, 'now', tab(null)), 'saved', 'said for one reload');
});
