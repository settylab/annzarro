/**
 * A pop-over opened from inside another (the method menu in a binning pop-over, aggregation-hover-082.md 3.4): the registry's
 * four rules. The page-wide rule of one open pop-over stays for everything else.
 *
 * Run:  node --test annzarro/tests/js/popover-nested.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { createRegistry } = await import('../../../static/js/ui/popover.js');

function rig() {
    const r = createRegistry();
    const closed = [];
    // as a pop-over's close does it: what it holds open first, then itself
    const make = (token) => ({ token, close: () => { r.closeChildren(token); closed.push(token); r.closed(token); } });
    return { r, closed, make };
}

test('a child opened from the open pop-over leaves it open', () => {
    const { r, closed, make } = rig();
    const parent = make(1);
    r.open(1, parent.close);
    r.openChild(1, 2, make(2).close);
    assert.deepEqual(closed, []);
    assert.equal(r.current(), 1);
    assert.equal(r.hasChildren(1), true);
});

test('closing the parent closes its child first', () => {
    const { r, closed, make } = rig();
    const parent = make(1);
    r.open(1, parent.close);
    r.openChild(1, 2, make(2).close);
    parent.close();
    assert.deepEqual(closed, [2, 1]);
    assert.equal(r.hasChildren(1), false);
});

test('an unrelated pop-over closes the whole chain', () => {
    const { r, closed, make } = rig();
    r.open(1, make(1).close);
    r.openChild(1, 2, make(2).close);
    r.open(3, make(3).close);
    assert.deepEqual(closed, [2, 1]);
    assert.equal(r.current(), 3);
});

test('a child closing on its own leaves the parent open and no children behind', () => {
    const { r, closed, make } = rig();
    r.open(1, make(1).close);
    const child = make(2);
    r.openChild(1, 2, child.close);
    child.close();
    assert.deepEqual(closed, [2]);
    assert.equal(r.current(), 1);
    assert.equal(r.hasChildren(1), false, 'Escape then goes to the parent');
});

test('a child of a pop-over that is not the open one is an ordinary open', () => {
    const { r, closed, make } = rig();
    r.open(1, make(1).close);
    r.open(5, make(5).close);
    r.openChild(1, 2, make(2).close);
    assert.deepEqual(closed, [1, 5]);
    assert.equal(r.current(), 2);
});
