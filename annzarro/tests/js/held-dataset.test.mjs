import test from 'node:test';
import assert from 'node:assert/strict';
import { stillShown } from '../../../static/js/utils/held-dataset.js';

test('an answer to what was asked of every cell is an answer to the page while the names are the same', () => {
    assert.ok(stillShown('n1.', 'n1.a'));
    assert.ok(stillShown('n1.a', 'n1.a'));
    assert.ok(!stillShown('n2.', 'n1.a'));
    assert.ok(!stillShown('n1.b', 'n1.a'));
});
