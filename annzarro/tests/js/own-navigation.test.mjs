// The page's own writes of its address, and a link opened in the tab that it was not told of yet (utils/own-navigation.js).
import test from 'node:test';
import assert from 'node:assert/strict';

const tab = { href: 'http://x/#a', state: null };
globalThis.location = { get href() { return tab.href; } };
globalThis.history = { get state() { return tab.state; } };
const told = [];
globalThis.addEventListener = (type, listener) => { if (type === 'hashchange') told.push(listener); };
const { ownNavigation, isOwnNavigation, addressUnseen, hasWritten } = await import('../../../static/js/utils/own-navigation.js');
const write = (href) => ownNavigation(() => { assert.ok(isOwnNavigation()); tab.href = href; tab.state = { azPage: 'p' }; return href; });

test('an entry is counted as one after the page\'s own only once the page has written one', () => {
    assert.throws(() => ownNavigation(() => { throw new Error('a frame without the right'); }));
    assert.ok(!hasWritten());
    ownNavigation(() => {});
    assert.ok(hasWritten());
});

test('the page writes its address, one write after the other', () => {
    assert.equal(write('http://x/#b'), 'http://x/#b');
    assert.equal(write('http://x/#c'), 'http://x/#c');
    assert.ok(!isOwnNavigation());
});

test('over a link it was not told of yet it writes nothing, and goes on once it was told', () => {
    Object.assign(tab, { href: 'http://x/#link', state: null });
    assert.equal(write('http://x/#d'), undefined);
    assert.equal(tab.href, 'http://x/#link');
    assert.ok(addressUnseen(), 'the caller can ask, and keeps its change for later');
    told.forEach((listener) => listener());
    assert.ok(!addressUnseen());
    assert.equal(write('http://x/#d'), 'http://x/#d');
});

test('a step to an entry the page wrote is no link', () => {
    Object.assign(tab, { href: 'http://x/#b', state: { azPage: 'p' } });
    assert.equal(write('http://x/#e'), 'http://x/#e');
});

test('a write that fails leaves the page able to write', () => {
    assert.throws(() => ownNavigation(() => { throw new Error('a sandboxed frame'); }));
    assert.ok(!isOwnNavigation());
    assert.equal(write('http://x/#f'), 'http://x/#f');
});
