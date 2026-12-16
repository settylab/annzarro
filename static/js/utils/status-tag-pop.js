/**
 * The pop-over of a strip tag (utils/panel-surface.js `setStatusTag`'s `pop`), as markup: its text, then its actions, or, for the
 * colour-entries tag, the choice and the list of entries (utils/colour-entries-pop.js), then the "Don't ask again" tick.
 * Every value goes through `esc`; `buttons` and `tick` are the surface's own, already escaped.
 */
import { colourEntriesPopHtml } from './colour-entries-pop.js';

/**
 * @param {Object} q
 * @param {string} q.kind  the tag's kind
 * @param {{text: string, pop: Object}} q.tag
 * @param {boolean} q.open
 * @param {(value: *) => string} q.esc
 * @param {string} q.buttons  the pop-over's action buttons
 * @param {string} q.tick  the tick, or ''
 */
export function tagPopHtml({ kind, tag, open, esc, buttons, tick }) {
    const body = tag.pop.entries ? colourEntriesPopHtml(tag.pop, esc) : `<div class="ps-pop-do">${buttons}</div>`;
    return `<div class="ps-pop ps-pop--tag" data-pop="${esc(kind)}" role="dialog" aria-label="${esc(tag.text)}"${open ? '' : ' hidden'}>`
        + `<div class="ps-pop-text">${esc(tag.pop.text)}</div>${body}${tick}</div>`;
}
