/**
 * A dialog asked to close while it is still fading in closes as soon as it is shown, and one asked to show while it is still fading out
 * shows as soon as it is gone.
 *
 * Bootstrap's Modal ignores `hide()` during its own transition, so a quick Cancel, Close, Apply or Escape was lost and the
 * dialog stayed open. Every way to close a dialog goes through `Modal.prototype.hide`, so this is the one place to keep the
 * request. The last wish counts: `show()` during the fade takes the request back.
 *
 * The way out has the same gap: `show()` is ignored while the dialog fades, and accepted while only its backdrop does, so that the
 * `hidden` of the old showing arrives in the new one. A show asked before `hidden` waits for it.
 *
 * And at the end of the way in Bootstrap gives the focus to the dialog itself (its trap for Tab): what a user was typing in a field of it
 * by then went nowhere. The field gets the focus back.
 */

/**
 * @param {Function} Modal - Bootstrap's Modal class
 * @param {EventTarget} doc - where the dialogs' events arrive
 */
function keepEarlyClose(Modal, doc) {
    const opening = new WeakSet(), asked = new WeakSet(), closing = new WeakSet(), again = new WeakMap();
    const { show, hide } = Modal.prototype;
    Modal.prototype.show = function (...args) {
        asked.delete(this);
        if (closing.has(this)) { again.set(this, args); return undefined; }
        return show.apply(this, args);
    };
    Modal.prototype.hide = function (...args) {
        if (opening.has(this)) asked.add(this);
        again.delete(this);
        return hide.apply(this, args);
    };
    doc.addEventListener('show.bs.modal', (event) => {
        const modal = Modal.getInstance(event.target);
        if (modal && !event.defaultPrevented) opening.add(modal);
    });
    doc.addEventListener('focusin', (event) => {
        const field = event.relatedTarget, modal = field && Modal.getInstance(event.target);
        if (modal && opening.has(modal) && event.target.contains(field)) field.focus({ preventScroll: true });
    });
    // after the dialog's own `shown` listeners, which may move the focus into it
    doc.addEventListener('shown.bs.modal', (event) => {
        const modal = Modal.getInstance(event.target);
        if (!modal) return;
        opening.delete(modal);
        if (asked.delete(modal)) modal.hide();
    });
    doc.addEventListener('hide.bs.modal', (event) => {
        const modal = Modal.getInstance(event.target);
        if (modal && !event.defaultPrevented) closing.add(modal);
    });
    // after the dialog's own `hidden` listeners, which end the old showing
    doc.addEventListener('hidden.bs.modal', (event) => {
        const modal = Modal.getInstance(event.target);
        if (!modal) return;
        closing.delete(modal);
        const args = again.get(modal);
        if (again.delete(modal)) modal.show(...args);
    });
}

if (globalThis.bootstrap && globalThis.bootstrap.Modal && globalThis.document) keepEarlyClose(globalThis.bootstrap.Modal, globalThis.document);
