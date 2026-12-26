/**
 * A line never gives a value that was not in force: a size the page works out, or a value kept under a switch that is off. It walks every setting of the schema
 * that a switch puts out of force, through the comparison the card uses and through the notice and Review of several changes.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { load, page, view, useMiniDom } from './agents-page.mjs';

useMiniDom();
const { DESCRIPTORS, switchedBy } = await load('panels/schema/index.js');
const { TOLD_TOGETHER } = await load('utils/panel-summary.js');
const { AUTOMATIC_IF_EMPTY } = await load('utils/value-diff.js');
await load('panels/registrations.js');
const { diffViews } = await load('utils/view-diff.js');
const { changeLines } = await load('agents/proposal-check.js');

/** The first value, far from every default; the second and the third are what is set. */
const VALUES = { pointSize: [1.37, 8, 7], pointOpacity: [0.13, 0.4, 0.6], valueRef: [1.37, 8, 7] };
const CASES = Object.keys(DESCRIPTORS).flatMap((type) => Object.entries(switchedBy(type)).map(([key, { by, word }]) => ({ type, key, by, word })));
/** The lines of a panel that are about the setting or its switch. */
const about = (lines, { type, key, by }) => lines.filter((line) => [key, by].some((k) => line.includes(` ${DESCRIPTORS[type].keys[k].label}`)));

test('every setting a switch puts out of force has values here, and is told in one line with its switch', () => {
    assert.deepEqual([...new Set(CASES.map((c) => c.key))].sort(), Object.keys(VALUES).sort());
    for (const { key, by } of CASES) assert.ok(Object.values(TOLD_TOGETHER.config).some((keys) => keys.includes(key) && keys.includes(by)), `${key} and ${by}`);
});

for (const one of CASES) {
    const { type, key, by, word } = one, [kept, first, second] = VALUES[key], label = DESCRIPTORS[type].keys[key].label, id = `${type}-1`;
    const on = { [key]: kept, [by]: true }, set = (value, more = {}) => ({ [id]: { title: 'Mine', [key]: value, [by]: false, ...more } }), user = { [id]: { title: 'Mine', ...on } };
    const line = (rest) => `“Mine” ${label}: ${rest}`, told = (lines) => about(lines, one);
    // the step's own line knows the size there was; the comparison of several steps has it no more
    const seen = word === 'automatic' ? `automatic (${kept})` : word;

    test(`${type} ${key}: the card says what was on screen, both ways`, () => {
        const rows = (from, to) => diffViews({ view: view(from) }, { view: view(to), origin: 'proposal' }).panels[0].changes.filter((c) => (c.of || []).some((k) => [key, by].includes(k))).map((c) => [c.label, c.old, c.new]);
        assert.deepEqual(rows(user, set(first)), [[label, seen, String(first)]]);
        assert.deepEqual(rows(set(first), user), [[label, String(first), word]], 'what it will be is not known yet');
        assert.deepEqual(rows({ [id]: { ...user[id], _closed: true } }, { [id]: { ...set(first)[id], _closed: true } }), [[label, word, String(first)]], 'a closed panel shows no value');
    });

    test(`${type} ${key}: the notice and Review of one step, two, another kind first, and back`, async () => {
        const other = { title: 'Other' }, more = Object.keys(DESCRIPTORS[type].keys).includes('hideOutliers') ? { hideOutliers: true } : { printMedians: true };
        const said = async (steps, check) => {
            for (const look of ['notice', 'review']) {
                const w = page(user);
                for (const step of steps) await w.agent(step);
                check(told(await w[look]()), look);
            }
        };
        await said([set(first), set(second)], (lines, at) => assert.deepEqual(lines, [line(`${word} → ${second}`)], at));
        await said([set(first), set(second), set(first)], (lines, at) => assert.deepEqual(lines, [line(`${word} → ${first}`)], at));
        // another kind of change first, then this one once
        await said([{ [id]: { ...user[id], ...more } }, set(first, more)], (lines, at) => assert.deepEqual(lines, [line(`${word} → ${first}`)], at));
        await said([{ [id]: { ...user[id], ...more } }, { [id]: { ...user[id], ...more, ...other } }, set(first, { ...more, ...other })], (lines, at) => assert.ok(lines.length === 1 && lines[0].endsWith(`${label}: ${word} → ${first}`), `${at}: ${lines}`));
        // and back to what it was: nothing is told as a number nobody had
        await said([set(first), set(second), user], (lines, at) => assert.deepEqual(lines, [line(`${second} → ${word}, as it was before`)], at));
    });

    test(`${type} ${key}: with another agent, or the user, between`, async () => {
        const w = page(user);
        await w.agent(set(first), 'One');
        await w.agent(set(second), 'Two');
        assert.deepEqual(told(w.notice('Two')), [line(`${first} (by “One”) → ${second}, yours was ${word}`)]);
        assert.deepEqual(told(w.notice('One')), [line(`${seen} → ${first}, changed again since`)]);
        const u = page(user);
        await u.agent(set(first), 'One');
        await u.user(set(second));
        const lines = told(u.notice('One'));
        assert.deepEqual(lines, [line(`${seen} → ${first}, changed again since`)]);
    });
}

test('a kept value that changes while it is off is told as off', () => {
    const at = (valueRef) => ({ 'cell-gene-1': { title: 'Mine', valueRef, valueRefOff: true } });
    const { changes } = diffViews({ view: view(at(1)) }, { view: view(at(2)), origin: 'proposal' }).panels[0];
    assert.deepEqual(changes.filter((c) => c.of?.includes('valueRef')).map((c) => [c.label, c.old, c.new]), [['Reference value', 'off (1)', 'off (2)']]);
});

test('a word stands without quotes only where it is ours, whatever a title, a column, a level or a palette is called', () => {
    const lines = (type, from, to, more = {}) => {
        const at = ({ constants, ...config }) => ({ view: { ...view({ [`${type}-1`]: { title: 'Mine', ...config } }), constants } });
        return changeLines(diffViews(at(from), { ...at(to), origin: 'proposal', ...more }));
    };
    const column = (key) => ({ type: 'obs', key, column: '' }), plot = { x: column('A'), y: column('B'), color: column('A') };
    for (const word of ['off', 'on', 'none', 'default', 'automatic', 'automatic (3.5)', 'off (1)', '5', '-3.5']) {
        const quoted = `“${word}”`;
        assert.deepEqual(lines('cell-plot', plot, { ...plot, title: word }), [`${quoted} Title: “Mine” → ${quoted}`]);
        assert.deepEqual(lines('cell-plot', { ...plot, title: word }, plot), [`“Mine” Title: ${quoted} → “Mine”`]);
        assert.deepEqual(lines('cell-plot', plot, { ...plot, color: column(word) }), [`“Mine” Color by: “A” → ${quoted}`]);
        assert.deepEqual(lines('cell-plot', plot, { ...plot, color: { ...plot.color, hiddenLevels: [`c:${word}`] } }), [`“Mine” Color by, now hidden: ${quoted}`]);
        assert.deepEqual(lines('cell-plot', plot, { ...plot, xaxisTitle: word }).map((line) => ([quoted, `“"${word}"”`].some((text) => line.endsWith(`: ${text}`)) ? quoted : line)), [quoted]);
        assert.deepEqual(lines('cell-grouping', { partitionings: [{ source: column('A') }], separator: '|' }, { partitionings: [{ source: column('A') }], separator: word }).map((line) => (line.endsWith(quoted) ? quoted : line)), [quoted]);
        assert.deepEqual(lines('cell-plot', plot, { ...plot, constants: { focusedGene: word } }).map((line) => (line.endsWith(`none → ${quoted}`) ? quoted : line)), [quoted], 'the focused gene');
    }
    // and what is ours has none
    for (const [type, from, to, line] of [
        ['cell-plot', plot, { ...plot, hideOutliers: true }, 'Hide outliers: off → on'], ['cell-plot', plot, { ...plot, color: { type: 'none', key: '', column: '' } }, 'Color by: “A” → none'],
        ['cell-plot', { ...plot, pointSize: 3, autoPointSize: false }, { ...plot, pointSize: 9, autoPointSize: false }, 'Point size: 3 → 9'], ['cell-plot', plot, { ...plot, colorScale: 'Viridis' }, 'Color map: default → “Viridis”'],
        ['cell-gene', { valueRef: 1 }, { valueRef: 1, valueRefOff: true }, 'Reference value: 1 → off'],
    ]) assert.deepEqual(lines(type, from, to), [`“Mine” ${line}`]);
});

test('a limit or a count that is empty is told as automatic, in every panel: each the schema calls so, and no other', () => {
    const schema = JSON.parse(readFileSync(new URL('../../../static/js/panels/panel-schema.json', import.meta.url), 'utf8')), says = new Map();
    const walk = (node, name) => {
        if (!node || typeof node !== 'object') return;
        const own = node.kind && typeof node.key === 'string' ? node.key.split('.').at(-1) : name;
        if (node.kind === 'number' || (node.kind === 'list' && node.items?.kind === 'number')) says.set(own, [...(says.get(own) || []), node.doc || '']);
        for (const [k, v] of Object.entries(node)) if (k !== 'items' || node.kind !== 'list' || node.items.kind !== 'number') walk(v, k);
    };
    walk(schema, '');
    const automatic = /automatic(?!ally)|absent is the data's/;
    assert.deepEqual([...says].filter(([, docs]) => docs.some((doc) => automatic.test(doc))).map(([name]) => name).sort(), [...AUTOMATIC_IF_EMPTY].sort());
    for (const name of AUTOMATIC_IF_EMPTY) assert.ok(says.get(name).every((doc) => automatic.test(doc)), `${name} means one thing: ${says.get(name).join(' | ')}`);

    const cluster = { type: 'obs', key: 'cluster', column: '' }, age = { type: 'obs', key: 'age', column: '' }, bins = (range) => ({ x: { source: age, binning: { method: 'equal_width', bins: 10, ...(range ? { range } : {}) } } });
    for (const [type, from, to, line] of [
        ['cell-plot', {}, { colorMin: 5, colorMax: 30 }, 'Color range: automatic → 5 to 30'], ['cell-plot', { colorMin: 5, colorMax: 30 }, { colorMin: 5 }, 'Color range: 5 to 30 → 5 to automatic'],
        ['gene-plot', { colorMax: 3 }, {}, 'Color range: automatic to 3 → automatic'], ['cell-plot', { tickCount: 5, styleDefault: false }, { tickCount: null, styleDefault: false }, 'Tick count: 5 → automatic'],
        ['cell-gene', {}, { limits: [null, 5] }, 'Color limits: automatic → automatic, 5'], ['cell-gene', { limits: [1, 5] }, {}, 'Color limits: 1, 5 → automatic'],
        ['cell-gene', { center: 1 }, {}, 'Color center: 1 → automatic'], ['cell-count', { x: { source: cluster } }, { x: { source: cluster }, color: { min: 1 } }, 'Colors · min: automatic → 1'],
        ['cell-count', bins(), bins([0, null]), 'X · binning · range: automatic → 0, automatic'],
    ]) {
        const id = `${type}-1`, at = (config) => ({ view: view({ [id]: { title: 'Mine', ...config } }) });
        const lines = diffViews(at(from), { ...at(to), origin: 'proposal' }).panels[0].changes.map((c) => `${c.label}: ${c.old} → ${c.new}`);
        assert.ok(lines.includes(line), `${line}, not ${lines.join(' | ')}`);
    }
});
