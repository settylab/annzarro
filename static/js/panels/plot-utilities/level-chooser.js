/**
 * Choose groups / Choose levels of a Cell Plot's Color row (grouping-top-level-082.md 3.2): one row per entry of the plot's legend,
 * in the order the legend lists them, with a tick box, the swatch, the name and the cells it has; a search above 12 rows; All and
 * None; Open grouping in the foot of a grouping's. An unticked entry is not drawn in this plot: it is the row's stored
 * `hiddenLevels` (utils/hidden-levels.js), the same list a legend click writes, so the two are one state.
 *
 * `levelRowsOf` and `visibleRows` are pure, so Node tests cover them; `mountChooser` is the DOM.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { setLevels } from '../../utils/hidden-levels.js';

const W = VOCABULARY.plotLevels;

/** The rows drawn at most before a search is needed. */
// export-unused-ok: the Node test reads the limit
export const ROWS_MAX = 200;
/** A search field is shown above this many rows. */
const SEARCH_ABOVE = 12;

/**
 * The rows of the chooser.
 * @param {{ids: string[], names: string[], colours?: ?string[], counts?: ?number[], order?: ?number[]}} entries - the entries of the
 *   plot's categorical Color, one per category; `order`: each one's place in the legend (the grouping's order)
 * @param {string[]} hidden - the ids the row hides now
 * @returns {Array<{id: string, label: string, colour: ?string, n: ?number, ticked: boolean, empty: boolean}>}
 */
export function levelRowsOf({ ids, names, colours = null, counts = null, order = null }, hidden) {
    const off = new Set(hidden);
    const rows = ids.map((id, i) => ({ id, label: names[i], colour: colours ? colours[i] || null : null,
        n: counts && typeof counts[i] === 'number' ? counts[i] : null, ticked: !off.has(id), empty: !!counts && counts[i] === 0, at: order ? order[i] : i }));
    rows.sort((a, b) => a.at - b.at);
    return rows.map(({ at, ...row }) => row);
}

/**
 * The rows drawn: at most ROWS_MAX, or the ones whose name holds the search text.
 * @returns {{rows: Array<Object>, total: number, limited: boolean}}
 */
// export-unused-ok: the Node test reads the rows drawn
export function visibleRows(rows, search = '') {
    const q = String(search || '').trim().toLowerCase();
    const found = q ? rows.filter((r) => r.label.toLowerCase().includes(q)) : rows;
    return { rows: found.slice(0, ROWS_MAX), total: found.length, limited: found.length > ROWS_MAX };
}

/** The list after the rows `ids` are ticked or unticked; the ids hidden and no entry now stay. */
export function tickRows(hidden, ids, on) {
    return setLevels(hidden, ids, on);
}

/**
 * Draw the chooser into `body`. Call again after every change: the body is made again, and the search and focus are kept.
 * @param {HTMLElement} body
 * @param {Object} o
 * @param {() => Array<Object>} o.rows - `levelRowsOf` now
 * @param {(ids: string[], on: boolean) => void} o.tick - tick or untick these entries (the whole list's, when All or None)
 * @param {?{title: string, run: () => void}} [o.grouping] - the grouping: its Open grouping foot
 * @param {{search: string}} o.state - the search text, kept across the redraws
 */
export function mountChooser(body, { rows, tick, grouping = null, state }) {
    const doc = body.ownerDocument;
    const el = (tag, cls, text) => { const e = doc.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
    const draw = () => {
        const focused = doc.activeElement && body.contains(doc.activeElement) ? (doc.activeElement.dataset.id || doc.activeElement.className) : null;
        body.textContent = '';
        const all = rows();
        const wrap = el('div', 'az-pop-options az-plot-levels');
        if (all.length > SEARCH_ABOVE) {
            const search = el('input', 'form-control form-control-sm az-plot-levels__search');
            search.type = 'search';
            search.placeholder = W.search;
            search.setAttribute('aria-label', W.searchLabel);
            search.value = state.search;
            search.addEventListener('input', () => { state.search = search.value; draw(); });
            wrap.appendChild(search);
        }
        const bar = el('div', 'az-plot-levels__bar');
        for (const [text, on] of [[W.all, true], [W.none, false]]) {
            const b = el('button', 'btn btn-sm btn-outline-secondary', text);
            b.type = 'button';
            b.addEventListener('click', () => tick(all.map((r) => r.id), on));
            bar.appendChild(b);
        }
        wrap.appendChild(bar);
        const shown = visibleRows(all, state.search);
        const list = el('div', 'az-plot-levels__list');
        list.setAttribute('role', 'group');
        for (const r of shown.rows) {
            const label = el('label', `az-plot-levels__row${r.empty ? ' az-plot-levels__row--empty' : ''}`);
            const box = el('input');
            box.type = 'checkbox';
            box.checked = r.ticked;
            box.dataset.id = r.id;
            box.addEventListener('change', () => tick([r.id], box.checked));
            label.appendChild(box);
            if (r.colour) { const sw = el('span', 'az-plot-levels__swatch'); sw.style.background = r.colour; label.appendChild(sw); }
            label.appendChild(el('span', 'az-plot-levels__name', r.label));
            if (r.n !== null) label.appendChild(el('span', 'az-plot-levels__n', r.empty ? W.empty : W.cells(r.n)));
            list.appendChild(label);
        }
        wrap.appendChild(list);
        if (shown.limited) wrap.appendChild(el('p', 'az-pop-help', W.more(shown.rows.length, shown.total)));
        wrap.appendChild(el('p', 'az-pop-help', W.help));
        if (grouping) {
            const open = el('button', 'btn btn-sm btn-outline-primary az-plot-levels__open', W.openGrouping);
            open.type = 'button';
            open.addEventListener('click', grouping.run);
            wrap.appendChild(open);
        }
        body.appendChild(wrap);
        if (focused) {
            const again = [...body.querySelectorAll('input, button')].find((e) => (e.dataset.id || e.className) === focused);
            if (again) again.focus({ preventScroll: true });
        }
    };
    draw();
    return draw;
}
