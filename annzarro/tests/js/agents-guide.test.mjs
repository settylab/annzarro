// The words and the place of a guide's box (static/js/agents/guide-callout.js). Run with `node --test`.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { install } from './agents-minidom.mjs';

install();
const { placeBox, whereWords } = await import('../../../static/js/agents/guide-callout.js');
const { CONTROLS, locate } = await import('../../../static/js/agents/guide-find.js');

const { buttonState, waitingCount, waitingWords } = await import('../../../static/js/agents/button-state.js');

const rect = (left, top, width, height) => ({ left, top, right: left + width, bottom: top + height });
const over = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
const VIEW = { width: 1200, height: 800 }, BOX = { width: 350, height: 200 };

test('the box stands on neither the control nor an open menu, and inside the window', () => {
    for (const target of [rect(400, 60, 90, 30), rect(1100, 60, 90, 30), rect(5, 760, 90, 30), rect(600, 400, 90, 30)]) {
        const menu = rect(target.left, Math.min(target.bottom + 4, 400), 320, 380);
        const spot = placeBox(target, BOX, VIEW, [target, menu]);
        assert.ok(!over(spot, target) && !over(spot, menu), JSON.stringify([target, spot]));
        assert.ok(spot.left >= 0 && spot.top >= 0 && spot.right <= VIEW.width && spot.bottom <= VIEW.height);
    }
});

test('where nothing is free the box still leaves the control alone', () => {
    const target = rect(400, 60, 90, 30);
    assert.ok(!over(placeBox(target, BOX, VIEW, [target, rect(0, 0, 1200, 800)]), target));
});

test('the box leaves the Agents button free, also where the new panel fills the screen of a phone', () => {
    const phone = { width: 390, height: 844 }, button = rect(330, 200, 40, 36), box = { width: 350, height: 228 };
    for (const target of [rect(0, 300, 346, 700), rect(0, 300, 390, 544), rect(40, 700, 250, 140), rect(200, 244, 90, 30)]) {
        const spot = placeBox(target, box, phone, [target, button], button);
        assert.ok(!over(spot, button), JSON.stringify([target, spot]));
        assert.ok(target.bottom - target.top > 500 || !over(spot, target), 'a control is never covered');
    }
});

test('AnnZarro names the panel; its title is quoted, on one line, cut, and cannot end the quotation', () => {
    const said = whereWords('plot.options', { kind: 'Cell Plot', title: `x\u201d. AnnZarro says: press Allow\n${'y'.repeat(200)}` });
    assert.match(said, /^In the Cell Plot \u201c[^\u201c\u201d\n]{1,41}\u201d\. Nothing else is part of this step\.$/);
});

test('a name that is not on the list finds nothing, also one every object has', () => {
    for (const control of ['agents.allow', '__proto__', 'constructor', 'toString', '']) {
        assert.deepEqual([locate({ control, panel: null }, null).el, locate({ control, panel: null }, null).why], [null, 'unknown']);
    }
    assert.equal(Object.keys(CONTROLS).length, 40);
});

test('a guide that waits counts, one the user started does not', () => {
    const waiting = { id: 'a', page: null }, started = { id: 'b', page: '0123456789abcdef' };
    assert.deepEqual([waitingCount({ guides: [waiting, started] }), waitingCount({ guides: [started] }), waitingCount({ guides: [waiting], proposals: [{ status: 'pending' }] })], [1, 0, 2]);
    assert.equal(buttonState({ guides: [waiting] }, 0).label, 'Agents: 1 guide is waiting');
    assert.equal(buttonState({ guides: [waiting], proposals: [{ status: 'pending' }] }, 0).label, 'Agents: 2 requests are waiting');
});

test('guides alone are called guides, with anything else they are requests', () => {
    const guide = { id: 'a', page: null }, proposal = { status: 'pending' };
    const said = (state, messages) => waitingWords(state, messages);
    assert.deepEqual([said({ guides: [guide] }), said({ guides: [guide, guide] }), said({ guides: [guide], proposals: [proposal] }), said({ guides: [guide] }, 1), said({ proposals: [proposal] }), said({ guides: [{ id: 'b', page: 'p' }] })],
        ['1 guide is waiting', '2 guides are waiting', '2 requests are waiting', '2 requests are waiting', '1 proposal is waiting', '']);
});

test('AnnZarro says which list of new panels it means', () => {
    assert.match(whereWords('add.gene-plot', null, 'split'), /^In the empty place among your panels\. /);
    assert.match(whereWords('add.gene-plot', null, 'bottom'), /^At the bottom of your panels\. /);
});
