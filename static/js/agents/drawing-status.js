/**
 * The drawing status at the top of the Agents panel (the `drawing` hook of agents/hooks.js): "Drawing for <agent>… <plot> (2 of 3)" with Cancel,
 * and for a request waiting on the user's input "Waiting until you pause" with **Draw now** where this page holds the request. Draw now needs no
 * route: it opens this page's idle gate for that request (draw-held.js), and the server learns of it from the next heartbeat. A second tab has the
 * text and no button, because it cannot open another tab's gate.
 */
import { h, button } from './dom.js';
import { holds, drawNow, onChange } from './draw-held.js';
import { statusRows } from './draw-rows.js';

/** @param {HTMLElement} mount @param {{renders: object[], api: {cancelRender: Function}}} env */
export function fillDrawing(mount, { renders, api }) {
    const paint = () => {
        mount.textContent = '';
        for (const row of statusRows(renders, holds)) {
            const render = renders.find((r) => r.id === row.id);
            const actions = [];
            if (row.drawNow) actions.push(button('Draw now', (e) => { e.currentTarget.disabled = true; drawNow(row.id); }, { kind: 'primary', focusKey: `draw-now-${row.id}` }));
            actions.push(button('Cancel', () => api.cancelRender(render), { focusKey: `cancel-${row.id}` }));
            mount.append(h('div', { class: 'd-flex align-items-center gap-2' }, h('span', { class: 'flex-grow-1 small', text: row.text }), ...actions));
        }
    };
    paint();
    const off = onChange(() => { if (document.body.contains(mount)) paint(); else off(); });
}
