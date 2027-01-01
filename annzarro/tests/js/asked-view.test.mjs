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
    asked.note('a', VIEW);
    asked.note();
    assert.equal(asked.over(NONE, 'a'), null, 'forgotten');
});

test('a view that names no cells gets those on screen, in a copy; one that says every cell, or has no panels, stays as it is', async () => {
    globalThis.document ??= { addEventListener() {}, dispatchEvent: () => true };
    const { DataManager } = await import('../../../static/js/data-manager.js'), { withCellsShown } = await import('../../../static/js/app/asked-view.js');
    const own = DataManager.getSubsetForView, bare = { layout: VIEW.layout };
    try {
        DataManager.getSubsetForView = () => ({ n: 50 });
        assert.deepEqual(withCellsShown(bare), { ...bare, subset: { n: 50 } });
        assert.equal('subset' in bare, false, 'the view itself is not touched');
        for (const view of [VIEW, { ...bare, subset: null }, NONE, null]) assert.equal(withCellsShown(view), view);
        DataManager.getSubsetForView = () => null;
        assert.deepEqual(withCellsShown(bare), { ...bare, subset: null }, 'every cell of a dataset that opens on a part of them');
        DataManager.getSubsetForView = () => undefined;
        assert.equal(withCellsShown(bare), bare, 'every cell of a small one: none are named');
    } finally { DataManager.getSubsetForView = own; }
});
