// The word that confirms an action on its button (static/js/utils/button-state.js).
// Run: `node --test annzarro/tests/js/button-state.test.mjs`.
import assert from 'node:assert/strict';
import test from 'node:test';
import { flashLabel } from '../../../static/js/utils/button-state.js';

const later = (ms) => new Promise((done) => setTimeout(done, ms));

/** A button with one text node, in lines of 12 letters; as large as its words, or as its least size where that is more. */
function button(words) {
    const one = {
        firstChild: { data: words }, style: { minWidth: '', minHeight: '' },
        getBoundingClientRect: () => {
            const { length } = one.firstChild.data;
            return { width: Math.max(Math.min(length, 12) * 10, parseFloat(one.style.minWidth) || 0), height: Math.max(Math.ceil(length / 12) * 20, parseFloat(one.style.minHeight) || 0) };
        },
        get childNodes() { return [one.firstChild]; }, replaceChildren: (node) => { one.firstChild = node; },
        set textContent(data) { one.firstChild = { data }; }, get textContent() { return one.firstChild.data; },
    };
    return one;
}
const size = (b) => b.getBoundingClientRect();

test('said twice, the button has its own words again after the second, and not before', async () => {
    const b = button('Copy at size on screen');
    flashLabel(b, 'Copied', 40);
    await later(20);
    flashLabel(b, 'Copied', 60);
    await later(35);
    assert.equal(b.textContent, 'Copied', 'the end of the first is not the end of the second');
    await later(60);
    assert.equal(b.textContent, 'Copy at size on screen');
    assert.deepEqual(b.style, { minWidth: '', minHeight: '' });
});

test('it is no smaller while something else stands on it', async () => {
    const b = button('Copy at size on screen'), before = size(b);
    flashLabel(b, 'Copied', 20);
    assert.deepEqual(size(b), before);
    await later(40);
    assert.deepEqual(size(b), before);
});

test('its text is written over and not replaced', async () => {
    const b = button('Copy at size on screen'), text = b.firstChild;
    flashLabel(b, 'Copied', 20);
    assert.equal(b.firstChild, text);
    await later(40);
    assert.equal(b.firstChild, text);
});

test('no button is no error', () => {
    flashLabel(null, 'Copied');
});
