// A plot whose last change ended without its drawing (canceled, refused, failed as it was drawn) is not saved, until it shows its settings
// again; a plot of which every change was drawn always is.
// Run: `node --test annzarro/tests/js/plot-beside-its-settings.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { registerPlot, requestUpdate } from '../../../static/js/panels/plot-utilities/request-update.js';
import { drawsSources, noteSources, notShown, sourcesAsked, sourcesRead } from '../../../static/js/utils/drawn-sources.js';
import { cancelLoads, drawInTurn, endedUndrawn, notFinal } from '../../../static/js/utils/load-scope.js';

const gene = (column) => ({ type: 'layer', key: 'X', column });
const umap = (column) => ({ type: 'obsm', key: 'X_umap', column });
const OTHER = /does not show its last change/;

/** A plot drawn from `settings`, with the hooks of plot-update.js around a draw that the test can make fail. */
function drawn() {
    const settings = { x: umap('0'), y: umap('1'), z: null, color: gene('A') }, host = {}, data = {}, pending = {}, made = { fails: false, declines: false };
    const whole = () => { data.sources = sourcesRead(sourcesAsked(settings, 'a.zarr'), settings); noteSources(host, data); data.givenUp = false; endedUndrawn(host); };
    whole();
    registerPlot(host, {
        needsFull: () => false, fullLoad: () => {}, declined: () => made.declines,
        load: (role) => new Promise((done) => { pending[role] = done; }),
        write: (role) => { Object.assign(data.sources, sourcesRead(sourcesAsked(settings, 'a.zarr'), settings, [role])); return { [role]: true }; },
        draw: async () => { if (!made.fails) noteSources(host, data); },
        notShown: () => notShown(host, data, settings),
        owes: () => !!data.sources && !drawsSources(host, data.sources),
    });
    const change = async (role, source, comes) => {
        settings[role] = source;
        const done = requestUpdate(host, [role]);
        if (!comes) cancelLoads(host, true);
        pending[role]();
        await done;
    };
    return { settings, host, data, made, whole, change, ended: () => endedUndrawn(host, () => notShown(host, data, settings)) };
}

test('a color that was canceled: no file, also after another axis is drawn; the color of before or a new one that comes: a file', async () => {
    const { host, change, settings } = drawn();
    assert.equal(notFinal(host), '');
    await change('color', gene('B'), false);
    assert.match(notFinal(host), OTHER);
    await change('x', umap('2'), true);
    assert.match(notFinal(host), OTHER, 'the color is still the one of before');
    settings.color = gene('A');
    assert.equal(notFinal(host), '', 'taken back');
    await change('color', gene('B'), false);
    await change('color', gene('C'), true);
    assert.equal(notFinal(host), '');
});

test('a color refused for memory, and a drawing that failed after its values were read', async () => {
    const { host, settings, change, made } = drawn();
    made.declines = true;
    settings.color = gene('B');
    await requestUpdate(host, ['color']);
    assert.match(notFinal(host), OTHER);
    made.declines = false;
    await change('color', gene('C'), true);
    assert.equal(notFinal(host), '');
    made.fails = true;
    await change('color', gene('D'), true);
    assert.match(notFinal(host), OTHER);
});

test('a whole load that was given up (other cells, another dataset): no file, whatever the names say, until the plot is drawn whole', () => {
    const { host, data, whole, ended } = drawn();
    data.givenUp = true;
    ended();
    assert.match(notFinal(host), OTHER);
    whole();
    assert.equal(notFinal(host), '');
});

test('refused for memory: the plot says so, and so does the export, also with the settings of before; drawn once there is memory: a file', () => {
    const { host, whole, ended } = drawn();
    host.__azNoMemory = 'This plot needs more memory than is free. Show fewer cells.';
    ended();
    assert.equal(notFinal(host), host.__azNoMemory);
    host.__azNoMemory = '';
    whole();
    assert.equal(notFinal(host), '');
});

test('a plot of which no change was given up is never refused: its data are gone, or a source is half chosen', async () => {
    const { host, data, settings, change } = drawn();
    settings.color = { type: 'group', key: '', column: '' };
    await change('x', umap('2'), true);
    assert.equal(notFinal(host), '', 'half chosen, and another axis drawn');
    delete data.sources;
    assert.equal(notFinal(host), '', 'an opening that did not come');
});

test('no color and no third axis are the same in every way they are written', () => {
    const { host, settings, ended } = drawn();
    settings.z = { type: 'none' };
    ended();
    assert.equal(notFinal(host), '');
    settings.z = umap('2');
    assert.match(notFinal(host), OTHER);
});

test('two whole drawings that met, one of them a large plot: no file until one began and ended alone, whatever a load says at its end', async () => {
    const { host, whole } = drawn(), go = [], draw = (slow = true) => drawInTurn(host, slow, () => new Promise((done, fail) => { go.push({ done, fail }); }));
    const older = draw(), newer = draw();
    assert.match(notFinal(host), OTHER, 'as the second begins');
    go[1].done(); await newer;
    whole();                                   // the newer load has ended, its picture is that of the settings
    assert.match(notFinal(host), OTHER, 'the older one is still painting');
    go[0].done(); await older;
    assert.match(notFinal(host), OTHER, 'it paints last');
    const fails = draw(); go[2].fail(new Error('made up')); await assert.rejects(fails);
    assert.match(notFinal(host), OTHER, 'a drawing that failed made no picture');
    const alone = draw(false); go[3].done(); await alone;
    assert.equal(notFinal(host), '');
    const large = draw(), small = draw(false); go[5].done(); await small; go[4].done(); await large;
    assert.match(notFinal(host), OTHER, 'a part of the cells small enough for the ordinary plot, and the large one paints last');
});

test('drawings one after the other, and two of an ordinary plot, whose last step is the newer one: a file', async () => {
    const { host } = drawn(), go = [], draw = (slow) => drawInTurn(host, slow, () => new Promise((done) => { go.push(done); }));
    for (const slow of [true, true, false]) { const one = draw(slow); go.pop()(); await one; assert.equal(notFinal(host), ''); }
    const older = draw(false), newer = draw(false);
    go[0](); go[1](); await older; await newer;
    assert.equal(notFinal(host), '');
});
