/**
 * The model of the shared binning control (panels/partition-options/binning-control.js, G9b): what it accepts typed,
 * what each control writes into the stored binning, the zero-bin default of SHR-15, Freeze thresholds (SHR-17), the
 * slider geometry, and the sentences of UX 2.4. The DOM is covered by tests/browser/test_binning_control.py.
 *
 * Run:  node --test annzarro/tests/js/binning-control.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const C = await import('../../../static/js/panels/partition-options/binning-control.js');
const B = await import('../../../static/js/utils/binning.js');
const { countProfile } = await import('../../../static/js/utils/binning-profile.js');
const { populationPhrase, edgesRow, withinRow, movedNotice } = await import('../../../static/js/panels/partition-options/edges-population.js');
const { BINNING_WORDS } = await import('../../../static/js/utils/vocabulary-binning.js');

const hist = (extra = {}) => ({ lo: 0, hi: 10, counts: new Array(100).fill(1), n: 100, n_no_value: 0, n_zero: 0, zero_share: 0,
    has_negative: false, zero_bin_default: false, degenerate: false, ...extra });
const norm = (raw) => B.normalizeBinning(raw).binning;

// --- typed entry (GRP-5) --------------------------------------------------------------------------------------

test('a bin count is a whole number from 2 to 1,000, and anything else says so', () => {
    assert.deepEqual(C.parseBins('4'), { ok: true, value: 4 });
    assert.deepEqual(C.parseBins(' 1,000 '.replace(',', '')), { ok: true, value: 1000 });
    for (const bad of ['', '1', '1001', '3.5', 'abc', '-4', '4e1x', '0x10']) {
        assert.deepEqual(C.parseBins(bad), { ok: false, message: 'Enter a whole number from 2 to 1,000.' }, bad);
    }
});

test('a count plot passes its own limit and the sentence names it', () => {
    assert.deepEqual(C.parseBins('2000', { max: 2000 }), { ok: true, value: 2000 });
    assert.deepEqual(C.parseBins('2001', { max: 2000 }), { ok: false, message: 'Enter a whole number from 2 to 2,000.' });
});

test('thresholds are numbers separated by commas, sorted and de-duplicated for you', () => {
    assert.deepEqual(C.parseThresholds('1.75, 0.5,0.5'), { ok: true, value: [0.5, 1.75] });
    assert.deepEqual(C.parseThresholds('-2; 3'.replace(';', ',')), { ok: true, value: [-2, 3] });
    for (const bad of ['', ' ', 'a, b', '1, , 2', '1,2,', '1 2', 'NaN', 'Infinity']) {
        assert.deepEqual(C.parseThresholds(bad), { ok: false, message: 'Enter numbers separated by commas.' }, JSON.stringify(bad));
    }
});

test('a range is two numbers or "auto" on a side, the first below the second', () => {
    assert.deepEqual(C.parseRange('', '', 'equal_width'), { ok: true, value: null });
    assert.deepEqual(C.parseRange('auto', ' 5 ', 'equal_width'), { ok: true, value: [null, 5] });
    assert.deepEqual(C.parseRange('0', '10', 'equal_width'), { ok: true, value: [0, 10] });
    assert.equal(C.parseRange('5', '5', 'equal_width').ok, false);
    assert.equal(C.parseRange('x', '5', 'equal_width').ok, false);
    assert.equal(C.parseRange('0', '5', 'log').ok, false);
    assert.equal(C.parseRange('0.1', '5', 'log').ok, true);
});

// --- what each control writes ---------------------------------------------------------------------------------

test('a method change keeps the zero bin and the population, and takes the new method\'s own bin count', () => {
    const before = norm({ method: 'equal_count', bins: 6, zero_bin: true, edges_from: 'shown' });
    const w = C.setMethod(before, 'equal_width');
    assert.deepEqual(w, { method: 'equal_width', bins: 6, zero_bin: true, edges_from: 'shown' });
    const d = C.setMethod(norm({ method: 'equal_count' }), 'equal_width');
    assert.deepEqual(d, { method: 'equal_width' });
    assert.deepEqual(C.setMethod(norm({ method: 'equal_width', range: [0, 5], outside: 'exclude' }), 'log'), { method: 'log', outside: 'exclude' });
});

test('manual thresholds from a method take today\'s inner edges, else the middle of the preview, else 0', () => {
    const info = { edges: [0, 1, 2, 3, 10], bins_made: 4 };
    assert.deepEqual(C.setMethod(norm({ method: 'equal_count' }), 'manual', info), { method: 'manual', thresholds: [1, 2, 3] });
    assert.deepEqual(C.setMethod(norm({ method: 'equal_count' }), 'manual', { histogram: hist() }), { method: 'manual', thresholds: [5] });
    assert.deepEqual(C.setMethod(norm({ method: 'equal_count' }), 'manual', null), { method: 'manual', thresholds: [0] });
    const kept = C.setMethod(norm({ method: 'equal_count', zero_bin: true }), 'manual', info);
    assert.equal(kept.zero_bin, true);
    assert.equal('edges_from' in kept, false, 'manual has no population');
});

test('bins, zero bin, population, thresholds and range each change one field and keep the rest', () => {
    const b = norm({ method: 'equal_width', bins: 5, range: [0, 9] });
    assert.deepEqual(C.setBins(b, 10), { method: 'equal_width', range: [0, 9] }, 'the default count is not written');
    assert.deepEqual(C.setBins(b, 7), { method: 'equal_width', bins: 7, range: [0, 9] });
    assert.deepEqual(C.setZeroBin(b, true), { method: 'equal_width', bins: 5, range: [0, 9], zero_bin: true });
    assert.deepEqual(C.setZeroBin(C.setZeroBin(b, true), false), b);
    assert.deepEqual(C.setEdgesFrom(b, 'shown'), { method: 'equal_width', bins: 5, range: [0, 9], edges_from: 'shown' });
    assert.deepEqual(C.setEdgesFrom(C.setEdgesFrom(b, 'shown'), 'all'), b, 'all cells is the default and is not written');
    assert.deepEqual(C.setRange(b, [1, 8]), { method: 'equal_width', bins: 5, range: [1, 8] });
    assert.deepEqual(C.setRange(b, null), { method: 'equal_width', bins: 5 });
    const m = norm({ method: 'manual', thresholds: [1, 2] });
    assert.deepEqual(C.setThresholds(m, [3, 1]), { method: 'manual', thresholds: [1, 3] });
});

test('every control keeps the unknown fields of the binning', () => {
    const b = norm({ method: 'equal_count', future: { a: 1 } });
    for (const out of [C.setBins(b, 5), C.setZeroBin(b, true), C.setEdgesFrom(b, 'shown'), C.setMethod(b, 'equal_width')]) {
        assert.deepEqual(out.future, { a: 1 });
    }
});

// --- sliders ----------------------------------------------------------------------------------------------------

test('a threshold moves between its neighbours and never across them', () => {
    const m = norm({ method: 'manual', thresholds: [1, 4, 8] });
    assert.deepEqual(C.moveThreshold(m, 1, 5).thresholds, [1, 5, 8]);
    assert.equal(C.moveThreshold(m, 1, 8), null, 'onto a neighbour');
    assert.equal(C.moveThreshold(m, 1, 0.5), null, 'past a neighbour');
    assert.equal(C.moveThreshold(m, 1, 4), null, 'unchanged');
    assert.deepEqual(C.moveThreshold(m, 0, -3).thresholds, [-3, 4, 8], 'the outer ones are free');
    assert.deepEqual(C.moveThreshold(m, 2, 99).thresholds, [1, 4, 99]);
    assert.equal(C.moveThreshold(m, 5, 2), null, 'no such threshold');
});

test('the preview maps a value to a place on the line and back, and keys step by 1% and 10%', () => {
    const h = hist({ lo: 2, hi: 12 });
    assert.equal(C.fractionOf(2, h), 0);
    assert.equal(C.fractionOf(7, h), 0.5);
    assert.equal(C.fractionOf(99, h), 1);
    assert.equal(C.fractionOf(-9, h), 0);
    assert.equal(C.valueAt(0.5, h), 7);
    assert.equal(C.keyStep(h, false), 0.1);
    assert.equal(C.keyStep(h, true), 1);
    assert.equal(C.keyStep(hist({ degenerate: true, lo: 3, hi: 3 }), false), 0.01 * 1, 'a flat preview still steps');
});

test('the bars scale to the tallest bin without spreading the counts into a call', () => {
    const counts = new Array(100).fill(0);
    counts[3] = 400000; counts[4] = 100000;
    const bars = C.barHeights(hist({ counts }));
    assert.equal(bars.length, 100);
    assert.equal(bars[3], 1);
    assert.equal(bars[4], 0.25);
    assert.equal(bars[0], 0);
    assert.deepEqual(C.barHeights(hist({ counts: [] })), []);
});

// --- the zero bin (SHR-15) --------------------------------------------------------------------------------------

test('with the zero bin on, the zeros are not in the bars, so the spike does not flatten the rest', () => {
    const counts = new Array(100).fill(10);
    counts[0] = 710;
    const h0 = hist({ counts, n_zero: 700 });
    assert.equal(C.barHeights(h0)[0], 1);
    const bars = C.barHeights(h0, { zeroBin: true });
    assert.equal(bars[0], 1, 'the first bar keeps its non-zero cells, which here tie with the rest');
    assert.equal(bars[1], 1);
    assert.deepEqual(C.barHeights({ ...h0, lo: 1 }, { zeroBin: true })[0], 1, 'a preview that does not start at 0 has no zeros in it');
});

test('the zero bin is on by default at 25% zeros, only for a factory binning, and never when a value is negative', () => {
    const many = { histogram: hist({ zero_share: 0.6, zero_bin_default: true }) };
    assert.equal(C.zeroBinDefault(norm({ method: 'equal_count' }), many), true);
    assert.equal(C.zeroBinDefault(norm({ method: 'equal_count', bins: 3 }), many), false, 'an edited binning is the user\'s');
    assert.equal(C.zeroBinDefault(norm({ method: 'equal_count', zero_bin: true }), many), false, 'already on');
    assert.equal(C.zeroBinDefault(norm({ method: 'equal_count' }), { histogram: hist({ zero_share: 0.2, zero_bin_default: false }) }), false);
    assert.equal(C.zeroBinDefault(norm({ method: 'equal_count' }), null), false);
    assert.equal(C.zeroBinDefault(norm({ method: 'equal_count' }), {}), false);
    assert.equal(C.zeroBinOffered({ histogram: hist({ has_negative: true }) }), false);
    assert.equal(C.zeroBinOffered({ histogram: hist() }), true);
    assert.equal(C.zeroBinOffered(null), true, 'offered until the preview says otherwise');
});

// --- Freeze thresholds (SHR-17) ---------------------------------------------------------------------------------

test('freeze keeps today\'s inner edges as manual thresholds and the zero bin, and is null where there is nothing to freeze', () => {
    const info = { edges: [0.4, 0.93, 1.6, 2.2, 9], bins_made: 4 };
    assert.deepEqual(C.freeze(norm({ method: 'equal_count', zero_bin: true }), info), { method: 'manual', thresholds: [0.93, 1.6, 2.2], zero_bin: true });
    assert.equal(C.freeze(norm({ method: 'manual', thresholds: [1] }), info), null);
    assert.equal(C.freeze(norm({ method: 'equal_count' }), { ...info, degenerate: true }), null);
    assert.equal(C.freeze(norm({ method: 'equal_count' }), null), null);
});

// --- the sentences of UX 2.4 ------------------------------------------------------------------------------------

test('the line under the chips names the population the edges came from', () => {
    assert.equal(C.edgesLine({ edges_from: 'shown', edges_n: 8090 }), 'Edges from the 8,090 cells of the cell subset.');
    assert.equal(C.edgesLine({ edges_from: 'all', edges_n: 8090 }), 'Edges from all 8,090 cells of the dataset.');
    assert.equal(C.edgesLine({ edges_from: 'shown', edges_n: 1 }), 'Edges from the 1 cell of the cell subset.');
    assert.equal(C.edgesLine({}), '');
    assert.equal(C.edgesLine(null), '');
});

test('the notes say fewer bins made, cells with no bin, degenerate data and clamped cells, each once', () => {
    const merged = C.binningNotes(norm({ method: 'equal_count', bins: 4 }), { bins_asked: 4, bins_made: 3, edges: [0, 1, 2, 3] });
    assert.deepEqual(merged.map((n) => n.text), ['4 bins asked, 3 made: many cells share the same value, so edges merged.']);
    const log = C.binningNotes(norm({ method: 'log' }), { bins_asked: 10, bins_made: 10, n_no_value: 312, edges: [1, 2] });
    assert.deepEqual(log.map((n) => n.text), ['312 cells at or below 0 have no bin. Turn on Zero as its own bin to keep them.']);
    assert.deepEqual(C.binningNotes(norm({ method: 'log', zero_bin: true }), { bins_asked: 10, bins_made: 10, n_no_value: 312 }), []);
    const flat = C.binningNotes(norm({ method: 'equal_count' }), { degenerate: true, value: 1.2, edges: [1.2], bins_asked: 4, bins_made: 1 });
    assert.deepEqual(flat.map((n) => n.text), ['All cells share one value.'], 'a degenerate reply is not also "fewer bins made"');
    const clamp = C.binningNotes(norm({ method: 'equal_width', range: [0, 5] }), { bins_asked: 10, bins_made: 10, n_outside: 41, edges: [0, 5] });
    assert.deepEqual(clamp.map((n) => n.text), ['41 cells outside the range are in the end bins.']);
    const clampPair = C.binningNotes(norm({ method: 'equal_width', range: [0, 5] }), { bins_asked: 10, bins_made: 10, n_outside: [30, 11] });
    assert.deepEqual(clampPair.map((n) => n.text), ['41 cells outside the range are in the end bins.'], 'the reply gives [below, above]');
    assert.deepEqual(C.binningNotes(norm({ method: 'equal_width', range: [0, 5], outside: 'exclude' }), { n_outside: 41, bins_asked: 10, bins_made: 10 }, countProfile('histogram', 'x'))
        .map((n) => n.text), [], 'a count plot says it in its status strip');
    assert.deepEqual(C.binningNotes(norm({ method: 'equal_count' }), null), []);
});

test('the help under Range depends on who asks', () => {
    assert.equal(C.rangeHelp(B.GROUPING_PROFILE), 'Values outside go into the first or last bin, labelled ≤ and ≥.');
    assert.equal(C.rangeHelp(countProfile('histogram', 'x')), 'Values outside are left out and counted.');
});

test('the frozen line and the moved-edges line', () => {
    assert.equal(C.frozenLine({ method: 'equal_count', population: 'the 8,090 cells of the cell subset' }), 'Frozen from equal count on the 8,090 cells of the cell subset.');
    assert.equal(C.movedLine(2431), 'Edges now come from the 2,431 cells of the cell subset.');
});

test('the line under the chips says the kept cells: of the dataset under all cells, of the cell subset under the subset', () => {
    assert.equal(C.edgesLine({ edges_from: 'all', edges_n: 1204, edges_within: 'kept' }), 'Edges from 1,204 cells: the cells of the dataset that the factors above keep.');
    assert.equal(C.edgesLine({ edges_from: 'shown', edges_n: 1204, edges_within: 'kept' }), 'Edges from 1,204 cells: the cells of the cell subset that the factors above keep.');
    assert.equal(C.edgesLine({ edges_from: 'all', edges_n: 1, edges_within: 'kept' }), 'Edges from 1 cell: the cell of the dataset that the factors above keep.');
    assert.equal(C.edgesLine({ edges_from: 'all', edges_n: 8090, edges_within: 'population' }), 'Edges from all 8,090 cells of the dataset.');
});

test('the moved notice and the frozen phrase for the kept cells', () => {
    assert.equal(C.movedLine(1204, 'kept'), 'Edges now come from 1,204 cells: the factors above keep other cells now.');
    assert.equal(C.movedLine(2431), 'Edges now come from the 2,431 cells of the cell subset.');
    assert.equal(populationPhrase({ edges_from: 'shown', edges_n: 1204, edges_within: 'kept' }), 'the 1,204 cells the factors above keep');
    assert.equal(populationPhrase({ edges_from: 'all', edges_n: 1204, edges_within: 'kept' }), 'the 1,204 cells the factors above keep');
});

test('the notice fires when the edges move under the cell subset or under kept, and not under all cells alone', () => {
    const was = { sig: 's', n: 100, from: 'shown', within: 'population' };
    assert.equal(movedNotice(was, 's', { edges_from: 'shown', edges_n: 90 }), 90);
    assert.equal(movedNotice(was, 's', { edges_from: 'shown', edges_n: 100 }), null);
    assert.equal(movedNotice(was, 'other', { edges_from: 'shown', edges_n: 90 }), null, 'an edit is not a move');
    assert.equal(movedNotice({ sig: 's', n: 100, from: 'all', within: 'kept' }, 's', { edges_from: 'all', edges_within: 'kept', edges_n: 40 }), 40);
    assert.equal(movedNotice({ sig: 's', n: 100, from: 'all', within: 'population' }, 's', { edges_from: 'all', edges_n: 99 }), null);
    assert.equal(movedNotice(null, 's', { edges_from: 'shown', edges_n: 90 }), null);
});

test('edges_within is written by its own control and kept by the others', () => {
    const b = norm({ method: 'equal_count', bins: 5 });
    const kept = C.setEdgesWithin(b, 'kept');
    assert.deepEqual(kept, { method: 'equal_count', bins: 5, edges_within: 'kept' });
    assert.deepEqual(C.setEdgesWithin(kept, 'population'), b);
    assert.deepEqual(C.setBins(kept, 7), { method: 'equal_count', bins: 7, edges_within: 'kept' });
    assert.deepEqual(C.setEdgesFrom(kept, 'shown'), { method: 'equal_count', bins: 5, edges_from: 'shown', edges_within: 'kept' });
    assert.deepEqual(C.setMethod(kept, 'equal_width'), { method: 'equal_width', bins: 5, edges_within: 'kept' }, 'the choice stays through a method with edges');
    assert.equal('edges_within' in C.setMethod(kept, 'manual', { edges: [0, 1, 2], bins_made: 2, degenerate: false }), false, 'manual has no edges to take');
});

test('the check under Edges from: shown from the second factor on, off in a count plot, and it says when it changes nothing yet', () => {
    const made = [];
    const h = (tag, props = {}, ...children) => { const n = { tag, props, children }; made.push(n); return n; };
    const applied = [];
    const row = (binning, aboveLeaves) => withinRow({ h, binning, name: 'Cd3e', aboveLeaves, apply: (b, text) => applied.push([b, text]),
        write: (v) => ({ ...binning, edges_within: v }) });
    const flat = (n) => (n.children || []).flatMap((c) => (typeof c === 'string' ? [c] : [c, ...flat(c)]));
    const text = (n) => flat(n).map((c) => (typeof c === 'string' ? c : (c.props && c.props.text) || '')).join('');
    const r = row({ method: 'equal_count' }, true);
    assert.equal(text(r), ' Only the cells that the factors above keep');
    const label = flat(r).find((c) => c.tag === 'label');
    assert.equal(label.props.title, 'The edges come from the cells that are still in a group after the factors above this one. A factor above set to Leave out of all groups takes its cells out of these edges. Moving a factor up or down changes the edges.');
    const box = flat(r).find((c) => c.tag === 'input');
    assert.equal(box.props.type, 'checkbox');
    assert.equal(box.props.checked, false);
    assert.equal(flat(r).some((c) => c.props && /pbc-within-help/.test(c.props.class || '')), false);
    box.checked = true;
    box.props.on.change();
    box.checked = false;
    box.props.on.change();
    assert.deepEqual(applied.map((a) => a[1]), ['edges within kept cells of Cd3e', 'edges within all cells of Cd3e']);
    const none = row({ method: 'equal_count', edges_within: 'kept' }, false);
    assert.equal(flat(none).find((c) => c.tag === 'input').props.checked, true);
    assert.equal(text(none), ' Only the cells that the factors above keepNo factor above leaves cells out, so this changes nothing yet.');
});

test('the population as a phrase, for the frozen line', () => {
    assert.equal(populationPhrase({ edges_from: 'shown', edges_n: 3000 }), 'the 3,000 cells of the cell subset');
    assert.equal(populationPhrase({ edges_from: 'all', edges_n: 8090 }), 'all 8,090 cells of the dataset');
    assert.equal(populationPhrase(null), 'the cell subset');
    assert.equal(populationPhrase({ edges_from: 'shown' }), 'the cell subset');
});

test('the Edges from row: all cells first and the default, then the cell subset, each with its own tooltip and undo title', () => {
    const made = [];
    const h = (tag, props = {}, ...children) => { const n = { tag, props, children }; made.push(n); return n; };
    const applied = [];
    const row = (binning, fallback) => edgesRow({ h, group: 'g', binning, name: 'Cd3e', fallback, apply: (b, text) => applied.push([b, text]),
        write: (v) => ({ ...binning, edges_from: v }) });
    const radios = (r) => r.children.flatMap((c) => (c.children || [])).filter((c) => c.tag === 'label');
    const r = radios(row({ method: 'equal_count' }, 'all'));
    assert.deepEqual(r.map((l) => l.children[1]), [' All cells', ' Cell subset']);
    assert.deepEqual(r.map((l) => l.children[0].props.value), ['all', 'shown']);
    assert.deepEqual(r.map((l) => l.children[0].props.checked), [true, false], 'a grouping with nothing stored is on all cells');
    assert.deepEqual(radios(row({ method: 'equal_count', edges_from: 'shown' }, 'all')).map((l) => l.children[0].props.checked), [false, true]);
    assert.deepEqual(radios(row({ method: 'equal_count' }, 'shown')).map((l) => l.children[0].props.checked), [false, true], 'a count plot with nothing stored is on the cell subset');
    assert.equal(r[0].props.title, 'Every cell of the dataset. The edges stay put when the cell subset changes.');
    assert.equal(r[1].props.title, 'The cells of the cell subset, the sample and its filter (see the dataset bar). The edges move when the subset changes.');
    r[1].children[0].checked = true;
    r[1].children[0].props.on.change();
    r[0].children[0].checked = true;
    r[0].children[0].props.on.change();
    assert.deepEqual(applied.map((a) => a[1]), ['edges from the cell subset of Cd3e', 'edges from all cells of Cd3e']);
    assert.equal(BINNING_WORDS.edgesFrom, 'Edges from');
});

test('a card for a panel with no preview yet draws a model with no histogram and no edges without throwing', () => {
    for (const b of [{ method: 'equal_count' }, { method: 'manual', thresholds: [1] }, { method: 'equal_width', range: [0, 1] }, { method: 'categories' }]) {
        assert.doesNotThrow(() => C.binningNotes(norm(b), null));
        assert.doesNotThrow(() => C.lineValues(norm(b), null));
    }
    assert.deepEqual(C.lineValues(norm({ method: 'manual', thresholds: [3, 1] }), null), [1, 3]);
    assert.deepEqual(C.lineValues(norm({ method: 'equal_count' }), { edges: [0, 1, 2, 5] }), [1, 2]);
    assert.deepEqual(C.lineValues(norm({ method: 'equal_count' }), { edges: [0, 5], degenerate: true }), []);
});

test('typed thresholds that read as a stored one keep its full value', () => {
    assert.equal(C.thresholdText(2.55345568525), '2.55346');
    assert.deepEqual(C.keepStored([2.55346, 7], [2.55345568525, 6]), [2.55345568525, 7]);
    assert.deepEqual(C.keepStored([2.5535, 7], [2.55345568525, 6]), [2.5535, 7], 'a different number is the user\'s');
    assert.deepEqual(C.keepStored([1], []), [1]);
});

test('a number read by its values (the categories method) is labelled as the categories the engine answers with, not as bins (a plot of it never drew)', async () => {
    const { defaultLabelMaps } = await import('../../../static/js/utils/cell-grouping.js');
    const recipe = { partitionings: [{ source: { type: 'obs', key: 'batch' }, binning: { method: 'categories' } }] };
    // the engine answers a column split by its values as a categorical partitioning: levels `c:<value>`, no edges, no bins_made
    const reply = { partitionings: [{ kind: 'categorical', levels: ['c:0', 'c:1', 'c:2.5'], categories: ['c:0', 'c:1', 'c:2.5'] }] };
    const [labels] = defaultLabelMaps(recipe, reply);
    assert.deepEqual([...labels.keys()], ['c:0', 'c:1', 'c:2.5']);
    assert.equal(labels.get('c:2.5'), '2.5');
});
