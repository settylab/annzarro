/** What an entry of the history names while its view still opens (app/asked-view.js). */
import test from 'node:test';
import assert from 'node:assert/strict';

const VIEW = { layout: { panelConfigs: { p: { pointSize: 9 } } }, store: { path: 'a' }, subset: { max_cells: 5 } }, NONE = { layout: { panelConfigs: {} } };

test('the view asked for is given only for the entry on screen, on its dataset, and while the page has no panels', async () => {
    const { createAskedView } = await import('../../../static/js/app/asked-view.js');
    let at = 4;
    const asked = createAskedView(() => at);
    assert.equal(asked.over(NONE, 'a'), null, 'nothing asked for yet');
    asked.note('a', VIEW);
    assert.equal(asked.over(NONE, 'a').view, VIEW);
    assert.equal(asked.over(null, 'a').at, 4);
    assert.equal(asked.over(VIEW, 'a'), null, 'the panels on screen say what the view is');
    assert.equal(asked.over(NONE, 'b'), null, 'another dataset');
    at = 3;
    assert.equal(asked.over(NONE, 'a'), null, 'another entry is on screen');
    at = 4;
    asked.note('a', NONE);
    assert.equal(asked.over(NONE, 'a'), null, 'a view without panels has nothing to give');
    asked.note('a', VIEW, 'p1');
    assert.equal(asked.over(NONE, 'a', 'p1').view, VIEW, "a choice in a preview is the preview's");
    assert.equal(asked.over(NONE, 'a'), null, "an undecided proposal's view is never given for one of the user's own");
    asked.note();
    assert.equal(asked.over(NONE, 'a', 'p1'), null, 'forgotten');
});
