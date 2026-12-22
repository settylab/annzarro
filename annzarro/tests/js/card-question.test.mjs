// A card holds one question: a second press, or another question, takes the place of the one that is open, which counts as cancelled.
import test from 'node:test';
import assert from 'node:assert/strict';
import { install } from './agents-minidom.mjs';

const document = install();
const { askInCard } = await import('../../../static/js/ui/card-dialog.js');

const questions = (card) => card.querySelectorAll('.session-card-ask');
const press = (card, word) => questions(card)[0].querySelectorAll('button').find((b) => b.textContent === word).click();

test('the same question asked twice stands once, and only its answer counts', async () => {
    const card = document.createElement('div');
    const first = askInCard(card, 'Revoke?', 'Revoke');
    const second = askInCard(card, 'Revoke?', 'Revoke');
    assert.equal(questions(card).length, 1);
    press(card, 'Revoke');
    assert.deepEqual(await Promise.all([first, second]), [false, true]);
    assert.equal(questions(card).length, 0);
});

test('another question takes the place of the open one', async () => {
    const card = document.createElement('div');
    const level = askInCard(card, 'Let it change this view?', 'Let it');
    const revoke = askInCard(card, 'Revoke?', 'Revoke');
    assert.equal(questions(card).length, 1);
    assert.match(questions(card)[0].textContent, /^Revoke\?/);
    press(card, 'Cancel');
    assert.deepEqual(await Promise.all([level, revoke]), [false, false]);
});

test('two cards ask side by side, and a card can ask again after an answer', async () => {
    const [a, b] = [document.createElement('div'), document.createElement('div')];
    const [inA, inB] = [askInCard(a, 'A?', 'Yes'), askInCard(b, 'B?', 'Yes')];
    assert.deepEqual([questions(a).length, questions(b).length], [1, 1]);
    press(a, 'Yes');
    press(b, 'Yes');
    assert.deepEqual(await Promise.all([inA, inB]), [true, true]);
    const again = askInCard(a, 'A?', 'Yes');
    press(a, 'Yes');
    assert.equal(await again, true);
});
