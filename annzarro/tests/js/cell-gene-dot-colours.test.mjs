/**
 * The colors of the dots of a Swarm over groups and over genes (0.9.4 swarm colours design): `dotColours` over every arrangement, mode and control
 * state, the over-cells answers of `genesColoured`, `ownColours` and `legendOn` equal to the functions they replace, and the color of each dot.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-dot-colours.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { dotColours, genesColoured, ownColours, legendOn, ticksOf } = await import('../../../static/js/panels/cell-gene/options-swarm.js');
const { cellsKind, cleanBox, groupColoursOn, GROUP_COLOURS_DEFAULT } = await import('../../../static/js/panels/cell-gene/box-config.js');
const { setDotColours } = await import('../../../static/js/panels/cell-gene/dot-colours.js');
const { geneColours } = await import('../../../static/js/panels/cell-gene/cell-boxes.js');
const { GAP_COLOUR } = await import('../../../static/js/utils/plot-theme.js');

// the bodies of the functions as they were before this change, for the over-cells arrangements (copied, not imported)
const was = {
    geneColoursOn: (config) => !!config && ((config.boxes === 'gene_cells' && cellsKind(config) === 'groups') || ((config.boxes || 'gene_groups') === 'gene_groups' && !!(config.box && config.box.palette))),
    genesColoured: (config) => !!config && ((config.boxes === 'gene_cells' && cellsKind(config) === 'groups') || (config.boxes || 'gene_groups') === 'gene_groups')
};
was.ownColours = (config) => config.boxes === 'group_genes' || config.boxes === 'group_cells' || was.geneColoursOn(config);
was.legendOn = (config) => (config.boxes === 'group_genes' ? !(config.legend && config.legend.groups === false)
    : !!was.ownColours(config) && !(config.legend && (config.boxes === 'group_cells' ? config.legend.groups : config.legend.genes) === false));

const ARRANGEMENTS = [undefined, 'gene_groups', 'group_genes', 'gene_cells', 'group_cells'];
const MODES = ['dots', 'heatmap', 'box', 'violin', 'swarm'];
const BOXES = [undefined, {}, { palette: 'tol-bright' }, { groupColors: false }, { geneColors: false }, { palette: 'tol-bright', groupColors: false, geneColors: false }];
const LEGENDS = [undefined, { groups: false }, { genes: false }, { groups: true, genes: true }];
const CELLS = [undefined, 'groups'];

function* everyConfig() {
    for (const boxes of ARRANGEMENTS) for (const mode of MODES) for (const box of BOXES) for (const legend of LEGENDS) for (const cells of CELLS) {
        yield { ...(boxes ? { boxes } : {}), mode, ...(box ? { box } : {}), ...(legend ? { legend } : {}), ...(cells ? { cells } : {}) };
    }
}

test('dotColours: groups in a Swarm of Gene, over groups, genes in a Swarm of Group, over genes, never over cells or outside a Swarm', () => {
    let seen = 0;
    for (const c of everyConfig()) {
        const a = c.boxes || 'gene_groups';
        const box = c.box || {};
        let want = null;
        if (c.mode === 'swarm' && a === 'gene_groups') want = box.groupColors === false ? null : 'groups';
        if (c.mode === 'swarm' && a === 'group_genes') want = box.geneColors === false ? null : 'genes';
        assert.equal(dotColours(c), want, JSON.stringify(c));
        seen++;
    }
    assert.ok(seen > 1000, 'a swept table, not hand-picked cases');
    assert.equal(dotColours(null), null);
});

test('over cells, genesColoured, ownColours and legendOn give what the functions before gave, in every mode and control state', () => {
    for (const c of everyConfig()) {
        if (c.boxes !== 'gene_cells' && c.boxes !== 'group_cells') continue;
        assert.equal(genesColoured(c), c.boxes === 'gene_cells' ? was.genesColoured(c) && cellsKind(c) === 'groups' : false, JSON.stringify(c));
        assert.equal(ownColours(c), was.ownColours(c), JSON.stringify(c));
        assert.equal(legendOn(c), was.legendOn(c), JSON.stringify(c));
        assert.equal(ticksOf(c), c.boxes === 'gene_cells' && cellsKind(c) !== 'groups' ? 'genes' : c.boxes === 'group_cells' ? 'genes' : 'groups');
    }
});

test('the aggregated entries: Box color and the legend follow the dots', () => {
    for (const c of everyConfig()) {
        const a = c.boxes || 'gene_groups';
        if (a !== 'gene_groups' && a !== 'group_genes') continue;
        const kind = dotColours(c);
        const legend = c.legend || {};
        assert.equal(ownColours(c), a === 'group_genes' || kind === 'groups', JSON.stringify(c));
        assert.equal(genesColoured(c), a === 'group_genes' && c.mode === 'swarm', JSON.stringify(c));
        let on = false;
        if (a === 'group_genes') on = (kind === 'genes' ? legend.genes : legend.groups) !== false;
        else if (kind === 'groups') on = legend.groups !== false;
        assert.equal(legendOn(c), on, JSON.stringify(c));
    }
});

test('Group colors is stored only off its default, and the default is one constant', () => {
    assert.equal(GROUP_COLOURS_DEFAULT, true);
    assert.equal(groupColoursOn(undefined), true);
    assert.equal(groupColoursOn({}), true);
    assert.equal(groupColoursOn({ groupColors: false }), false);
    const problems = [];
    assert.deepEqual(cleanBox({ groupColors: false, geneColors: false }, problems), { groupColors: false, geneColors: false });
    assert.equal(cleanBox({ groupColors: true, geneColors: true }, problems), null);
    assert.deepEqual(problems, []);
    cleanBox({ groupColors: 'no', geneColors: 3 }, problems);
    assert.equal(problems.length, 2);
});

const rows = [{ kind: 'gene', label: 'A', section: { index: 0 } }, { kind: 'gene', label: 'B', section: { index: 0 } }, { kind: 'gene', label: 'C', section: { index: 1 } }];

test('Gene, over groups: every dot is its group\'s color in the order drawn, GAP_COLOUR for a group without one, the same in every gene', () => {
    const items = [{ label: 'A', values: [1, 2, 3] }, { label: 'B', values: [4, 5, 6] }];
    const got = setDotColours(items, { kind: 'groups', arrangement: 'gene_groups', groupColours: ['#111111', undefined, '#333333'], rows });
    assert.equal(got, null, 'no gene legend');
    for (const item of items) assert.deepEqual(item.pointColours, ['#111111', GAP_COLOUR, '#333333']);
    // a reorder is a reordered list: the dots follow it
    const again = [{ label: 'A', values: [1, 2, 3] }];
    setDotColours(again, { kind: 'groups', arrangement: 'gene_groups', groupColours: ['#333333', '#111111'], rows });
    assert.deepEqual(again[0].pointColours, ['#333333', '#111111']);
});

test('Group, over genes: every dot is its gene\'s color by name, across two sections, and a one-row section has one dot', () => {
    const items = [
        { label: 'g1', names: ['A', 'B'], values: [1, 2] },
        { label: 'g2', names: ['A', 'B'], values: [3, 4] },
        { label: 'g1', names: ['C'], values: [5] }
    ];
    const colours = setDotColours(items, { kind: 'genes', arrangement: 'group_genes', groupColours: [], rows });
    const want = geneColours(rows);
    assert.deepEqual([...colours], [...want]);
    assert.deepEqual(items[0].pointColours, [want.get('A'), want.get('B')]);
    assert.deepEqual(items[1].pointColours, items[0].pointColours, 'a gene keeps its color in every group');
    assert.deepEqual(items[2].pointColours, [want.get('C')]);
    assert.equal(new Set(want.values()).size, 3);
    const other = setDotColours([{ label: 'x', names: ['A'], values: [1] }], { kind: 'genes', arrangement: 'group_genes', groupColours: [], rows, palette: 'tol-bright' });
    assert.equal(other.get('A'), geneColours(rows, 'tol-bright').get('A'));
});

test('with the control off, or over cells, no dot gets a color of its own', () => {
    for (const [kind, arrangement] of [[null, 'gene_groups'], [null, 'group_genes'], ['groups', 'group_genes'], ['genes', 'gene_groups'], [null, 'gene_cells']]) {
        const items = [{ label: 'A', names: ['A'], values: [1] }];
        assert.equal(setDotColours(items, { kind, arrangement, groupColours: ['#111111'], rows }), null);
        assert.equal(items[0].pointColours, undefined, `${kind} ${arrangement}`);
    }
});
