/**
 * Whether a panel shows the present state (static/js/utils/present-state.js): the one answer behind its notice, its Export, Copy and
 * Download CSV buttons and `annzarro export`. A table T, a grouping G made of it, a Count Plot P of the grouping, and a score S.
 *
 * Run:  node --test annzarro/tests/js/present-state.test.mjs
 */
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';

const { reportSources, beginWork, workOn } = await import('../../../static/js/utils/settle-bus.js');
const { setReferenceHost, registerPanelSourceType } = await import('../../../static/js/utils/panel-references.js');
const { worstNotice, PRIORITY } = await import('../../../static/js/utils/source-notices.js');
const { panelStanding, saveRefusal } = await import('../../../static/js/utils/present-state.js');

registerPanelSourceType('cell-group');
registerPanelSourceType('table');

let panels, handles, held, checking, updated;
const book = { handles: () => handles, heldOf: (id) => held.get(id) || null, checking: (id) => checking.has(id),
    update: (id) => { updated.push(id); held.delete(id); checking.delete(id); } };
reportSources(book);

const panel = (type, title, config, more = {}) => ({ getType: () => type, getTitle: () => title, getConfig: () => config, ...more });
const handle = (panelId, id, more = {}) => ({ id, panelId, kind: 'plot', role: 'panel', state: 'ready', onItsWay: false, ...more });

beforeEach(() => {
    updated = [];
    held = new Map();
    checking = new Set();
    // a Cell Plot coloured by the grouping stands for every plot of it here: the references of its type are declared in panel-references.js
    panels = new Map([
        ['S', panel('gene-signature', 'Set 1', {})],
        ['T', panel('cell-table', 'Table 1', { columns: [{ type: 'gene-score', key: 'S', column: '' }] }, { isReady: () => true })],
        ['G', panel('cell-table', 'Grouping 1', { tableFilter: 'T' })],
        ['P', panel('cell-plot', 'Plot 1', { color: { type: 'cell-group', key: 'G' } })],
        ['Q', panel('cell-plot', 'Plot 2', { color: { type: 'obs', key: 'batch' } })]
    ]);
    globalThis.PanelManager = { getPanel: (id) => panels.get(id), getActivePanels: () => [...panels.values()] };
    setReferenceHost({ ids: () => [...panels.keys()],
        panel: (id) => (panels.has(id) ? { type: panels.get(id).getType(), config: panels.get(id).getConfig() } : null) });
    handles = [handle('P', 'G', { role: 'color' }), handle('T', 'S', { kind: 'table', role: 'column' })];
});

test('a plot of a chain in which nothing waits shows the present state, and may be saved', () => {
    assert.equal(panelStanding('P'), null);
    assert.equal(saveRefusal('P'), '');
});

test('a change held back in a panel that the plot reads through another is said, with the update of the whole chain', () => {
    panels.set('G2', panel('cell-table', 'Grouping 2', { tableFilter: 'G' }));
    panels.get('P').getConfig().color.key = 'G2';
    handles = [handle('P', 'G2', { role: 'color' }), handle('G2', 'G', { kind: 'grouping' })];
    held.set('G', { edits: 1, seconds: 8 });
    const now = panelStanding('P');
    assert.deepEqual([now.kind, now.title, now.seconds, now.own], ['held', 'Grouping 1', 8, false]);
    assert.match(saveRefusal('P'), /'Grouping 1'.*Press Update/);
    assert.equal(panelStanding('Q'), null, 'a plot that does not read it says nothing');
    now.update();
    assert.deepEqual(updated, ['G']);
    assert.equal(panelStanding('P'), null);
});

test('a change whose cost is still being asked is not the present state either, and Update applies it', () => {
    checking.add('G');
    const now = panelStanding('P');
    assert.equal(now.kind, 'checking');
    now.update();
    assert.deepEqual(updated, ['G']);
});

test('a held change of the plot\'s own source is said by the plot\'s own notice', () => {
    held.set('G', { edits: 1, seconds: 8 });
    assert.equal(panelStanding('P').own, true);
    assert.notEqual(saveRefusal('P'), '');
});

test('a held score that only the hover text reads is said here: no other notice of the plot speaks of it', () => {
    handles = [handle('P', 'S', { role: 'hover:S' })];
    held.set('S', { edits: 1, seconds: 8 });
    assert.deepEqual([panelStanding('P').kind, panelStanding('P').own], ['held', false]);
});

test('a table without its rows, or that waits for a score, is not an empty table', () => {
    panels.set('T', panel('cell-table', 'Table 1', {}, { isReady: () => false }));
    assert.deepEqual([panelStanding('P').kind, panelStanding('P').title], ['working', 'Table 1']);
    assert.match(saveRefusal('P'), /Table 1.*Wait/);
});

test('a score that a table only shows, and does not filter by, leaves the plots of the table as they are', () => {
    held.set('S', { edits: 1, seconds: 8 });
    assert.equal(panelStanding('P'), null);
    assert.equal(panelStanding('T').kind, 'held', 'the table itself shows it');
});

test('values on their way: earlier numbers are said, a first value is left to the plot\'s own words, and neither is saved', () => {
    handles = [handle('P', 'G', { role: 'color', state: 'updating', onItsWay: true })];
    assert.deepEqual([panelStanding('P').kind, panelStanding('P').own], ['working', false]);
    handles = [handle('P', 'G', { role: 'color', state: 'computing', onItsWay: true })];
    assert.deepEqual([panelStanding('P').kind, panelStanding('P').own], ['working', true]);
    assert.notEqual(saveRefusal('P'), '');
});

test('a value that failed is not saved over; one that only the hover text reads, or only Inspect looks at, stops nothing', () => {
    handles = [handle('P', 'G', { role: 'color', state: 'failed' })];
    assert.match(saveRefusal('P'), /'Grouping 1' was not computed/);
    handles = [handle('P', 'G', { role: 'hover:G', state: 'failed' }), handle('P', 'G', { kind: 'inspect', state: 'computing', onItsWay: true })];
    assert.equal(saveRefusal('P'), '');
});

test('a plot\'s own axis and a table\'s cells are sources with ids of their own', () => {
    handles = [handle('P', 'axis:P#boxes'), handle('axis:P#boxes', 'G', { kind: 'grouping' }), handle('Q', 'table-cells:T')];
    held.set('G', { edits: 1, seconds: null });
    assert.deepEqual([panelStanding('P').kind, panelStanding('P').own], ['held', false]);
    held = new Map([['table-cells:T', { edits: 1, seconds: 8 }]]);
    assert.deepEqual([panelStanding('Q').title, panelStanding('Q').own], ['Table 1', true]);
});

test('a part of the figure that is still loading, or that failed, is not left out of a saved image without a word', () => {
    panels.set('P', panel('cell-plot', 'Plot 1', {}, { missingInFigure: (loading) => (loading ? 'Loading the cell points.' : '') }));
    assert.equal(saveRefusal('P'), 'Loading the cell points.');
});

test('the sentence names the button as the panel names it', () => {
    const buttons = { 'score-update': 'Update score', 'score-retry': 'Retry' };
    const was = { document: globalThis.document, CSS: globalThis.CSS };
    globalThis.CSS = { escape: String };
    globalThis.document = { querySelector: (selector) => {
        if (!selector.startsWith('.tile[data-tile-id="P"]')) return null;
        const one = Object.keys(buttons).find((action) => selector.includes(`"${action}"`));
        return one ? { textContent: ` ${buttons[one]} ` } : null;
    } };
    try {
        held.set('G', { edits: 1, seconds: 8 });
        assert.match(saveRefusal('P'), /Press Update score on this panel/);
        held.clear();
        handles = [handle('P', 'G', { role: 'color', state: 'failed' })];
        assert.match(saveRefusal('P'), /'Grouping 1' was not computed\. Press Retry on this panel/);
    } finally {
        globalThis.document = was.document;
        globalThis.CSS = was.CSS;
    }
    assert.match(saveRefusal('P'), /the button in this panel's notice/, 'no such button: the notice is named');
});

test('a table that has not filtered its rows yet gives no file of its own, and needs no second notice', () => {
    panels.set('T', panel('cell-table', 'Table 1', {}, { isReady: () => false }));
    assert.deepEqual([panelStanding('T').kind, panelStanding('T').own, panelStanding('T').self], ['working', true, true]);
    assert.equal(saveRefusal('T'), 'It is being updated. Wait until it is, then save it again.');
});

test('a grouping whose own change is held or under way shows old groups: it says so itself, and its file is refused', () => {
    handles = [handle('G', 'G', { kind: 'inspect' })];
    assert.equal(saveRefusal('G'), '');
    held.set('G', { edits: 1, seconds: 8 });
    assert.deepEqual([panelStanding('G').kind, panelStanding('G').own], ['held', true]);
    assert.match(saveRefusal('G'), /a change in this panel\. Press Update/);
    held.clear();
    handles = [handle('G', 'G', { kind: 'inspect', state: 'updating', onItsWay: true })];
    assert.deepEqual([panelStanding('G').kind, panelStanding('G').own], ['working', true]);
});

test('a plot whose values have come but are not drawn yet is being worked on; another plot is not', () => {
    const [a, b] = [{}, {}];
    const end = beginWork('a plot to draw again', a);
    assert.deepEqual([workOn(a), workOn(b)], [true, false]);
    end();
    assert.equal(workOn(a), false);
});

test('a grouping that looks at its own value, made of a grouping with a held change, does not count as having said it', () => {
    panels.set('G2', panel('cell-table', 'Grouping 2', { tableFilter: 'G' }));
    handles = [handle('G2', 'G2', { kind: 'inspect' }), handle('G2', 'G', { kind: 'grouping' })];
    held.set('G', { edits: 1, seconds: 8 });
    const now = panelStanding('G2');
    assert.deepEqual([now.kind, now.title, now.self, now.own], ['held', 'Grouping 1', false, false]);
});

test('the notice of previous numbers gives way to every notice a plot has of its own, in whatever order they come', () => {
    for (const state of PRIORITY.filter((s) => s !== 'previous')) {
        assert.equal(worstNotice([{ state: 'previous' }, { state }]).state, state);
        assert.equal(worstNotice([{ state }, { state: 'previous' }]).state, state);
    }
    assert.equal(PRIORITY.at(-1), 'previous');
});

test('with every source up to date, a plot that loads or is being drawn still shows an earlier state, and is not saved', async () => {
    const { beginLoad, endLoad } = await import('../../../static/js/utils/load-scope.js');
    const plot = {};
    globalThis.CSS = { escape: (x) => x };
    globalThis.document = { querySelector: (q) => (q.includes('"P"') ? plot : null) };
    try {
        assert.equal(panelStanding('P'), null);
        const end = beginWork('a plot being drawn', plot);
        assert.deepEqual([panelStanding('P').kind, panelStanding('P').self, panelStanding('P').own], ['working', true, false]);
        assert.equal(saveRefusal('P'), 'It is being updated. Wait until it is, then save it again.');
        assert.equal(panelStanding('Q'), null, 'another plot');
        end();
        assert.equal(panelStanding('P'), null);
        const signal = beginLoad(plot, 'plot');
        assert.deepEqual([panelStanding('P').kind, panelStanding('P').own], ['working', true], 'the loading pill says it');
        endLoad(plot, signal);
        assert.equal(panelStanding('P'), null);
    } finally { delete globalThis.document; }
});

test('with every source up to date and nothing under way, a figure made from an earlier version is not the present state', async () => {
    const HB = await import('../../../static/js/utils/host-binding.js');
    const snap = { state: 'ready', title: 'Grouping 1', key: 'G:2', values: [2] };
    const binding = HB.createHostBinding({ id: 'plot-versions', painter: HB.createPainter({ paint() {}, strip() {} }), matches: () => true, describe: () => null,
        open: () => ({ handle: { read: () => snap, release() {}, sharers: () => 1 } }) });
    const plot = { isConnected: true, id: 'plot-container-P' };
    const rec = binding.recordFor(plot, 'color', {});
    rec.drawnKey = 'G:1';
    assert.deepEqual([panelStanding('P').kind, panelStanding('P').self, panelStanding('P').own], ['working', true, false]);
    assert.equal(saveRefusal('P'), 'It is being updated. Wait until it is, then save it again.');
    assert.equal(panelStanding('Q'), null, 'another plot');
    rec.drawnKey = 'G:2';
    assert.equal(panelStanding('P'), null, 'drawn from what the source has now');
    assert.equal(saveRefusal('P'), '');
});
