/**
 * The palette picker's pure parts (static/js/ui/palette-picker.js): the hard-edged gradient of a strip and the strip's
 * length (5 px a color, or one width when STRIP_FIXED_PX is set). The listbox is checked in the browser (test_palette_picker.py).
 *
 * Run:  node --test annzarro/tests/js/palette-picker.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { blocksGradient, smoothGradient, sampledColours, stripWidth, STRIP_BLOCK_PX, STRIP_FIXED_PX, STRIP_COLUMN_PX } = await import('../../../static/js/ui/palette-picker.js');
const { paletteStrip, paletteOptions } = await import('../../../static/js/utils/palettes.js');

test('a strip is one gradient with doubled stops: hard edges, equal slices', () => {
    assert.equal(blocksGradient(['#111111', '#222222']), 'linear-gradient(to right, #111111 0%, #111111 50%, #222222 50%, #222222 100%)');
    assert.equal(blocksGradient([]), '');
    const four = blocksGradient(['#000000', '#111111', '#222222', '#333333']);
    assert.equal(four.match(/#222222/g).length, 2);
    assert.ok(four.includes('#222222 50%, #222222 75%'));
});

test('a strip is as long as its palette: 5 px a color, the default with its tail and gap, at most the 100 px column', () => {
    assert.equal(STRIP_FIXED_PX, null, 'the strip length follows the number of colors (the recommended form of design 10.5)');
    assert.equal(STRIP_BLOCK_PX, 5);
    const entries = paletteOptions({ first: 'default', firstValue: '' });
    const width = (id) => stripWidth(paletteStrip(entries.find((e) => e.value === id)));
    assert.equal(width('tol-bright'), 30);
    assert.equal(width('tol-muted'), 45);
    assert.equal(width('classic'), 100);
    assert.equal(width(''), 13 * 5 + 4 * 5 + 2);       // the default: 13 colors, a 2 px gap, the 4 generated ones
    assert.ok(width('') <= STRIP_COLUMN_PX);
});

test('a continuous map and Evenly spaced hues are drawn from the 16 colours the plot samples them into', async () => {
    for (const name of ['viridis', 'BrBG', 'Spectral', 'plasma', 'hue']) {
        const colours = sampledColours(name);
        assert.equal(colours.length, 16, name);
        assert.equal(new Set(colours).size > 8, true, `${name} changes along its length`);
    }
    assert.deepEqual(sampledColours('viridis'), (await import('../../../static/js/panels/plot-utilities/colors.js')).generateDiscreteColors(16, 'viridis'));
    assert.equal(sampledColours('not-a-palette'), null);
    assert.equal(sampledColours('chroma:OrRd'), null, 'without Chroma.js loaded (Node) a Chroma palette cannot be sampled; the page has it');
    assert.equal(smoothGradient(['#000000', '#ffffff']), 'linear-gradient(to right, #000000, #ffffff)');
    assert.equal(smoothGradient([]), '');
});
