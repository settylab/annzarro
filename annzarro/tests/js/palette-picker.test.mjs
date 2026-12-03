/**
 * The palette picker's pure parts (static/js/ui/palette-picker.js): the hard-edged gradient of a strip. The strip's length (5 px a
 * color) is CSS now (static/css/strip-picker.css), read from the page in test_palette_picker.py. The listbox is checked in the browser (test_palette_picker.py).
 *
 * Run:  node --test annzarro/tests/js/palette-picker.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { blocksGradient } = await import('../../../static/js/ui/palette-picker.js');

test('a strip is one gradient with doubled stops: hard edges, equal slices', () => {
    assert.equal(blocksGradient(['#111111', '#222222']), 'linear-gradient(to right, #111111 0%, #111111 50%, #222222 50%, #222222 100%)');
    assert.equal(blocksGradient([]), '');
    const four = blocksGradient(['#000000', '#111111', '#222222', '#333333']);
    assert.equal(four.match(/#222222/g).length, 2);
    assert.ok(four.includes('#222222 50%, #222222 75%'));
});
