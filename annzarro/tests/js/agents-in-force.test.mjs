/**
 * A line never gives a value that was not in force: a size the page works out, or a value kept under a switch that is off. It walks every setting of the schema
 * that a switch puts out of force, through the comparison the card uses and through the notice and Review of several changes.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { load, page, view, useMiniDom } from './agents-page.mjs';

useMiniDom();
const { DESCRIPTORS, switchedBy } = await load('panels/schema/index.js');
const { TOLD_TOGETHER } = await load('utils/panel-summary.js');
await load('panels/registrations.js');
const { diffViews } = await load('utils/view-diff.js');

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
