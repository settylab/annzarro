/**
 * "Use this order in the grouping" (category-order UX 4.3, 6.3): the button's content from what the plot shows against the
 * grouping's order, and the size a long list adds to a link.
 * Run:  node --test annzarro/tests/js/order-push.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { orderPush, groupingValueOf } = await import('../../../static/js/ui/order-section.js');
const { linkKb, LIST_NOTICE_KEYS } = await import('../../../static/js/utils/link-size.js');

const run = () => {};

test('enabled only while the plot\'s order differs, with the rule it replaces named', () => {
    const on = orderPush({ title: 'Cell types', status: { state: 'size', reverse: false }, differs: true, run });
    assert.equal(on.enabled, true);
    assert.equal(on.text, 'Use this order in the grouping');
    assert.equal(on.help, 'Saves the order shown now as the manual order of Cell types. It replaces "by cells" and does not follow later changes of this plot.');
    const off = orderPush({ title: 'Cell types', status: { state: 'size' }, differs: false, run });
    assert.equal(off.enabled, false);
    assert.equal(off.help, "This plot already shows the grouping's order.");
});

test('with no rule to replace the middle sentence is left out; a list is replaced and said so', () => {
    const none = orderPush({ title: 'T', status: { state: 'default' }, differs: true, run });
    assert.equal(none.help, 'Saves the order shown now as the manual order of T. It does not follow later changes of this plot.');
    assert.equal(orderPush({ title: 'T', status: null, differs: true, run }).help, none.help);
    assert.match(orderPush({ title: 'T', status: { state: 'manual', moved: 2 }, differs: true, run }).help, /It replaces "manual order \u00B7 2 moved"/);
    assert.match(orderPush({ title: 'T', status: { state: 'name', reverse: true }, differs: true, run }).help, /It replaces "by name, Z to A"/);
});

test('the grouping line repeats the Order button\'s words', () => {
    const words = (status) => groupingValueOf(status);
    assert.equal(words({ state: 'default' }), 'default order');
    assert.equal(words({ state: 'size', reverse: true }), 'by cells, fewest first');
    assert.equal(words({ state: 'manual', moved: 1 }), 'manual order \u00B7 1 moved');
    assert.equal(words({ state: 'partial' }), 'default order', 'a state of an earlier build reads as the default');
    assert.equal(words(null), 'default order');
});

test('the size of a long list is measured, at least 1 kB, and the notice starts above 500 keys', async () => {
    const keys = Array.from({ length: 2000 }, (_, i) => [`c:Group number ${i}`]);
    const kb = await linkKb(keys);
    assert.ok(Number.isInteger(kb) && kb >= 1 && kb < 60, String(kb));
    assert.equal(await linkKb([['c:a']]), 1);
    assert.equal(LIST_NOTICE_KEYS, 500);
});
