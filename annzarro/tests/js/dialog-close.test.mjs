// utils/dialog-close.js: a dialog asked to close while it is still fading in closes once it is shown; one asked to show while it goes shows once it is gone.
import test from 'node:test';
import assert from 'node:assert/strict';

const doc = new EventTarget(), instances = new Map();
const fired = [];        // every event as it is sent, before any listener hears it
const fire = (type, target) => { fired.push([type.split('.')[0], target]); const e = new Event(type); Object.defineProperty(e, 'target', { value: target }); doc.dispatchEvent(e); };

/** A Modal that behaves as Bootstrap's: show() and hide() do nothing during its transition; after it, on the way out, only the backdrop fades. */
class Modal {
    constructor(el) { this.el = el; this.isShown = false; this.moving = false; instances.set(el, this); }
    static getInstance(el) { return instances.get(el) || null; }
    show() { if (this.isShown || this.moving) return; this.isShown = this.moving = true; fire('show.bs.modal', this.el); }
    hide() { if (!this.isShown || this.moving) return; fire('hide.bs.modal', this.el); this.isShown = false; this.moving = true; }
    faded() { this.moving = false; fire('shown.bs.modal', this.el); }
    backdropOnly() { this.moving = false; }
    gone() { this.moving = false; fire('hidden.bs.modal', this.el); }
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
    modal.show(); modal.hide(); modal.faded(); modal.gone();
    modal.show(); modal.faded();
    assert.equal(modal.isShown, true);
});

for (const phase of ['the dialog fades', 'only the backdrop fades']) {
    test(`a show asked while ${phase} on the way out happens once the dialog is gone`, () => {
        const modal = setup();
        modal.show(); modal.faded(); modal.hide();
        if (phase !== 'the dialog fades') modal.backdropOnly();
        modal.show();
        assert.equal(modal.isShown, false);
        modal.gone();
        assert.equal(modal.isShown, true);
        assert.deepEqual(fired.filter(([, el]) => el === modal.el).map(([type]) => type), ['show', 'shown', 'hide', 'hidden', 'show']);
        modal.faded(); modal.hide(); modal.gone();
        assert.equal(modal.isShown, false, 'asked once, shown once');
    });
}

test('a hide after such a show takes it back', () => {
    const modal = setup();
    modal.show(); modal.faded(); modal.hide(); modal.show(); modal.hide(); modal.gone();
    assert.equal(modal.isShown, false);
});

test('while a dialog opens, a focus that goes from a field of it to the dialog itself goes back to the field', () => {
    const back = [], field = { focus: () => back.push('field') }, outside = { focus: () => back.push('outside') };
    const el = { contains: (one) => one === field }, modal = new Modal(el);
    const focus = (from) => { const e = new Event('focusin'); Object.defineProperty(e, 'target', { value: el }); Object.defineProperty(e, 'relatedTarget', { value: from }); doc.dispatchEvent(e); };
    modal.show();
    focus(null); focus(outside);
    assert.deepEqual(back, [], 'no field of it had the focus');
    focus(field);
    assert.deepEqual(back, ['field']);
    modal.faded();
    focus(field);
    assert.deepEqual(back, ['field'], 'a press beside the fields of an open dialog takes the focus from them');
});
