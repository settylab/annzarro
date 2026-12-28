/** From a line that says what is off to the setting itself: a press opens and focuses it and never switches it. And the folds of a row that a repaint keeps open. */
import { h } from './dom.js';
import { SHOWN, STILL_MS } from './press-guard.js';

const opened = new Set();

/** A fold that a repaint of the row leaves as the user has it. */
export function foldOf(key, summary, ...body) {
    const list = h('details', { class: 'agents-one-dataset', data: { fold: key } }, h('summary', { data: { focusKey: `fold-${key}` } }, ...summary), ...body);
    list.open = opened.has(key);
    list.addEventListener('toggle', () => { if (list.open) opened.add(key); else opened.delete(key); });
    return list;
}

/** Show the setting `focusKey` of `row`, opening the fold it lies in. It scrolls later, so that a second click of a double click meets nothing else. */
export function showSetting(row, focusKey, fold = null) {
    const find = () => [...row.querySelectorAll('[data-focus-key]')].find((n) => n.dataset.focusKey === focusKey);
    const list = fold && [...row.querySelectorAll('details')].find((n) => n.dataset.fold === fold);
    if (list) { opened.add(fold); list.open = true; }
    const target = find();
    if (!target) return;
    target.focus({ preventScroll: true });
    target.dispatchEvent(new CustomEvent(SHOWN, { bubbles: true }));      // a press right now was still meant for the line
    setTimeout(() => { const now = document.activeElement; if (now && now.dataset && now.dataset.focusKey === focusKey) now.scrollIntoView({ block: 'nearest' }); }, STILL_MS);
}
