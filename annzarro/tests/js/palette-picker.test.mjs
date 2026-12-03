/**
 * The palette picker's pure parts (static/js/ui/palette-picker.js): the hard-edged gradient of a strip. The strip's length (5 px a
 * color) is CSS now (static/css/strip-picker.css), read from the page in test_palette_picker.py. The listbox is checked in the browser (test_palette_picker.py).
 *
 * Run:  node --test annzarro/tests/js/palette-picker.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { blocksGradient, smoothGradient, sampledColours } = await import('../../../static/js/ui/palette-picker.js');

test('a strip is one gradient with doubled stops: hard edges, equal slices', () => {
    assert.equal(blocksGradient(['#111111', '#222222']), 'linear-gradient(to right, #111111 0%, #111111 50%, #222222 50%, #222222 100%)');
    assert.equal(blocksGradient([]), '');
    const four = blocksGradient(['#000000', '#111111', '#222222', '#333333']);
    assert.equal(four.match(/#222222/g).length, 2);
    assert.ok(four.includes('#222222 50%, #222222 75%'));
});

test('a continuous map and Evenly spaced hues are drawn through the 17 colours the plot samples them into', async () => {
    const { generateDiscreteColors } = await import('../../../static/js/panels/plot-utilities/colors.js');
    for (const name of ['viridis', 'BrBG', 'Spectral', 'plasma', 'hue']) {
        const colours = sampledColours(name);
        assert.equal(colours.length, 17, name);
        assert.ok(new Set(colours).size > 8, `${name} changes along its length`);
        assert.deepEqual(colours, generateDiscreteColors(17, name));
    }
    assert.equal(sampledColours('not-a-palette'), null, 'a name that throws and has no stops of its own has no colours');
    // a map the plot cannot sample but the app draws by its own stops keeps its strip: those stops
    const { scaleStops } = await import('../../../static/js/utils/color-scales.js');
    const { generateDiscreteColors: sample } = await import('../../../static/js/panels/plot-utilities/colors.js');
    const own = ['Inferno', 'Magma', 'Plasma'].filter((n) => { try { sample(17, n); return false; } catch { return true; } });
    for (const name of own) assert.deepEqual(sampledColours(name), scaleStops(name).map(([, c]) => c), name);
    assert.equal(sampledColours('chroma:OrRd'), null, 'without Chroma.js loaded (Node) a Chroma palette cannot be sampled; the page has it');
    assert.equal(smoothGradient(['#000000', '#ffffff']), 'linear-gradient(to right, #000000, #ffffff)');
    assert.equal(smoothGradient([]), '');
});

test('every entry a Cell Plot palette menu can list has blocks or stops', async () => {
    const { listAvailableColormaps, discreteColours } = await import('../../../static/js/panels/plot-utilities/colors.js');
    const { paletteStrip, paletteOptions } = await import('../../../static/js/utils/palettes.js');
    const lists = listAvailableColormaps();
    for (const first of ['dataset', 'grouping', 'default']) {
        const entries = paletteOptions({ first, firstValue: 'uns', hue: true, discrete: lists['Discrete Palettes'], continuous: lists['Continuous Palettes'], chroma: lists['Chroma Palettes'] });
        const colours = ['#112233', '#445566'];
        for (const e of entries) {
            const s = paletteStrip(e, { colours, stock: discreteColours, sample: sampledColours });
            assert.ok(s.blocks.length || s.stops.length, `${first}: ${e.value} has no strip`);
        }
    }
});
