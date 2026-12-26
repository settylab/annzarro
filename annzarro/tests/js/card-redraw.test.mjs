/**
 * A list of cards is not drawn anew under an open ⋯ menu (ui/entity-card.js, createCardRedraw).
 *
 * Run:  node --test annzarro/tests/js/card-redraw.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { createCardRedraw } = await import('../../../static/js/ui/entity-card.js');
const turn = () => new Promise((resolve) => setTimeout(resolve, 0));

/** Two cards, `a` and `b`; `open` is the card whose menu is open. */
function rig() {
    const at = { open: null, menus: [['a', ['stop', 'remove']], ['b', ['stop', 'remove']]], draws: 0, ended: [] };
    const cards = [0, 1].map((i) => ({ menuOpen: () => at.open === i, destroy: () => { at.ended.push(i); } }));
    const redraw = createCardRedraw({ cards: () => cards, menus: () => at.menus, draw: () => { at.draws++; } });
    redraw.paint();
    return { at, redraw };
}

test('with no menu open every paint draws', () => {
    const { at, redraw } = rig();
    assert.equal(redraw.paint(), true);
    assert.equal(at.draws, 2);
});

test('under an open menu the paints wait, and one draw comes after it has closed', async () => {
    const { at, redraw } = rig();
    at.open = 0;
    assert.equal(redraw.paint(), false);
    assert.equal(redraw.paint(), false);
    assert.equal(at.draws, 1);
    at.open = null;
    redraw.menuClosed();
    assert.equal(at.draws, 1, 'the click that closed it ends first');
    await turn();
    assert.equal(at.draws, 2);
    redraw.menuClosed();
    await turn();
    assert.equal(at.draws, 2, 'nothing waited');
});

test('what another card offers may change under an open menu', () => {
    const { at, redraw } = rig();
    at.open = 0;
    at.menus = [['a', ['stop', 'remove']], ['b', ['remove']]];
    assert.equal(redraw.paint(), false);
});

for (const [what, menus] of [['offers something else', [['a', ['remove']], ['b', ['stop', 'remove']]]], ['has gone', [['b', ['stop', 'remove']]]],
    ['has moved', [['b', ['stop', 'remove']], ['a', ['stop', 'remove']]]]]) {
    test(`a card with an open menu that ${what} is drawn at once`, () => {
        const { at, redraw } = rig();
        at.open = 0;
        at.menus = menus;
        assert.equal(redraw.paint(), true);
        assert.equal(at.draws, 2);
    });
}

test('a list that ends draws no more, and its cards end with it', async () => {
    const { at, redraw } = rig();
    at.open = 0;
    redraw.paint();
    redraw.destroy();
    redraw.menuClosed();
    await turn();
    assert.equal(at.draws, 1);
    assert.deepEqual(at.ended, [0, 1]);
});
