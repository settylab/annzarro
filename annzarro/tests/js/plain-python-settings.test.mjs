/**
 * The short matplotlib file of a Cell Plot or a Gene Plot (utils/plain-python.js): every setting the plot can hold is drawn, refused, a matter of
 * looks or of no effect on a figure. A new setting fails here until somebody has said which.
 *
 * Run:  node --test annzarro/tests/js/plain-python-settings.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { quiet, descriptors } from './panel-schema-lib.mjs';

const { SETTINGS, focusRing } = await quiet('utils/plain-python.js');
const { fieldsOf } = await quiet('panels/plot-utilities/options-schema.js');
const PLOTS = ['cell-plot', 'gene-plot'];
const listed = Object.values(SETTINGS).flat();
const all = await descriptors();
const held = (plot) => new Set([...Object.keys(all[plot].keys), ...fieldsOf(plot).map((f) => f.id)]);

test('every setting of a Cell Plot and of a Gene Plot is in exactly one of the four lists', () => {
    for (const plot of PLOTS) {
        const unknown = [...held(plot)].filter((key) => !listed.includes(key));
        assert.deepEqual(unknown, [], `${plot}: say in utils/plain-python.js SETTINGS what the file does with these`);
    }
    assert.equal(listed.length, new Set(listed).size, 'a setting stands in two lists');
});

test('the lists name no setting that is not one', () => {
    assert.deepEqual(listed.filter((key) => !PLOTS.some((plot) => held(plot).has(key))), []);
});

test('the ring is known by its mark: a group may carry its name', () => {
    const ring = { name: 'Focused cell', meta: 'az-focus', x: [1] };
    const group = { name: 'Focused cell', x: [1, 2] };
    assert.equal(focusRing({ data: [group] }), null);
    assert.equal(focusRing({ data: [group, ring] }), ring);
    const outside = { name: 'Focused cell', meta: 'focused-ring', x: [1] };
    assert.equal(focusRing({ data: [group, outside] }), outside);
});
