/** The line at a plot whose groups are colored in shades that may still change, or that go by the groups shown (utils/whole-groups.js). */
import { setStatusTag } from './panel-surface.js';
import { SHADE_WORDS } from './vocabulary-shades.js';

const TAG = 'shades';
const tagged = new Map();      // panel id -> the plot that has the tag

/** Every panel that reads source `id`, also through a grouping made of it. */
function readersOf(sources, id, seen = new Set()) {
    for (const h of sources.handlesOf(id)) {
        if (!h.panelId || seen.has(h.panelId)) continue;
        seen.add(h.panelId);
        if (h.kind === 'grouping') readersOf(sources, h.panelId, seen);
    }
    return seen;
}

/** What holds back the image of the plot `host` stands in, on screen or not, whatever element it is drawn into: its shades may still change. */
export function shadesDue(sources, host) {
    const tile = host && host.closest && host.closest('.tile[data-tile-id]');
    return tile && sources.shadesSaid().some(([id, state]) => state === 'reading' && readersOf(sources, id).has(tile.dataset.tileId)) ? [SHADE_WORDS.work] : [];
}

/** Put the line at the plots that need it now, and take it from the others. */
export function paintShadeTags(sources) {
    const want = new Map();
    for (const [id, state] of sources.shadesSaid()) for (const panel of readersOf(sources, id)) if (want.get(panel) !== 'reading') want.set(panel, state);
    for (const [panel, plot] of [...tagged]) if (!want.has(panel)) { setStatusTag(plot, TAG, null); tagged.delete(panel); }
    for (const [panel, state] of want) {
        const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(panel)}"]`);
        const plot = tile && tile.querySelector('.js-plotly-plot');
        if (!plot) continue;
        const words = SHADE_WORDS[state];
        setStatusTag(plot, TAG, { text: words.tag, title: words.text, severity: state === 'shown' ? 'notice' : 'info', pop: { text: words.text } });
        tagged.set(panel, plot);
    }
}
