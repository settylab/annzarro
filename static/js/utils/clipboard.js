/**
 * Copy text to the clipboard, also on a plain-http page.
 *
 * navigator.clipboard exists only in a secure context (https or localhost), but a cluster node is
 * often served over plain http. There the legacy document.execCommand('copy') on a hidden
 * textarea still works while a key press or click is being handled, so it is the fallback.
 *
 * Call copyText inside the handler of the key or click, with nothing awaited before it: the
 * fallback then runs synchronously in the gesture when navigator.clipboard is missing.
 * A text that has to be asked for first ("Copy Python") goes through copyMade.
 */

/** Copy through a hidden textarea and execCommand; true if the browser took it. Never throws. */
export function legacyCopy(text, doc = globalThis.document, extra = null) {
    if (!doc || !doc.body || typeof doc.execCommand !== 'function') return false;
    const before = doc.activeElement;
    const sel = typeof doc.getSelection === 'function' ? doc.getSelection() : null;
    const ranges = [];
    if (sel) for (let i = 0; i < sel.rangeCount; i++) ranges.push(sel.getRangeAt(i));
    const box = doc.createElement('textarea');
    box.value = String(text);
    box.setAttribute('readonly', '');
    box.setAttribute('aria-hidden', 'true');
    box.style.cssText = 'position:fixed;top:0;left:-9999px;width:1px;height:1px;opacity:0;pointer-events:none';
    let ok = false;
    // More flavours next to the text: the `copy` event this fires lets the page set them, in the
    // gesture, which works on plain http too. text/plain stays exactly `text`.
    const onCopy = (e) => {
        if (!extra || !e.clipboardData || typeof e.clipboardData.setData !== 'function') return;
        try {
            e.clipboardData.setData('text/plain', String(text));
            for (const type of Object.keys(extra)) e.clipboardData.setData(type, extra[type]);
            e.preventDefault();
        } catch { /* the plain text of the selection is still copied */ }
    };
    if (extra && typeof doc.addEventListener === 'function') doc.addEventListener('copy', onCopy, true);
    try {
        doc.body.appendChild(box);
        box.focus({ preventScroll: true });
        box.select();
        box.setSelectionRange(0, box.value.length);
        ok = doc.execCommand('copy') === true;
    } catch { /* ok stays false */ } finally {
        if (extra && typeof doc.removeEventListener === 'function') doc.removeEventListener('copy', onCopy, true);
        box.remove();
        try {
            if (sel) {
                sel.removeAllRanges();
                ranges.forEach(r => sel.addRange(r));
            }
            if (before && typeof before.focus === 'function' && doc.activeElement !== before) before.focus({ preventScroll: true });
        } catch { /* restoring focus is best effort */ }
    }
    return ok;
}

/**
 * Copy `text`. Resolves true if it was copied, false if neither way worked; never rejects.
 * @param {string} text
 * @param {{nav?: object, doc?: Document, secure?: boolean}} [env]  for tests
 * @returns {Promise<boolean>}
 */
export function copyText(text, env = {}) {
    const nav = env.nav || globalThis.navigator;
    const doc = env.doc || globalThis.document;
    const secure = env.secure !== undefined ? env.secure : globalThis.isSecureContext !== false;
    if (secure && nav && nav.clipboard && typeof nav.clipboard.writeText === 'function') {
        let pending;
        try { pending = Promise.resolve(nav.clipboard.writeText(text)); } catch (err) { pending = Promise.reject(err); }
        return pending.then(() => true, () => legacyCopy(text, doc));
    }
    return Promise.resolve(legacyCopy(text, doc));
}

/**
 * Copy `text` with more flavours (`extra`: {mime: string}), synchronously in the gesture. Falls back
 * to the text alone, which may be async. Resolves true if something was copied; never rejects.
 * @param {string} text
 * @param {Object<string, string>} extra
 * @param {{nav?: object, doc?: Document, secure?: boolean}} [env]  for tests
 * @returns {Promise<boolean>}
 */
export function copyTextWith(text, extra, env = {}) {
    const doc = env.doc || globalThis.document;
    if (extra && Object.keys(extra).length && legacyCopy(text, doc, extra)) return Promise.resolve(true);
    return copyText(text, env);
}

let kept = null;          // {key, text}: a made text that could not be copied when it arrived

/**
 * Copy a text that is still to be made, from a press. Safari takes a write only while the press lasts: it is issued at once, with the text to come
 * (a ClipboardItem of a promise, as the copy of a plot's image). Without that (plain http) or where the write is refused, the text is kept and the
 * next press with the same `key` copies it with nothing awaited.
 * @param {string} key - everything the text is made from: another key drops the kept text, so no older one is copied
 * @param {() => Promise<string>} make
 * @param {{nav?: object, doc?: Document, secure?: boolean, Item?: Function}} [env]  for tests
 * @returns {Promise<'copied'|'again'|'refused'>} 'again': kept, press once more; 'refused': the kept text could not be copied either. Rejects as `make` does.
 */
export function copyMade(key, make, env = {}) {
    if (kept && kept.key === key) return copyText(kept.text, env).then((ok) => (ok ? 'copied' : 'refused'));
    kept = null;
    const nav = env.nav || globalThis.navigator;
    const secure = env.secure !== undefined ? env.secure : globalThis.isSecureContext !== false;
    const Item = env.Item || globalThis.ClipboardItem;
    const coming = make();
    const again = () => coming.then((text) => { kept = { key, text }; return 'again'; });
    if (!(secure && Item && nav && nav.clipboard && typeof nav.clipboard.write === 'function')) return again();
    const blob = coming.then((text) => new Blob([text], { type: 'text/plain' }));
    blob.catch(() => {});                                   // `again` reports why
    let written;
    try { written = Promise.resolve(nav.clipboard.write([new Item({ 'text/plain': blob })])); } catch (error) { written = Promise.reject(error); }
    return written.then(() => 'copied', again);
}
