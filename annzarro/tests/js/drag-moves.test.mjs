/**
 * Every move lands exactly: in every state the drag tests walk (3 and 4 rows, three rules, every anchor combination and stored order),
 * every (from, to) pair moves exactly that one row (dropSlot -> moveTarget -> moveInOrder -> applyPatch -> groupingOrder), with no
 * other row shifting (drag-placement-fix-082.md 5.1). Its own suite, so the sweep has the whole 120 s of test_js_suites.py; where the
 * drop slot of each y is is drag-drop-slot.test.mjs.
 *
 * Run:  node --test annzarro/tests/js/drag-moves.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const DM = await import('./helpers/drag-model.mjs');

test('every from/to pair moves exactly one row, in every state', () => {
    let states = 0, moves = 0;
    for (const s of DM.states()) {
        states++;
        const read = DM.orderReader(s.recipe, s.rd);
        const ord = read(s.recipe);
        const before = DM.seq(ord);
        for (let from = 0; from < before.length; from++) for (let to = 0; to < before.length; to++) {
            if (from === to) continue;
            moves++;
            const r = DM.move(s.recipe, s.rd, from, to, ord);
            assert.ok(r.recipe.partitionings === s.recipe.partitionings && r.recipe.groupOverrides === s.recipe.groupOverrides, 'a move writes the order only, so `read` is exact');
            assert.deepEqual(DM.seq(read(r.recipe)), DM.expectMove(before, from, to),
                `rows ${before} anchors ${JSON.stringify(s.anchors)} rule ${JSON.stringify(s.rule)}: ${from} to ${to}`);
        }
    }
    assert.ok(states > 100000 && moves > 500000, `${states} states, ${moves} moves`);
});
