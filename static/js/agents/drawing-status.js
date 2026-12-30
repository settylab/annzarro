/**
 * The drawing status at the top of the Agents panel (the `drawing` hook of agents/hooks.js): "Drawing 3 plots for <agent>… <plot> (2 of 3)" with
 * Cancel, from the moment a page has the request, in every tab. Nothing else is asked of the user.
 */
import { h, button, framed } from './dom.js';
import { afterAwake } from './awake.js';
import { statusRows } from './draw-rows.js';
import { STILL_MS } from './press-guard.js';

const wordsOf = (row) => (row.agent === undefined ? [row.text] : [h('span', { text: row.lead }), framed(row.agent), h('span', { text: row.tail })]);

/** Whether `part` holds several lines, for agents.css: a place that is still empty counts. No `:has`: WebKit does not ask it anew as a line is put before the one that stands. */
export function holds(part, count) {
    if (count > 1) part.dataset.several = '';
    else delete part.dataset.several;
}

/** A line that has ended leaves its place empty for a moment: a hand may be on its way to the Cancel above or below it. */
function leave(line) {
    line.style.height = `${line.getBoundingClientRect?.().height}px`;
    line.dataset.left = line.dataset.line;
    delete line.dataset.line;
    line.setAttribute('aria-hidden', 'true');
    line.replaceChildren();
    afterAwake(STILL_MS, () => {
        const lines = line.parentNode;
        line.remove();
        if (lines?.parentNode) holds(lines.parentNode, lines.childNodes.length);
    });
}

/**
 * A line that stands keeps its Cancel, the same button at the same place, while its words change and others come: a hand may be on its way to it.
 * @param {HTMLElement} mount - what an earlier call filled may be given again
 * @param {{renders: object[], api: {cancelRender: Function}, cancel?: Function}} env - `cancel` is the page's own (it posts, then reads the
 *   state again, so the row goes at once); without it the request is cancelled through `api` and the row goes at the next answer
 */
export function fillDrawing(mount, { renders, api, cancel }) {
    const rows = statusRows(renders).reverse(), byId = new Map(rows.map((row) => [row.id, row])), stand = () => [...mount.childNodes].filter((line) => line.dataset.line);
    const made = (row) => h('div', { class: 'd-flex align-items-center gap-2', data: { line: row.id, says: row.text } }, h('span', { class: 'flex-grow-1 small' }, ...wordsOf(row)),
        button('Cancel', () => { const render = renders.find((r) => r.id === row.id); return cancel ? cancel(render) : api.cancelRender(render); }, { focusKey: `cancel-${row.id}`, attrs: { 'data-stops': '' } }));
    for (const line of stand()) if (!byId.has(line.dataset.line)) leave(line);
    for (const place of [...mount.childNodes]) if (byId.has(place.dataset.left)) place.replaceWith(made(byId.get(place.dataset.left)));      // it is back
    // what comes goes on top, also what was asked for before the others: it moves no Cancel, for the lines stand by their lower end
    const there = stand().map((line) => line.dataset.line);
    mount.prepend(...rows.filter((row) => !there.includes(row.id)).map(made));
    for (const line of stand()) {
        const row = byId.get(line.dataset.line);
        if (line.dataset.says !== row.text) { line.firstChild.replaceChildren(...wordsOf(row)); line.dataset.says = row.text; }
    }
}
