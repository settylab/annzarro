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
/** What makes an empty place: beside a panel, below it. */
const SPLITS = ['panel.split-side', 'panel.split-below'];
const PLACES = { header: '#app-header, #dataset-stats', chooser: '.tile-selector' };

/**
 * What asks the user for a decision, or holds cards that do: a dialog (`modal-open` stands on the body before the dialog is drawn), a notice
 * with buttons, a question in a card, the bar of a preview, the Agents panel, the consent of the Gene Set Analysis, the menu that deletes.
 * Not the notices about agents (NOTICES): they stand in a place of their own, and none of their buttons gives an agent anything.
 */
const ASKS = '.modal.show, dialog[open], [role="alertdialog"], .session-card-ask, .delete-panel-question, #agents-preview-bar, .agents-dialog, '
    + '#agents-panel:not([hidden]), .gs-consent:not([hidden]), [data-popover*="close"]';

/** The notices about agents, which the box of a guide leaves free. */
export const NOTICES = '#agents-notices';

const drawn = (el) => el.getClientRects().length > 0;

/** Whether the page asks the user something now: a guide shows nothing then. */
export const asking = (doc = document) => doc.body.classList.contains('modal-open') || [...doc.querySelectorAll(ASKS)].some((el) => drawn(el) && !el.closest(NOTICES));

const answer = (why, more = {}) => ({ el: null, way: false, off: false, panel: null, chooser: null, ...more, why });

const panels = (doc) => [...doc.querySelectorAll('.tile[data-tile-id]')].filter((tile) => tile.dataset.tileId && !tile.querySelector('.tile-selector'));
/** The empty places a split made; the list at the bottom, which every view has, is none. */
const places = (doc) => [...doc.querySelectorAll(PLACES.chooser)].filter((el) => el.dataset.isBottomSelector !== 'true' && drawn(el));

/** The ids of the open panels and the empty places. */
export const standing = (doc = document) => [...panels(doc), ...places(doc)].map((el) => el.dataset.tileId);

/**
 * What a press on `name` makes, once it is there: a panel of the kind that control adds, or the empty place of a split. `stood`: the ids at
 * the start of the guide; `others`: what other steps found; `had`: what this step found before; `since`: the ids that stood when it did. Told by what is on the page, whoever made it. An
 * empty place that was found is `filled` once it is gone and a panel is there that did not stand beside it. Below the last panel the list at the bottom is the empty place already: a split goes
 * there with the focus (panel-manager.js), and that is what tells it. Null where nothing of the kind is there.
 */
export function madeBy(name, { stood, others, had, since }, doc = document) {
    const splits = SPLITS.includes(name);
    if (!splits && CONTROLS[name]?.place !== 'chooser') return null;
    const id = (el) => el.dataset.tileId;
    const kind = String(name).split('.')[1];
    const all = splits ? places(doc) : panels(doc).filter((tile) => panelTypeFromTileId(id(tile)) === kind);
    const el = all.find((e) => id(e) === had) || all.find((e) => ![...stood, ...others].includes(id(e)));
    if (el) return { el, id: id(el), made: splits ? 'place' : 'panel' };
    if (!splits) return null;
    if (had && panels(doc).some((tile) => !since.includes(id(tile)))) return { el: null, id: had, made: 'filled' };
    const below = name === SPLITS[1] && doc.querySelector(`${PLACES.chooser}[data-is-bottom-selector="true"]`);
    return below && (id(below) === had || below.contains(doc.activeElement)) ? { el: below, id: id(below), made: 'place' } : null;
}

/** The panel of a step, named by AnnZarro: `{tile, kind, title}`. The title is the page's, and data. */
function panelOf(step, control, doc) {
    const fits = panels(doc).filter((tile) => (step.panel ? tile.dataset.tileId === step.panel : true)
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

/** `made` (madeBy), as `locate` answers: the whole of it is ringed. */
export function locateMade({ el, made }, doc = document) {
    const why = el && hidden(el, doc);
    return answer(why, { made, el: why ? null : el, seek: el });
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
