/**
 * The parts the one-thumb sliders of the Values pop-over need from ui/range-slider.js (design 0.9.1): `emptyText`, the words of a thumb
 * with no value to show ("No line"), and `disable(on)`, a line whose scale does not apply now.
 *
 * Run:  node --test annzarro/tests/js/range-slider-parts.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, removeEventListener() {} };
class Fake {
    constructor(tag, attrs = {}) {
        this.tag = tag; this.attrs = { ...attrs }; this.children = []; this.listeners = {}; this.disabled = false; this.value = '0'; this.hidden = false; this.textContent = '';
        const cls = new Set(String(attrs.class || '').split(' ').filter(Boolean));
        this.classList = { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (c) => cls.has(c), toggle: (c, on) => { if (on === undefined ? !cls.has(c) : on) cls.add(c); else cls.delete(c); } };
        this.style = { setProperty: (k, v) => { this.style[k] = v; } };
        if (attrs.on) for (const [e, f] of Object.entries(attrs.on)) this.addEventListener(e, f);
    }
    addEventListener(e, f) { (this.listeners[e] ||= []).push(f); }
    setAttribute(k, v) { this.attrs[k] = v; }
    closest() { return null; }
}
const el = (tag, attrs = {}, ...kids) => { const n = new Fake(tag, attrs); n.children = kids.flat(); return n; };
const { createRangeSlider } = await import('../../../static/js/ui/range-slider.js');
const { logScale } = await import('../../../static/js/utils/slider-scales.js');

const make = (extra = {}) => createRangeSlider({ el, thumbs: [{ key: 'ref', label: 'Reference line', side: 'low' }], ...extra });
const bubbleOf = (s) => s.line.children.find((c) => c.tag === 'output');

test('emptyText is what a thumb that is not set says, wherever it stands; without it the automatic words stay', () => {
    const s = make({ emptyText: 'No line' });
    const scale = logScale(1, 100);
    s.set({ scales: [scale], values: [null], auto: [null] });
    assert.equal(s.inputs[0].attrs['aria-valuetext'], 'No line');
    assert.equal(bubbleOf(s).textContent, 'No line');
    s.set({ scales: [scale], values: [null], auto: [5] });
    assert.equal(s.inputs[0].attrs['aria-valuetext'], 'No line', 'also where it stands at an automatic position');
    assert.equal(bubbleOf(s).textContent, 'No line');
    s.set({ scales: [scale], values: [10], auto: [null] });
    assert.equal(s.inputs[0].attrs['aria-valuetext'], bubbleOf(s).textContent);
    const plain = make();
    plain.set({ scales: [scale], values: [null], auto: [null] });
    assert.equal(plain.inputs[0].attrs['aria-valuetext'], 'automatic');
    plain.set({ scales: [scale], values: [null], auto: [5] });
    assert.match(plain.inputs[0].attrs['aria-valuetext'], /^automatic, /);
});

test('disable(on) disables the native inputs and greys the line, and enable brings them back (also over a repaint)', () => {
    const s = make();
    const scale = logScale(1, 100);
    s.set({ scales: [scale], values: [10] });
    assert.equal(s.inputs[0].disabled, false);
    s.disable(true);
    assert.equal(s.inputs[0].disabled, true);
    assert.equal(s.line.classList.contains('az-rs--disabled'), true);
    s.set({ scales: [scale], values: [20] });
    assert.equal(s.inputs[0].disabled, true, 'a repaint does not undo it');
    s.disable(false);
    assert.equal(s.inputs[0].disabled, false);
    assert.equal(s.line.classList.contains('az-rs--disabled'), false);
});
