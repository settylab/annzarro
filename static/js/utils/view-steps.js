/**
 * How far the view history reaches from where it stands: how many Undo and Redo steps stay inside the app. Pure (no DOM, no
 * history), so Node tests cover it; app/step-ledger.js reads the browser and calls it.
 */

/** The history's ceiling in Chromium: the oldest entry falls off past this many. */
const ENTRY_CAP = 50;

/** Whether an address is a view of ours: a dataset named in it (the bare address is the welcome screen, not a view). */
function isViewUrl(url) {
    try { return new URL(url).searchParams.has('dataset_path'); } catch { return false; }
}

/**
 * @param {{entries: ?Array<{sameDocument: boolean, url: string}>, at: number, idx: number, top: number}} s
 *   entries: the Navigation API's entries (null without it); at: the index of the current one; idx: the `azIdx` of the entry on
 *   screen; top: the highest `azIdx` this page has seen (what lies ahead is known only up to it)
 * @returns {{undo: number, redo: number}} the steps each way
 */
export function reach({ entries, at, idx, top }) {
    if (entries) {
        const run = (from, step) => {
            let n = 0;
            for (let i = from + step; i >= 0 && i < entries.length; i += step) {
                if (!entries[i].sameDocument || !isViewUrl(entries[i].url)) break;
                n++;
            }
            return n;
        };
        return { undo: run(at, -1), redo: run(at, 1) };
    }
    return { undo: Math.max(0, Math.min(idx, idx - (top - (ENTRY_CAP - 1)))), redo: Math.max(0, top - idx) };
}

/** Input types that take no text: the view's key is not taken from them. */
const NO_TEXT = ['checkbox', 'radio', 'button', 'submit', 'reset', 'range', 'color', 'file'];

/** Whether `el` takes text: a field the user types in, whose own undo the key belongs to. */
function takesText(el) {
    if (!el || !el.tagName) return false;
    if (el.tagName === 'TEXTAREA' || el.isContentEditable) return true;
    if (typeof el.hasAttribute === 'function' && el.hasAttribute('contenteditable') && el.getAttribute('contenteditable') !== 'false') return true;
    return el.tagName === 'INPUT' && !NO_TEXT.includes((el.type || 'text').toLowerCase());
}

/** Whether `el` is inside an open dialog: a dialog keeps the key. */
function inDialog(el) {
    return !!(el && typeof el.closest === 'function' && el.closest('.modal.show, dialog[open]'));
}

/** Whether `el` keeps the key (and the Edit menu's Undo and Redo) for itself: a text field, or anything inside an open dialog. */
export function keepsKey(el) {
    return takesText(el) || inDialog(el);
}

/**
 * What a key does to the view: 'undo', 'redo', or null (the event is left alone). Undo is Cmd or Ctrl+Z, Redo Shift+Cmd or Ctrl+Z
 * and, off macOS, Ctrl+Y. Not while the key repeats or an input method composes, in a text field (its own undo), or in a dialog.
 * Everything else, inside a panel, a pop-over, a menu or on a select, is the view's.
 * @param {{key: string, ctrlKey?: boolean, metaKey?: boolean, shiftKey?: boolean, altKey?: boolean, isComposing?: boolean, repeat?: boolean, target?: Object}} event
 * @param {{mac: boolean, active?: Object|null}} context - active: the focused element
 * @returns {'undo'|'redo'|null}
 */
export function stepKey(event, { mac, active = null }) {
    if (event.isComposing || event.repeat || event.altKey) return null;
    const key = (event.key || '').toLowerCase();
    const mod = !!(event.ctrlKey || event.metaKey);
    let step = null;
    if (key === 'z' && mod) step = event.shiftKey ? 'redo' : 'undo';
    else if (key === 'y' && event.ctrlKey && !event.metaKey && !event.shiftKey && !mac) step = 'redo';
    if (!step) return null;
    return keepsKey(event.target) || keepsKey(active) ? null : step;
}

/** Whether `el` is inside an open menu or list: a place of its own, whose Copy is not the plot's. */
function inMenu(el) {
    return !!(el && typeof el.closest === 'function' && el.closest('[role="menu"], [role="listbox"], .name-picker-menu, .dropdown-menu.show'));
}

/**
 * Whether a key is "copy the current panel's plot". False leaves the event alone. Exactly Cmd+C on macOS or Ctrl+C elsewhere, not repeating
 * or composing, and only when nothing else has a claim on Copy: no selected text anywhere on the page (that is the browser's to copy), no
 * text field, no dialog, no open menu or list.
 * @param {{key: string, ctrlKey?: boolean, metaKey?: boolean, shiftKey?: boolean, altKey?: boolean, isComposing?: boolean, repeat?: boolean, target?: Object}} event
 * @param {{mac: boolean, active?: Object|null, selection?: {isCollapsed: boolean}|null}} context
 * @returns {boolean}
 */
export function copyKey(event, { mac, active = null, selection = null }) {
    if (event.isComposing || event.repeat || event.shiftKey || event.altKey) return false;
    if ((event.key || '').toLowerCase() !== 'c') return false;
    if (mac ? !(event.metaKey && !event.ctrlKey) : !(event.ctrlKey && !event.metaKey)) return false;
    return copyFree({ target: event.target, active, selection });
}

/**
 * Whether nothing else has a claim on Copy: no selected text, no text field or dialog, no open menu or list. The rules of the key
 * without the key, for the desktop Edit menu's Copy as well.
 * @param {{target?: Object|null, active?: Object|null, selection?: {isCollapsed: boolean}|null}} where
 */
export function copyFree({ target = null, active = null, selection = null }) {
    if (selection && !selection.isCollapsed) return false;
    if (keepsKey(target) || keepsKey(active)) return false;
    return !(inMenu(target) || inMenu(active));
}

/**
 * The tooltip of the Undo or Redo button (and, without the key, its accessible name).
 * @param {'undo'|'redo'} kind
 * @param {{n: number, label: ?string}} step - the steps that way and the name of the next
 * @param {{mac: boolean, keys?: boolean}} options
 */
export function stepTitle(kind, { n, label }, { mac, keys = true }) {
    const undo = kind === 'undo';
    if (!n) return undo ? 'Nothing to undo' : 'Nothing to redo';
    const key = keys ? ` (${undo ? (mac ? '⌘Z' : 'Ctrl+Z') : (mac ? '⇧⌘Z' : 'Ctrl+Shift+Z')})` : '';
    if (label) return `${undo ? 'Undo' : 'Redo'}: ${label}${key}`;
    return `${undo ? 'Undo the last change' : 'Redo'}${key}`;
}
