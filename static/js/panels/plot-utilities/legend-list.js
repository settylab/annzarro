/**
 * The count plot's legend list, shortened (0.9.6, design-legend-length.md D2): the entries as `{name, key, color}` in the order the
 * legend reads, cut to the first `max` per list. A list is the whole legend, or, in a ring pie, one ring's section (its bold
 * heading is no entry: it is kept and not counted). Each cut list ends in a "+ k more" line whose hover names the entries it hides.
 * Pure: no DOM and no Plotly, so annzarro/tests/js holds it in Node.
 */
import { shorten, moreLine, moreHover } from '../../utils/legend-length.js';
import { htmlToText } from '../../utils/escape-html.js';

const RING = /^az-ring:(\d+):(.*)$/;

/** The sections of a legend list: the ring pie's (a heading and the entries after it), else the one list. */
function sectionsOf(list) {
    if (!list.some((e) => RING.test(e.key))) return [{ id: '', head: null, items: list }];
    const out = [];
    for (const e of list) {
        const m = RING.exec(e.key);
        const id = m ? m[1] : '';
        if (m && m[2] === 'heading') { out.push({ id, head: e, items: [] }); continue; }
        if (!out.length || out[out.length - 1].id !== id) out.push({ id, head: null, items: [] });
        out[out.length - 1].items.push(e);
    }
    return out;
}

/** Whether any list of `list` has more than `max` entries (a ring pie's sections each count their own). */
export function exceeds(list, max) {
    return sectionsOf(list).some((s) => s.items.length > max);
}

/**
 * @param {{name: string, key: string, color: string}[]} list
 * @param {number} max - the cap per list (`Infinity`: all)
 * @returns {{entries: Object[], shown: number, more: number}} `entries`: what the legend lists in order, the "+ k more" lines among them
 *   (`more: true`, with `hover`, the hidden names as text); `shown` the entries listed (a heading is one) and `more` the entries cut
 */
export function shortList(list, max) {
    const entries = [];
    let shown = 0;
    let more = 0;
    for (const s of sectionsOf(list)) {
        if (s.head) { entries.push(s.head); shown += 1; }
        const cut = shorten(s.items, max);
        entries.push(...cut.shown);
        shown += cut.shown.length;
        if (!cut.hidden.length) continue;
        more += cut.hidden.length;
        entries.push({ name: moreLine(cut.hidden.length), key: s.id === '' ? 'az-more' : `az-more:${s.id}`, color: 'rgba(0,0,0,0)', more: true,
            hover: moreHover(cut.hidden.map((e) => htmlToText(e.name))) });
    }
    return { entries, shown, more };
}
