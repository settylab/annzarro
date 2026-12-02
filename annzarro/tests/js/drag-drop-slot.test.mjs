/**
 * Where a drop lands, the half that needs no order: `dropSlot` over every y of the list, in every state the drag tests walk
 * (drag-placement-fix-082.md 5.1). The row under the pointer is the row the dragged one ends at, and only the dragged row's own
 * height does nothing. That every (from, to) move then lands exactly is drag-moves.test.mjs; that every row is reachable by some y is
 * asserted here, so the two together are "a drop lands on the row under the pointer in every state". Its own suite, so the sweep has
 * the whole 120 s of test_js_suites.py.
 *
 * Run:  node --test annzarro/tests/js/drag-drop-slot.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const DM = await import('./helpers/drag-model.mjs');

test('a drop slot is the row under the pointer, at every y, in every state', () => {
    let states = 0, samples = 0, pairs = 0;
    for (const s of DM.states()) {
        states++;
        const count = s.names.length;
        for (let from = 0; from < count; from++) {
            const reached = new Set();
            for (let y = 0; y < count * DM.ROW; y += 7) {
                const slot = DM.dropSlot({ y, rowHeight: DM.ROW, count, from });
                samples++;
                if (!slot) { assert.equal(Math.floor(y / DM.ROW), from, `y ${y} does nothing only on the dragged row`); continue; }
                assert.equal(slot.to, Math.floor(y / DM.ROW), `rows ${count}, row ${from}, y ${y}: the row under the pointer`);
                assert.equal(slot.line, slot.to < from ? slot.to : slot.to + 1, 'the line is the edge the row ends against');
                reached.add(slot.to);
            }
            // every other row is the target of some y, so drag-moves.test.mjs's every (from, to) is every drop
            for (let to = 0; to < count; to++) if (to !== from) { assert.ok(reached.has(to), `rows ${count}: ${from} to ${to} is reachable`); pairs++; }
        }
    }
    assert.ok(states > 100000 && samples > 1000000 && pairs > 500000, `${states} states, ${samples} y samples, ${pairs} (from, to) pairs`);
});
