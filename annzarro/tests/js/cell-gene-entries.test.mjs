/**
 * The entries of a Cell-Gene Plot's list (design 0.9.1, add genes): single genes `{gene}`, the third form `rows: 'both'`, and what the
 * operations do with them. No page.
 *
 * Run:  node --test annzarro/tests/js/cell-gene-entries.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { normalizeCellGene, addSection, removeSection, moveSection, setSectionRows, setSectionTitle } from '../../../static/js/panels/cell-gene/sections.js';
import { addGene, canAddGene, planEntries, isGeneEntry, MAX_SINGLE_GENES, chipsToSection, singleGenesOf } from '../../../static/js/panels/cell-gene/entries.js';

const golden = (name) => JSON.parse(readFileSync(new URL(`../data/golden/${name}.json`, import.meta.url), 'utf8'));
const read = (sections) => normalizeCellGene({ version: 1, sections });
const base = () => normalizeCellGene({ version: 1, sections: [] }).config;

test('the normaliser: the table of design 1.1, row by row', () => {
    const sections = (raw) => read(raw);
    // a single gene stays as it is
    let r = sections([{ gene: 'CD3E' }]);
    assert.deepEqual(r.config.sections, [{ gene: 'CD3E' }]);
    assert.deepEqual(r.problems, []);
    // a single gene has no form and no title: they are dropped, silently
    r = sections([{ gene: 'CD3E', rows: 'set', title: 'x', color: { stat: 'mean' } }]);
    assert.deepEqual(r.config.sections, [{ gene: 'CD3E' }]);
    assert.deepEqual(r.problems, []);
    // a source beside a gene: a section, the gene deleted, nothing said
    r = sections([{ source: 'sig-1', gene: 'CD3E' }]);
    assert.deepEqual(r.config.sections, [{ source: 'sig-1', rows: 'genes' }]);
    assert.deepEqual(r.problems, []);
    // neither: dropped with the problem line
    for (const bad of [{ gene: '' }, { gene: 3 }, {}, 'x', null]) {
        r = sections([bad]);
        assert.deepEqual(r.config.sections, [], JSON.stringify(bad));
        assert.deepEqual(r.problems, ['entry 1: no source and no gene, left out'], JSON.stringify(bad));
    }
    // the same gene twice: both kept (a link is never rewritten)
    r = sections([{ gene: 'CD3E' }, { gene: 'CD3E' }]);
    assert.equal(r.config.sections.length, 2);
    assert.deepEqual(r.problems, []);
});

test("rows: 'both' is kept by the normaliser with no problem; an unknown form is still genes with a problem", () => {
    let r = read([{ source: 's1', rows: 'both', title: 'T' }]);
    assert.deepEqual(r.config.sections, [{ source: 's1', rows: 'both', title: 'T' }]);
    assert.deepEqual(r.problems, []);
    r = read([{ source: 's1', rows: 'nope' }]);
    assert.equal(r.config.sections[0].rows, 'genes');
    assert.equal(r.problems.length, 1);
});

test('the golden configurations still come out of the normaliser as they did: no problem, no notice, no gene entry', () => {
    for (const name of ['cell_gene_1', 'cell_gene_6', 'link_cell_gene_grouping_detect_above']) {
        const raw = golden(name);
        const once = normalizeCellGene(raw);
        assert.ok(!once.config.sections.some(isGeneEntry), name);
        assert.deepEqual(once.problems, [], name);
        assert.deepEqual(normalizeCellGene(once.config).config, once.config, `${name} is a fixed point`);
    }
});

test('addGene and canAddGene: appended last; a gene already single is refused with its position and the same object; the cap', () => {
    let cfg = addSection(addSection(base(), 's1'), 's2');
    assert.deepEqual(canAddGene(cfg, 'CD3E'), { ok: true });
    cfg = addGene(cfg, 'CD3E');
    assert.deepEqual(cfg.sections[2], { gene: 'CD3E' });
    const again = canAddGene(cfg, 'CD3E');
    assert.equal(again.ok, false);
    assert.equal(again.position, 3);
    assert.equal(again.reason, 'Already a row of its own (position 3).');
    assert.equal(addGene(cfg, 'CD3E'), cfg, 'the same configuration');
    // a gene inside a section is not a single gene: allowed
    assert.equal(canAddGene(cfg, 'GENE-IN-A-SECTION').ok, true);
    assert.equal(canAddGene(cfg, null).ok, false);
    assert.match(canAddGene(cfg, '').reason, /No gene is focused/);
    let full = base();
    for (let i = 0; i < MAX_SINGLE_GENES; i++) full = addGene(full, `G${i}`);
    assert.equal(full.sections.length, MAX_SINGLE_GENES);
    const over = canAddGene(full, 'ONE-MORE');
    assert.equal(over.ok, false);
    assert.match(over.reason, /holds up to 100 single genes/);
    assert.equal(addGene(full, 'ONE-MORE'), full);
});

test('remove and move work on single genes; setSectionRows and setSectionTitle return the same object for one', () => {
    let cfg = addGene(addGene(addSection(base(), 's1'), 'A'), 'B');
    assert.deepEqual(removeSection(cfg, 1).sections.map((e) => e.gene ?? e.source), ['s1', 'B']);
    assert.deepEqual(moveSection(cfg, 2, 0).sections.map((e) => e.gene ?? e.source), ['B', 's1', 'A']);
    assert.equal(setSectionRows(cfg, 1, 'set'), cfg);
    assert.equal(setSectionTitle(cfg, 1, 'x'), cfg);
    assert.equal(setSectionRows(cfg, 0, 'set').sections[0].rows, 'set');
});

test("setSectionRows to and from 'both' keeps the title", () => {
    let cfg = setSectionTitle(addSection(base(), 's1'), 0, 'Mine');
    cfg = setSectionRows(cfg, 0, 'both');
    assert.deepEqual(cfg.sections[0], { source: 's1', rows: 'both', title: 'Mine' });
    cfg = setSectionRows(cfg, 0, 'set');
    assert.deepEqual(cfg.sections[0], { source: 's1', rows: 'set', title: 'Mine' });
});

test("planEntries: a 'both' entry is its genes then one row, both of its index; the others follow, still mapping back", () => {
    const sections = [{ source: 'a', rows: 'genes' }, { source: 'b', rows: 'both', title: 'B' }, { gene: 'X' }, { source: 'c', rows: 'set' }];
    const plan = planEntries(sections);
    assert.deepEqual(plan.map((p) => p.of), [0, 1, 1, 2, 3]);
    assert.deepEqual(plan.map((p) => p.entry.rows ?? 'gene'), ['genes', 'genes', 'set', 'gene', 'set']);
    assert.equal(plan[1].entry.title, 'B');
    assert.equal(plan[2].entry.title, 'B');
    assert.equal(plan[1].entry.source, 'b');
    assert.equal(sections[1].rows, 'both', 'the configuration is not touched');
});

// ---- the plan and the drawing of single genes (commit 3) ----

const { planFeatures } = await import('../../../static/js/panels/cell-gene/sections.js');
const { resolveGeneEntry } = await import('../../../static/js/panels/cell-gene/entries.js');
const D = await import('../../../static/js/panels/cell-gene/draw.js');
const { PLOT_PALETTES } = await import('../../../static/js/utils/plot-theme.js');
const { summarizeCellGene } = await import('../../../static/js/panels/summaries/cell-gene.js');

const section = (name, genes) => ({ section: { source: name, rows: 'genes' }, genes, title: name, scoreRecipe: () => null, down: 0 });
const single = (gene, has = true) => ({ ...resolveGeneEntry(gene, () => has), section: { gene }, single: true, title: '' });

test('planFeatures: the rows of a run of single genes carry the run\'s first index as `section` and their own as `entry`', () => {
    const plan = planFeatures({ sections: [section('A', ['G1', 'G2']), single('X'), single('Y'), single('Z'), section('B', ['H']), single('W')],
        color: { stat: 'mean', layer: 'X' }, size: null });
    assert.deepEqual(plan.rows.map((r) => [r.label, r.section, r.entry]),
        [['G1', 0, undefined], ['G2', 0, undefined], ['X', 1, 1], ['Y', 1, 2], ['Z', 1, 3], ['H', 4, undefined], ['W', 5, 5]]);
});

test('planFeatures: a gene the dataset lacks has no row, and does not split its run; a gene that is single and in a section is one feature', () => {
    const plan = planFeatures({ sections: [single('X'), single('GONE', false), single('Y'), section('A', ['X'])], color: { stat: 'mean', layer: 'X' }, size: null });
    assert.deepEqual(plan.rows.map((r) => [r.kind, r.label, r.section]), [['gene', 'X', 0], ['gene', 'Y', 0], ['gene', 'X', 3]]);
    assert.equal(plan.features.length, 2, 'X is read once, whichever entry asks for it');
});

test('resolveGeneEntry: the gene when the dataset has it; no gene and the reason when it has not', () => {
    const has = resolveGeneEntry('CD3E', () => true);
    assert.deepEqual([has.genes, has.total, has.missing, has.empty], [['CD3E'], 1, 0, null]);
    const lacks = resolveGeneEntry('CD3E', () => false);
    assert.deepEqual([lacks.genes, lacks.missing], [[], 1]);
    assert.match(lacks.empty, /CD3E is not in this dataset; no row is drawn\./);
});

function figureModel(titles, kinds = []) {
    const rows = titles.map((title, r) => ({ kind: kinds[r] || 'gene', label: `G${r}`, gapBefore: 0, section: { index: title === '' ? 9 : r, title } }));
    return { mode: 'dots', swap: false, pixels: { width: 900, height: 600 }, annotations: { brackets: { titles: true } },
        groups: [{ label: 'g0', n: 10 }, { label: 'g1', n: 20 }],
        rows,
        color: { id: 'mean|X', stat: 'mean', layer: 'X', scaling: 'none', values: new Float64Array(rows.length * 2).map((_, i) => i), colorscale: 'Viridis' },
        size: { id: 'pct|X', stat: 'fraction_of_cells', layer: 'X', detectAbove: 0, values: new Float64Array(rows.length * 2).map((_, i) => (i * 13) % 101) } };
}

test('draw: rows whose section has no title have no bracket, no title and no bracket room; a mixed plot brackets the titled runs only', () => {
    const none = D.buildFigure(figureModel(['', '', '']), PLOT_PALETTES.light);
    assert.equal(none.data.filter((t) => t.name === 'section brackets' || t.name === 'section hover').length, 0);
    assert.equal((none.layout.annotations || []).filter((a) => a.name === 'section title').length, 0);
    const withBrackets = D.buildFigure(figureModel(['A', 'B', 'C']), PLOT_PALETTES.light);
    const mixed = D.buildFigure(figureModel(['A', '', 'B']), PLOT_PALETTES.light);
    const titles = (mixed.layout.annotations || []).filter((a) => a.name === 'section title').map((a) => a.text);
    assert.deepEqual(titles, ['A', 'B']);
    assert.equal(mixed.data.find((t) => t.name === 'section hover').hovertext.length, 2);
    assert.ok(withBrackets.data.some((t) => t.name === 'section brackets'));
});

test('summaries: a single gene is "Gene N: <name>", never "not readable", and the short line counts both', () => {
    const out = summarizeCellGene({ sections: [{ source: 's1', rows: 'genes' }, { gene: 'CD3E' }, { gene: 'MS4A1' }], mode: 'dots' }, { titleOf: () => 'Sig', sourceName: () => 'x' });
    assert.ok(out.inputs.some((i) => i.label === 'Gene 2' && i.value === 'CD3E'));
    assert.ok(out.inputs.some((i) => i.label === 'Gene 3' && i.value === 'MS4A1'));
    assert.ok(!out.inputs.some((i) => i.value === 'not readable'));
    assert.match(out.short, /1 section · 2 genes/);
});

test('chipsToSection: the section stands at the first chip, every chip goes, the sections keep their order; fewer than two chips: the same object', () => {
    let cfg = addSection(base(), 's1');
    cfg = addGene(cfg, 'A');
    cfg = addSection(cfg, 's2');
    cfg = addGene(addGene(cfg, 'B'), 'C');
    assert.deepEqual(singleGenesOf(cfg), ['A', 'B', 'C']);
    const out = chipsToSection(cfg, 'sig-new');
    assert.deepEqual(out.sections.map((e) => e.source), ['s1', 'sig-new', 's2']);
    assert.deepEqual(out.sections[1], { source: 'sig-new', rows: 'genes' });
    assert.ok(!out.sections.some(isGeneEntry));
    const one = addGene(addSection(base(), 's1'), 'A');
    assert.equal(chipsToSection(one, 'x'), one);
    assert.equal(chipsToSection(addSection(base(), 's1'), 'x').sections.length, 1);
});

test('draw: a one-row section has no bracket (its row label is its name); a Genes section keeps its bracket', () => {
    const mixed = D.buildFigure(figureModel(['A', 'B', 'C'], ['gene', 'set', 'gene']), PLOT_PALETTES.light);
    assert.deepEqual((mixed.layout.annotations || []).filter((a) => a.name === 'section title').map((a) => a.text), ['A', 'C']);
    assert.equal(mixed.data.find((t) => t.name === 'section hover').hovertext.length, 2);
    const allSets = D.buildFigure(figureModel(['A', 'B'], ['set', 'set']), PLOT_PALETTES.light);
    assert.equal(allSets.data.filter((t) => t.name === 'section brackets').length, 0, 'no bracket and no room for one');
    assert.equal((allSets.layout.annotations || []).filter((a) => a.name === 'section title').length, 0);
    const genes = D.buildFigure(figureModel(['A', 'B'], ['gene', 'gene']), PLOT_PALETTES.light);
    assert.ok(genes.data.some((t) => t.name === 'section brackets'));
});
