/**
 * The drawing status at the top of the Agents panel (the `drawing` hook of agents/hooks.js): "Drawing 3 plots for <agent>… <plot> (2 of 3)" with
 * Cancel, from the moment a page has the request, in every tab. Nothing else is asked of the user.
 */
import { h, button, framed } from './dom.js';
import { statusRows } from './draw-rows.js';

const wordsOf = (row) => (row.agent === undefined ? [row.text] : [row.lead, framed(row.agent), row.tail]);

/**
 * A line that stands keeps its Cancel, the same button at the same place, while its words change: a hand may be on its way to it.
 * @param {HTMLElement} mount - what an earlier call filled may be given again
 * @param {{renders: object[], api: {cancelRender: Function}, cancel?: Function}} env - `cancel` is the page's own (it posts, then reads the
 *   state again, so the row goes at once); without it the request is cancelled through `api` and the row goes at the next answer
 */
export function fillDrawing(mount, { renders, api, cancel }) {
    const rows = statusRows(renders), ids = rows.map((row) => row.id);
    for (const line of [...mount.childNodes]) if (!ids.includes(line.dataset.line)) line.remove();
    if ([...mount.childNodes].some((line, i) => line.dataset.line !== ids[i])) mount.replaceChildren();      // another order
    rows.forEach((row, i) => {
        const line = mount.childNodes[i], render = renders.find((r) => r.id === row.id);
        if (line) { if (line.dataset.says !== row.text) line.firstChild.replaceChildren(...wordsOf(row)); line.dataset.says = row.text; return; }
        mount.append(h('div', { class: 'd-flex align-items-center gap-2', data: { line: row.id, says: row.text } }, h('span', { class: 'flex-grow-1 small' }, ...wordsOf(row)),
            button('Cancel', () => (cancel ? cancel(render) : api.cancelRender(render)), { focusKey: `cancel-${row.id}`, attrs: { 'data-stops': '' } })));
    });
}
