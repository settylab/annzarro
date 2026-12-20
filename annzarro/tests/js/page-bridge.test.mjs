/**
 * The page's side of the desktop menu (static/js/app/page-bridge.js): run(command, arg),
 * leave(), viewUrl(), and when the menu button is shown.
 *
 * Run:  node --test annzarro/tests/js/page-bridge.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createRunBridge, pageEntries, menuButtonWanted, popupRect, COMMANDS, LEAVE_MS } =
    await import('../../../static/js/app/page-bridge.js');

/** A document with these buttons; each records its clicks. */
function doc(buttons) {
    const els = {};
    for (const [id, state] of Object.entries(buttons)) {
        els[id] = { id, clicks: 0, disabled: false, hidden: false, getAttribute: () => null, click() { this.clicks++; }, ...state };
    }
    return { getElementById: (id) => els[id] || null, els };
}

const ALL = { 'btn-save-session': {}, 'btn-load-session': {}, 'btn-close-all': {}, 'btn-share-link': {}, 'about-open': {} };

test('the commands the menu uses', () => {
    assert.deepEqual([...COMMANDS].sort(), ['about', 'add-panel', 'close-all-panels', 'load-panel-set', 'save-panel-set', 'share-link', 'shortcuts']);
});

test('each button command presses the header button and says it took it', () => {
    const d = doc(ALL);
    const run = createRunBridge({ doc: d, shortcuts() {}, addPanel() {} });
    const ids = { 'save-panel-set': 'btn-save-session', 'load-panel-set': 'btn-load-session', 'close-all-panels': 'btn-close-all', 'share-link': 'btn-share-link', about: 'about-open' };
    for (const [command, id] of Object.entries(ids)) {
        assert.equal(run(command), true, command);
        assert.equal(d.els[id].clicks, 1, command);
    }
});

test('a disabled, hidden or missing button is not taken', () => {
    const d = doc({ 'btn-save-session': { disabled: true }, 'btn-load-session': { hidden: true }, 'btn-close-all': { getAttribute: () => 'true' } });
    const run = createRunBridge({ doc: d, shortcuts() {}, addPanel() {} });
    assert.equal(run('save-panel-set'), false);
    assert.equal(run('load-panel-set'), false);
    assert.equal(run('close-all-panels'), false);
    assert.equal(run('share-link'), false, 'no such button');
    assert.equal(d.els['btn-save-session'].clicks, 0);
});

test('shortcuts opens the help; add-panel passes the type and says whether it was added', () => {
    const calls = [];
    const run = createRunBridge({ doc: doc({}), shortcuts: () => calls.push('help'), addPanel: (t) => { calls.push(t); return t === 'cell-plot' ? {} : null; } });
    assert.equal(run('shortcuts'), true);
    assert.equal(run('add-panel', 'cell-plot'), true);
    assert.equal(run('add-panel', 'nope'), false);
    assert.equal(run('add-panel'), false, 'no type');
    assert.deepEqual(calls, ['help', 'cell-plot', 'nope']);
});

test('an unknown command or one that throws is false, never an exception', () => {
    const run = createRunBridge({ doc: doc({}), shortcuts() { throw new Error('x'); }, addPanel() {} });
    assert.equal(run('nothing'), false);
    assert.equal(run('shortcuts'), false);
});

test('the menu button: desktop Windows and Linux with showMenu only', () => {
    assert.equal(menuButtonWanted(undefined), false, 'a browser');
    assert.equal(menuButtonWanted({ platform: 'win32' }), false, 'a preload without showMenu');
    assert.equal(menuButtonWanted({ platform: 'darwin', showMenu() {} }), false, 'macOS has its menu bar');
    assert.equal(menuButtonWanted({ platform: 'win32', showMenu() {} }), true);
    assert.equal(menuButtonWanted({ platform: 'linux', showMenu() {} }), true);
    assert.equal(menuButtonWanted({ showMenu() {} }), false, 'platform unknown');
});

test('the popup goes under the button as a plain object', () => {
    assert.deepEqual(popupRect({ left: 10.4, bottom: 40.6, width: 30.2, height: 28.7 }), { x: 10, y: 41, width: 30, height: 29 });
});

const NO_PAGE = { doc: { getElementById: () => null }, win: {} };
/** pageEntries' collaborators: a SessionManager that logs its saves, a history that logs its writes. */
function entries({ save, enabled = true, href = 'u', log = [] } = {}) {
    return { log, ...pageEntries({ shortcuts() {}, panels: { createPanelInLayout: () => null }, policy: { panelEnabled: () => true },
        sessions: { saveToLocalStorage: save || (async () => { log.push('save'); }) }, autosave: { ENABLED: enabled },
        history: () => ({ writeNow: () => log.push('flush') }), location: { href }, ...NO_PAGE }) };
}

test('leave saves, writes the address and answers with it; viewUrl only writes and answers', async () => {
    const e = entries({ href: 'http://x/?a=1#view=2' });
    assert.equal(await e.leave(), 'http://x/?a=1#view=2');
    assert.deepEqual(e.log, ['save', 'flush']);
    e.log.length = 0;
    assert.equal(await e.viewUrl(), 'http://x/?a=1#view=2', 'without an encoder: the address');
    assert.deepEqual(e.log, ['flush']);
    const shared = pageEntries({ shortcuts() {}, panels: {}, policy: {}, sessions: {}, autosave: { ENABLED: false }, history: () => ({ writeNow() {} }),
        shareUrl: async () => 'http://x/?dataset_path=d#view=portable', location: { href: 'http://x/#view=with-abs' }, ...NO_PAGE });
    assert.equal(await shared.viewUrl(), 'http://x/?dataset_path=d#view=portable', 'the share link encoder, not the address bar');
});

test('leave does not wait longer than LEAVE_MS for a save that hangs, a failing save does not stop it, and autosave off saves nothing', async () => {
    const t0 = Date.now();
    assert.equal(await entries({ save: () => new Promise(() => {}), href: 'u' }).leave(), 'u');
    assert.ok(Date.now() - t0 < LEAVE_MS + 500);
    assert.equal(await entries({ save: () => Promise.reject(new Error('full')), href: 'v' }).leave(), 'v');
    const off = entries({ enabled: false, href: 'w' });
    assert.equal(await off.leave(), 'w');
    assert.deepEqual(off.log, ['flush']);
});

test('leave says first that the page goes on purpose: the shell may end the window while the save still runs', async () => {
    const log = [];
    const e = pageEntries({ shortcuts() {}, panels: {}, policy: {}, autosave: { ENABLED: true }, history: () => ({ writeNow: () => log.push('flush') }),
        sessions: { leaveOnPurpose: () => log.push('leave'), saveToLocalStorage: async () => { log.push('save'); } }, location: { href: 'u' }, ...NO_PAGE });
    await e.leave();
    assert.deepEqual(log, ['leave', 'save', 'flush']);
});

test('add-panel through the entries: only an enabled type that the panels could create', () => {
    const made = [];
    const e = pageEntries({ shortcuts() {}, panels: { createPanelInLayout: (t) => { made.push(t); return t === 'cell-plot' ? {} : null; } },
        policy: { panelEnabled: (t) => t !== 'off' }, sessions: {}, autosave: { ENABLED: false }, history: () => ({ writeNow() {} }), location: { href: '' }, ...NO_PAGE });
    assert.equal(e.run('add-panel', 'cell-plot'), true);
    assert.equal(e.run('add-panel', 'off'), false);
    assert.equal(e.run('add-panel', 'other'), false);
    assert.deepEqual(made, ['cell-plot', 'other']);
});
