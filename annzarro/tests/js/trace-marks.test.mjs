/* global Plotly -- stubbed on globalThis below */
/**
 * A dataset may name a group what the page names a trace of its own: "Focused cell", "Not in table", "NA".
 *
 * The page knew its ring and its grey points by the trace's name, so such a group lost its points, its colour or its
 * legend entry. They are known by a mark now (utils/trace-marks.js), and a name is only a label.
 *
 * Run:  node --test annzarro/tests/js/trace-marks.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = {
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, appendChild() {}, setAttribute() {} }),
    getElementById: () => null, addEventListener() {}, dispatchEvent() {}, querySelectorAll: () => []
};
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const each = (gd, idx, update) => (idx ?? gd.data.map((_, i) => i)).forEach((i, k) => {
    for (const [path, value] of Object.entries(update)) {
        const keys = path.split('.');
        let at = gd.data[i];
        for (const key of keys.slice(0, -1)) at = (at[key] ??= {});
        at[keys.at(-1)] = Array.isArray(value) ? value[k % value.length] : value;
    }
});
globalThis.Plotly = {
    restyle: async (gd, update, idx) => each(gd, idx, update),
    relayout: async () => {},
    addTraces: async (gd, traces) => { gd.data.push(...[].concat(traces)); },
    deleteTraces: async (gd, idx) => { gd.data = gd.data.filter((_, i) => !idx.includes(i)); },
    setPlotConfig: () => {}
};

const { DataManager } = await import('../../../static/js/data-manager.js');
const { highlightFocusedEntity, removeHighlight, restyleMarkers } = await import('../../../static/js/panels/plot-utilities/plot-update.js');
const { processCategories, nextOverlappingEntity, pointNear } = await import('../../../static/js/panels/plot-utilities/plot-make-helper.js');
const { applyHoverInfo } = await import('../../../static/js/panels/plot-utilities/plot-make.js');
const { applyLevels } = await import('../../../static/js/utils/legend-entries.js');
const { ownIds, noValueLine } = await import('../../../static/js/utils/hidden-levels.js');
const { legendPlacement } = await import('../../../static/js/panels/plot-utilities/plot-aesthetics-menu.js');

const settings = {
    x: { type: 'obsm', key: 'X_umap', column: '0' }, y: { type: 'obsm', key: 'X_umap', column: '1' }, z: null,
    color: { type: 'obs', key: 'kind', column: '' }, pointSize: 3, pointOpacity: 0.5, highlightFocusedCell: true, showAxisTitles: true
};
/** Six cells: the first four in the group `name`, one in B, one without a value (or in B). */
const dataFor = (name, { blank = false, table = null } = {}) => ({
    entities: 'cells', cells: ['c0', 'c1', 'c2', 'c3', 'c4', 'c5'], x: { values: [0, 1, 2, 3, 4, 5] }, y: { values: [5, 6, 7, 8, 9, 10] },
    color: [name, name, name, name, 'B', blank ? null : 'B'], colorType: 'categorical', ...(table ? { tableEntities: new Set(table) } : {})
});
const figure = (name, how = {}, more = {}) => {
    const data = dataFor(name, how);
    const gd = { data: processCategories({ ...settings, ...more }, data, [name, 'B']), layout: { xaxis: { range: [0, 5] }, yaxis: { range: [5, 10] } } };
    return { gd, data };
};
const groupOf = (gd, name) => gd.data.find((t) => t.meta === 'az-points' && t.name === name);
const axis = { c2p: (v) => v };

for (const name of ['Focused cell', 'focused gene']) {
    test(`a group named "${name}" keeps all its cells while a cell is focused, and when the marker goes`, async () => {
        const { gd, data } = figure(name);
        DataManager.getFocusedCell = () => 'c2';
        await highlightFocusedEntity(gd, data, settings, 'cells');
        assert.deepEqual([...groupOf(gd, name).x], [0, 1, 2, 3], 'the group is drawn whole');
        const ring = gd.data.filter((t) => t.meta === 'az-focus');
        assert.deepEqual(ring.map((t) => [...t.x]), [[2]], 'the marker is a trace of its own, at the focused cell');
        DataManager.getFocusedCell = () => 'c5';
        await highlightFocusedEntity(gd, data, settings, 'cells');
        assert.deepEqual([...groupOf(gd, name).x], [0, 1, 2, 3], 'and stays whole when the focus moves');
        assert.deepEqual(gd.data.filter((t) => t.meta === 'az-focus').map((t) => [...t.x]), [[5]]);
        removeHighlight(gd);
        assert.ok(groupOf(gd, name), 'the group stays when the marker is taken off');
        assert.equal(gd.data.some((t) => t.meta === 'az-focus'), false);
    });

    test(`a group named "${name}" takes the point size and opacity`, async () => {
        const { gd } = figure(name);
        await restyleMarkers(gd, { ...settings, pointSize: 7, pointOpacity: 0.3 });
        const { size, opacity } = groupOf(gd, name).marker;
        assert.deepEqual([size, opacity], [7, 0.3]);
    });
}

test('a group named "Not in table" has its own colour, size and legend entry, beside the points a table greys', async () => {
    const { gd } = figure('Not in table', { table: ['c0', 'c1', 'c4'] }, { tableFilter: 't', removeNonTableEntries: false });
    const own = groupOf(gd, 'Not in table');
    assert.ok(own, 'the group is drawn as a group');
    assert.deepEqual([...own.x], [0, 1]);
    assert.equal(gd.data.filter((t) => t.showlegend && t.name === 'Not in table').length, 1, 'and is in the legend');
    const grey = gd.data.filter((t) => t.meta === 'az-grey');
    assert.deepEqual(grey.map((t) => [...t.x]), [[2, 3, 5]]);
    assert.notEqual(own.marker.color, grey[0].marker.color);
    const greySize = grey[0].marker.size;
    await restyleMarkers(gd, { ...settings, pointSize: 9, pointOpacity: 0.3 });
    assert.equal(own.marker.size, 9);
    assert.notEqual(grey[0].marker.size, 9, 'the grey points keep a size of their own');
    assert.equal(typeof greySize, 'number');
});

test('a group with "Focused" in its name is hovered and clicked like any other', async () => {
    const name = 'Focused ultrasound';
    const { gd, data } = figure(name);
    await applyHoverInfo(gd, data, settings);
    assert.match(groupOf(gd, name).hovertemplate, /kind: Focused ultrasound/);
    const at = { _fullLayout: { xaxis: axis, yaxis: axis }, data: gd.data };
    assert.equal(pointNear(at, { x: 1, y: 6 }, 0.5)?.name, 'c1');
    assert.equal(nextOverlappingEntity(at, { x: 1, y: 6 }, 'c1', 'c1', { x: 1.5, y: 6.5 }, 1), 'c2', 'a second click goes to the next cell');
});

test('the legend goes above the plot for a group with "Focused" in its name, as for any other', () => {
    const bar = { name: 'Points', marker: { colorscale: 'Viridis' } };
    const pos = { legendOrientation: 'v', legendX: 1.05, legendY: 1, legendXanchor: 'left', legendYanchor: 'top' };
    const above = (name) => legendPlacement([bar, { name, marker: { color: 'red' }, showlegend: true }], pos)['legend.orientation'];
    assert.equal(above('Focused ultrasound'), above('Monocyte'));
});

const entriesOf = (gd) => gd.data.filter((t) => t.meta === 'az-legend').map((t) => [t.name, t.legendgroup]);

test('the cells without a value have a line of their own beside a group named "NA"', async () => {
    const { gd, data } = figure('NA', { blank: true });
    assert.deepEqual(entriesOf(gd).sort(), [['B', 'B'], ['NA (no value)', 'NA (no value)'], ['NA', 'c:NA']]);
    await applyHoverInfo(gd, data, settings);
    const hover = (key) => gd.data.find((t) => t.meta === 'az-points' && t.legendgroup === key).hovertemplate;
    assert.match(hover('NA (no value)'), /kind: NA \(no value\)</);
    assert.match(hover('c:NA'), /kind: NA</);
    assert.deepEqual(entriesOf(figure('A', { blank: true }).gd).sort(), [['A', 'A'], ['B', 'B'], ['NA', 'NA']], 'without such a group nothing changes');
});

test('a hidden "NA" that was stored for both still hides both; each of the two has an id of its own', () => {
    const hiddenBy = (list, how = { blank: true }) => {
        const { gd } = figure('NA', how);
        applyLevels(gd.data, new Set(list));
        return gd.data.filter((t) => t.meta === 'az-legend' && t.visible === 'legendonly').map((t) => t.name).sort();
    };
    assert.deepEqual(hiddenBy(['NA']), ['NA', 'NA (no value)']);
    assert.deepEqual(hiddenBy(['c:NA']), ['NA']);
    assert.deepEqual(hiddenBy(['NA (no value)']), ['NA (no value)']);
    assert.deepEqual(hiddenBy(['NA'], {}), ['NA'], 'every shown cell has a value');
    assert.deepEqual(ownIds(['B', 'NA'], figure('NA', { blank: true }).gd.data), ['B', 'c:NA', 'NA (no value)'], 'the next click writes the two apart');
    assert.deepEqual(ownIds(['B', 'NA'], figure('A', { blank: true }).gd.data), ['B', 'NA']);
});

test('the words and ids of the line are no name of the column, whatever its groups are named', () => {
    assert.deepEqual(noValueLine(['A', 'B']), { label: 'NA', both: null });
    assert.deepEqual(noValueLine(['c:NA', 'NA (no value)']), { label: 'NA', both: null }, 'nothing reads "NA": nothing changes');
    assert.deepEqual(noValueLine(['NA']), { label: 'NA (no value)', both: ['c:NA', 'NA (no value)'] });
    assert.deepEqual(noValueLine(['NA', 'NA (no value)', 'c:NA']), { label: 'NA (no value 2)', both: ['c:c:NA', 'NA (no value 2)'] });
    const data = { ...dataFor('NA', { blank: true }), color: ['NA', 'NA', 'c:NA', 'NA (no value)', 'B', null] };
    const traces = processCategories(settings, data, ['NA', 'c:NA', 'NA (no value)', 'B']);
    const shown = (list) => applyLevels(traces, new Set(list)).filter((t) => t.meta === 'az-points' && t.visible !== 'legendonly').map((t) => t.name).sort();
    assert.deepEqual(shown(['c:NA']), ['B', 'NA', 'NA (no value 2)', 'NA (no value)'], 'a stored name still means the group of that name');
    assert.deepEqual(shown(['c:c:NA']), ['B', 'NA (no value 2)', 'NA (no value)', 'c:NA']);
    assert.deepEqual(shown(['NA (no value)']), ['B', 'NA', 'NA (no value 2)', 'c:NA']);
    assert.deepEqual(shown(['NA (no value 2)']), ['B', 'NA', 'NA (no value)', 'c:NA']);
});
