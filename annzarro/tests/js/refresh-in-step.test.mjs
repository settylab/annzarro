import test from 'node:test';
import assert from 'node:assert/strict';
import { stepHasItsDataset } from '../../../static/js/app/refresh-in-step.js';

/** The notices on screen, and all that were shown with their time. */
function notices() {
    const shown = new Set(), said = [];
    return { shown, said, say: (title, message, type, duration) => { said.push([title, duration]); shown.add(title); return () => shown.delete(title); } };
}

test('no step to another dataset: Refresh goes on at once and says nothing', async () => {
    const { said, say } = notices();
    assert.equal(await stepHasItsDataset({ elsewhere: () => false, say }), true);
    assert.deepEqual(said, []);
});

test('the press is answered at once, for as long as it waits; the notice is gone when the dataset is found', async () => {
    const { shown, said, say } = notices();
    let looking = true;
    const going = stepHasItsDataset({ elsewhere: () => looking, say });
    assert.deepEqual(said, [['Refresh waits', 0]]);
    looking = false;
    assert.equal(await going, true);
    assert.deepEqual([...shown], []);
    assert.equal(said.length, 1);
});

test('a look that hangs ends the wait with a word in its place, and nothing is refreshed', async () => {
    const { shown, said, say } = notices();
    assert.equal(await stepHasItsDataset({ elsewhere: () => true, say, ms: 60 }), false);
    assert.deepEqual([...shown], ['Not refreshed']);
    assert.equal(said.length, 2);
});
