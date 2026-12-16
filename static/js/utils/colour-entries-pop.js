/**
 * The pop-over of the strip's colour-entries tag, as markup: the choice of what happens past 64 categories, the counts by kind,
 * and the list of entries that draw more than one category, each with its own colour and its members' stored colours, labels
 * and cells (utils/colour-entries-table.js `entriesPopData`). Compact, and scrolling: 447 categories are 447 rows.
 * Pure; every value goes through `esc`.
 */
import { COLOUR_ENTRY_WORDS } from './vocabulary-colour-entries.js';

/** A colour a chip may carry: hex or rgb(a) only (a dataset's stored colour is text from a file). */
const SAFE_COLOUR = /^(#[0-9a-f]{3,8}|rgba?\([0-9\s.,%]+\))$/i;

/** A colour chip: a swatch in the colour, or an empty one when the colour is not known. */
function chip(colour, esc) {
    return typeof colour === 'string' && SAFE_COLOUR.test(colour.trim()) ? `<span class="ps-chip-dot" style="background:${esc(colour.trim())}"></span>` : '<span class="ps-chip-dot ps-chip-dot--none"></span>';
}

/**
 * @param {{text: string, actions?: Array, current?: string, entries?: Object}} pop  the tag's `pop`
 * @param {(value: *) => string} esc  the surface's escape
 * @returns {string} the markup after the pop-over's text
 */
export function colourEntriesPopHtml(pop, esc) {
    const W = COLOUR_ENTRY_WORDS;
    const data = pop.entries;
    const choose = (pop.actions || []).map(([action, label]) => `<button type="button" class="ps-action ps-choice" data-ps-action="${esc(action)}"`
        + ` aria-pressed="${action === pop.current}">${esc(label)}</button>`);
    const choice = `<div class="ps-choice-row" role="group" aria-label="${esc(W.option)}"><span class="ps-choice-label">${esc(W.option)}</span>${choose.join('')}</div>`;
    const kinds = data.kinds.length ? `<ul class="ps-kinds">${data.kinds.map((k) => `<li>${esc(k)}</li>`).join('')}</ul>` : '';
    const rows = data.list.map((e) => `<li class="ps-entry" data-kind="${esc(e.kind)}"><div class="ps-entry-head">${chip(e.colour, esc)}<span>${esc(e.head)}</span></div>`
        + `<ul class="ps-members">${e.members.map((m) => `<li>${chip(m.colour, esc)}<span class="ps-member-name">${esc(m.label)}</span>`
            + `${m.cells === null ? '' : `<span class="ps-member-cells">${esc(m.cells.toLocaleString('en-US'))}</span>`}</li>`).join('')}`
        + `${e.more > 0 ? `<li class="ps-member-more">${esc(W.moreMembers(e.more))}</li>` : ''}</ul></li>`).join('');
    const list = rows ? `<ul class="ps-entries" tabindex="0" aria-label="${esc(W.entriesLabel)}">${rows}</ul>` : '';
    const unlisted = data.unlisted > 0 ? `<div class="ps-foot">${esc(W.unlisted(data.unlisted))}</div>` : '';
    return `${kinds}${choice}${list}${unlisted}`;
}
