/**
 * The drawing status at the top of the Agents panel (the `drawing` hook of agents/hooks.js): "Drawing 3 plots for <agent>… <plot> (2 of 3)" with
 * Cancel, from the moment a page has the request, in every tab. Nothing else is asked of the user.
 */
import { h, button, framed } from './dom.js';
import { statusRows } from './draw-rows.js';

/**
 * @param {HTMLElement} mount
 * @param {{renders: object[], api: {cancelRender: Function}, cancel?: Function}} env - `cancel` is the page's own (it posts, then reads the
 *   state again, so the row goes at once); without it the request is cancelled through `api` and the row goes at the next answer
 */
export function fillDrawing(mount, { renders, api, cancel }) {
    mount.textContent = '';
    for (const row of statusRows(renders)) {
        const render = renders.find((r) => r.id === row.id);
        mount.append(h('div', { class: 'd-flex align-items-center gap-2' }, h('span', { class: 'flex-grow-1 small' }, ...(row.agent === undefined ? [row.text] : [row.lead, framed(row.agent), row.tail])),
            button('Cancel', () => (cancel ? cancel(render) : api.cancelRender(render)), { focusKey: `cancel-${row.id}`, attrs: { 'data-stops': '' } })));
    }
}
