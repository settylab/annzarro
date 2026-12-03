/**
 * takeAt (utils/take-at.js): the values at some indices, in the kind of array the source is.
 *
 * Run:  node --test annzarro/tests/js/take-at.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { takeAt } = await import('../../../static/js/utils/take-at.js');

test('a typed source gives the same typed kind, holding the values at the indices in the order given', () => {
    for (const make of [Float32Array, Float64Array, Int32Array, Uint8Array]) {
        const out = takeAt(make.from([10, 11, 12, 13, 14]), [4, 0, 2, 2]);
        assert.ok(out instanceof make, make.name);
        assert.deepEqual([...out], [14, 10, 12, 12]);
    }
});

test('a plain source of numbers gives a Float64Array, NaN included', () => {
    const out = takeAt([1.5, NaN, 3, 4], [3, 1, 0]);
    assert.ok(out instanceof Float64Array);
    assert.equal(out[0], 4); assert.ok(Number.isNaN(out[1])); assert.equal(out[2], 1.5);
});

test('a plain source with anything else among the values taken stays plain, with its values as they were (null is not 0)', () => {
    const gap = takeAt([1, null, 3], [0, 1, 2]);
    assert.ok(Array.isArray(gap));
    assert.deepEqual(gap, [1, null, 3]);
    assert.deepEqual(takeAt(['a', 'b', 'c'], [2, 0]), ['c', 'a']);
    assert.deepEqual(takeAt([1, undefined, 3], [1]), [undefined]);
    // only the values taken decide: a null that is not taken does not make the result plain
    assert.ok(takeAt([1, null, 3], [0, 2]) instanceof Float64Array);
    assert.ok(Array.isArray(takeAt([1, true], [0, 1])));
});

test('NaN survives in a float array, an index list may be typed, and no index gives an empty array of the kind', () => {
    const out = takeAt(Float64Array.from([NaN, 2, 3]), Uint32Array.from([0, 2]));
    assert.ok(Number.isNaN(out[0]) && out[1] === 3);
    assert.equal(takeAt(Float32Array.from([1, 2]), []).length, 0);
    assert.ok(takeAt(Float32Array.from([1, 2]), []) instanceof Float32Array);
});

test('a source that is not numeric typed storage (BigInt64Array) is read as a plain array', () => {
    const big = takeAt(BigInt64Array.from([1n, 2n]), [1]);
    assert.ok(Array.isArray(big) && big[0] === 2n);
});

test('isList: a plain or a typed array is a list, a DataView, a string and null are not', async () => {
    const { isList } = await import('../../../static/js/utils/take-at.js');
    assert.ok(isList([]) && isList(new Float32Array(1)) && isList(new Uint32Array(0)));
    assert.ok(!isList(new DataView(new ArrayBuffer(1))) && !isList('ab') && !isList(null) && !isList(undefined) && !isList({ length: 1 }));
});
