/**
 * A saved table filter finds its column by the column's key, not by a title two columns share (utils/search-builder.js).
 *
 * Run:  node --test annzarro/tests/js/filter-column-key.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

// SearchBuilder's way from a saved condition to a column (Criteria.rebuild and _populateValue, 1.4.2): the first option of
// the saved title or key, held as the option's .val(), a TEXT, then the last column of that title, as a number
function criteriaOver(columns) {
    function Criteria() { this.s = { data: undefined, origData: undefined, dataIdx: -1, dt: { settings: () => [{ aoColumns: columns }] } }; }
    Criteria.prototype.rebuild = function (t) {
        const at = columns.findIndex((c) => c.sTitle === t.data || (t.origData && c.data === t.origData));
        if (t.data === undefined || at < 0) return;
        Object.assign(this.s, { data: t.data, origData: t.origData, dataIdx: String(at) });
        this.during = JSON.stringify(this.s.data);
        columns.forEach((c, i) => { if (c.sTitle === t.data) this.s.dataIdx = i; });
    };
    return Criteria;
}

test('a saved condition finds its column by key, also where two columns have one title', async () => {
    const { installRebuildByKey } = await import('../../../static/js/utils/search-builder.js');
    const columns = [{ sTitle: 'Cell ID', data: '_index' }, { sTitle: 'Cell ID', data: 'obs_Cell_ID_main' },
        { sTitle: 'T cells', data: 'score_sig-1_mean' }, { sTitle: 'T cells', data: 'score_sig-2_mean' },
        { sTitle: 'orig.ident', data: 'obs_orig\u241e2e\u241eident_main' }];
    const Criteria = criteriaOver(columns);
    installRebuildByKey(Criteria);
    const once = Criteria.prototype.rebuild;
    installRebuildByKey(Criteria);
    assert.equal(Criteria.prototype.rebuild, once, 'put in place once');
    const open = (saved) => { const c = new Criteria(); c.rebuild(saved); return c; };
    for (const [i, { sTitle, data }] of columns.entries()) {
        const c = open({ data: sTitle, origData: data });
        assert.ok(c.s.dataIdx === i, `${data} is column ${i}, a number: ${JSON.stringify(c.s.dataIdx)}`);   // _populateData compares with ===
        assert.equal(c.s.data, sTitle, 'it keeps the title it was saved with, as plain text');
        assert.equal(c.during, JSON.stringify(sTitle), 'and reads as that title while it is built');
    }
    assert.equal(open({ data: 'old name', origData: 'score_sig-2_mean' }).s.dataIdx, 3, 'renamed since it was saved');
    assert.equal(open({ data: 'orig.ident', origData: 'obs_orig.ident_main' }).s.dataIdx, 4, 'a key of an older release: by title');
    assert.equal(open({ data: 'orig.ident' }).s.dataIdx, 4, 'no key: by title');
    assert.equal(open({ data: 'gone', origData: 'obs_gone_main' }).s.dataIdx, -1, 'no such column');
});
