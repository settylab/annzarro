// utils/dialog-close.js: a dialog asked to close while it is still fading in closes once it is shown.
import test from 'node:test';
import assert from 'node:assert/strict';

const doc = new EventTarget(), instances = new Map();
const fire = (type, target) => { const e = new Event(type); Object.defineProperty(e, 'target', { value: target }); doc.dispatchEvent(e); };

/** A Modal that behaves as Bootstrap's: show() and hide() do nothing during its transition. */
class Modal {
    constructor(el) { this.el = el; this.isShown = false; this.moving = false; instances.set(el, this); }
    static getInstance(el) { return instances.get(el) || null; }
    show() { if (this.isShown || this.moving) return; this.isShown = this.moving = true; fire('show.bs.modal', this.el); }
    hide() { if (!this.isShown || this.moving) return; this.isShown = false; fire('hide.bs.modal', this.el); }
    faded() { this.moving = false; fire('shown.bs.modal', this.el); }
}
// the module finds Bootstrap and the document as it does in the page, where Bootstrap is loaded before it
globalThis.bootstrap = { Modal };
globalThis.document = doc;
await import('../../../static/js/utils/dialog-close.js');
const setup = () => new Modal({});

test('a close asked during the fade happens when the dialog is shown', () => {
    const modal = setup();
    modal.show(); modal.hide();
    assert.equal(modal.isShown, true);
    modal.faded();
    assert.equal(modal.isShown, false);
});

test('a dialog nobody closed stays open, and closes at once later', () => {
    const modal = setup();
    modal.show(); modal.faded();
    assert.equal(modal.isShown, true);
    modal.hide();
    assert.equal(modal.isShown, false);
});

test('a show after the early close takes it back', () => {
    const modal = setup();
    modal.show(); modal.hide(); modal.show(); modal.faded();
    assert.equal(modal.isShown, true);
});

test('an early close counts once: the dialog opens again and stays', () => {
    const modal = setup();
    modal.show(); modal.hide(); modal.faded();
    modal.show(); modal.faded();
    assert.equal(modal.isShown, true);
});
