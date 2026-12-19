/**
 * A dialog asked to close while it is still fading in closes as soon as it is shown.
 *
 * Bootstrap's Modal ignores `hide()` during its own transition, so a quick Cancel, Close, Apply or Escape was lost and the
 * dialog stayed open. Every way to close a dialog goes through `Modal.prototype.hide`, so this is the one place to keep the
 * request. The last wish counts: `show()` during the fade takes the request back.
 */

/**
 * @param {Function} Modal - Bootstrap's Modal class
 * @param {EventTarget} doc - where the dialogs' events arrive
 */
function keepEarlyClose(Modal, doc) {
    const opening = new WeakSet(), asked = new WeakSet();
    const { show, hide } = Modal.prototype;
    Modal.prototype.show = function (...args) {
        asked.delete(this);
        return show.apply(this, args);
    };
    Modal.prototype.hide = function (...args) {
        if (opening.has(this)) asked.add(this);
        return hide.apply(this, args);
    };
    doc.addEventListener('show.bs.modal', (event) => {
        const modal = Modal.getInstance(event.target);
        if (modal && !event.defaultPrevented) opening.add(modal);
    });
    // after the dialog's own `shown` listeners, which may move the focus into it
    doc.addEventListener('shown.bs.modal', (event) => {
        const modal = Modal.getInstance(event.target);
        if (!modal) return;
        opening.delete(modal);
        if (asked.delete(modal)) modal.hide();
    });
}

if (globalThis.bootstrap && globalThis.bootstrap.Modal && globalThis.document) keepEarlyClose(globalThis.bootstrap.Modal, globalThis.document);
