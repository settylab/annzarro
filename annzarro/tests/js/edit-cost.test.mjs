// Whether an edit is applied at once or waits for Update (static/js/utils/edit-cost.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import { editCost } from '../../../static/js/utils/edit-cost.js';
import { limit } from '../../../static/js/utils/limits.js';

const reply = (seconds, live_max_s) => ({ estimate: { seconds, live_max_s } });

test('the slowest estimate decides, against the limit of its own reply', () => {
    assert.deepEqual(editCost([reply(1, 5), reply(4, 5)]), { atOnce: true, seconds: 4 });
    assert.deepEqual(editCost([reply(9, 5), null, reply(1, 5)]), { atOnce: false, seconds: 9 });
    assert.deepEqual(editCost([reply(5, 5)]), { atOnce: false, seconds: 5 });
});

test("without a limit in the reply the server's live_update_s counts", () => {
    const live = limit('live_update_s');
    assert.equal(editCost([reply(live - 0.5)]).atOnce, true);
    assert.equal(editCost([reply(live + 0.5)]).atOnce, false);
});

test('no answer in time waits for Update; failed estimates and nothing to ask do not', () => {
    assert.deepEqual(editCost(null), { atOnce: false, seconds: null });
    assert.deepEqual(editCost([null]), { atOnce: true, seconds: null });
    assert.deepEqual(editCost([]), { atOnce: true, seconds: null });
});
