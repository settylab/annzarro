/**
 * Where the control of a guide's step is now (design 0.10.0, F5). A control has the attribute `data-guide` with its name of the fixed list
 * (`contract.guideControls`, the server's guide_controls.py) and is looked for in its own place only: the header, the chooser of a new panel,
 * or one panel. It is looked up anew each time and never kept: after a redraw the name may stand on another element, twice, or nowhere.
 *
 * Reads the page and changes nothing in it.
 */
import { contract } from './contract.js';
import { kindLabel } from './panel-kinds.js';
import { panelTypeFromTileId } from '../utils/deeplink.js';
import { controlsElementOf } from '../utils/controls-visibility.js';

export const CONTROLS = contract.guideControls;
const PLACES = { header: '#app-header, #dataset-stats', chooser: '.tile-selector' };

/**
 * What asks the user for a decision, or holds cards that do: a dialog (`modal-open` stands on the body before the dialog is drawn), a notice
 * with buttons, a question in a card, the bar of a preview, the Agents panel, the consent of the Gene Set Analysis, the menu that deletes.
 */
const ASKS = '.modal.show, dialog[open], [role="alertdialog"], .session-card-ask, .delete-panel-question, #agents-preview-bar, .agents-dialog, '
    + '#agents-panel:not([hidden]), .gs-consent:not([hidden]), [data-popover*="close"]';

const drawn = (el) => el.getClientRects().length > 0;

/** Whether the page asks the user something now: a guide shows nothing then. */
export const asking = (doc = document) => doc.body.classList.contains('modal-open') || [...doc.querySelectorAll(ASKS)].some(drawn);

const answer = (why, more = {}) => ({ el: null, way: false, off: false, panel: null, chooser: null, ...more, why });

/** The panel of a step, named by AnnZarro: `{tile, kind, title}`. The title is the page's, and data. */
function panelOf(step, control, doc) {
    const fits = [...doc.querySelectorAll('.tile[data-tile-id]')].filter((tile) => tile.dataset.tileId && !tile.querySelector('.tile-selector')
        && (step.panel ? tile.dataset.tileId === step.panel : true)
        && (!control.types.length || control.types.includes(panelTypeFromTileId(tile.dataset.tileId))));
    if (fits.length !== 1) return { why: fits.length ? 'which' : 'no-panel' };
    const [tile] = fits;
    const title = tile.querySelector('.tile-title');
    return { tile, kind: kindLabel(panelTypeFromTileId(tile.dataset.tileId)), title: title ? title.value : '' };
}

/** `null` when the middle of `el` is on screen with nothing over it, else why not. A button that is off takes no press, so what it stands on is hit. */
function hidden(el, doc) {
    if (el.closest('[inert]')) return 'busy';          // a view is arriving: no press reaches it
    const r = el.getBoundingClientRect();
    const hit = doc.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!hit) return 'away';
    if (hit === doc.documentElement) return 'busy';          // the panels are moving (utils/view-motion.js): a hit test finds the root alone
    if (hit === el || el.contains(hit) || (el.disabled && hit.contains(el))) return null;
    return 'covered';
}

function only(name, roots) {
    const found = roots.flatMap((root) => [...root.querySelectorAll(`[data-guide="${name}"]`)]);
    return found.length === 1 ? { el: found[0] } : { why: found.length ? 'twice' : 'absent' };
}

/**
 * @param {{control: string, panel: string|null}} step
 * @returns {{el: Element|null, why: string|null, way: boolean, off: boolean, panel: {kind: string, title: string}|null,
 *   chooser: 'split'|'bottom'|null}} `el` is what to ring, or
 *   null. `way`: it is what the user presses to get to the control, whose panel has its controls hidden. `off`: the control takes no press now.
 *   `why`: why the control itself is not ringed: `unknown`, `no-panel`, `which`, `absent`, `twice`, `folded`, `away`, `covered`, `busy`.
 */
export function locate(step, doc = document) {
    const control = Object.hasOwn(CONTROLS, step.control) ? CONTROLS[step.control] : null;
    if (!control) return answer('unknown');
    let roots, panel = null, tile = null, chooser = null;
    if (control.place === 'panel') {
        const found = panelOf(step, control, doc);
        if (found.why) return answer(found.why);
        ({ tile } = found);
        panel = { kind: found.kind, title: found.title };
        roots = [tile];
    } else {
        roots = [...doc.querySelectorAll(PLACES[control.place])].filter(drawn);
        if (control.place === 'chooser') {
            // the view always has one at its bottom; a place the user split off is what they are about to fill, if there is one alone
            const split = roots.filter((el) => el.dataset.isBottomSelector !== 'true');
            if (split.length) { roots = split; chooser = 'split'; } else if (doc.querySelector('.tile[data-tile-id] .tile-title')) chooser = 'bottom';
            if (roots.length !== 1) return answer(roots.length ? 'twice' : 'absent');
        }
    }
    const { el, why } = only(step.control, roots);
    if (why) return answer(why, { panel, chooser });
    if (!drawn(el)) {
        const bar = tile && controlsElementOf(tile.querySelector('.tile-content'));
        const way = bar && bar.contains(el) && bar.style.display === 'none' ? only('panel.controls', roots).el : null;
        if (way && drawn(way)) return answer(hidden(way, doc) || 'folded', { panel, el: hidden(way, doc) ? null : way, seek: way, way: true });
        return answer('absent', { panel });
    }
    const not = hidden(el, doc);
    return answer(not, { panel, chooser, el: not ? null : el, seek: el, off: !!el.disabled || el.getAttribute('aria-disabled') === 'true' });
}
