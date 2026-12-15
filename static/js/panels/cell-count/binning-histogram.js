/**
 * The distribution a count plot's binning editor draws (design "one binning editor" section 4, answer 4): fetched when the
 * editor opens, as a light request for the input alone (a grouping of that one input, with its histogram asked), never the
 * grid. The histogram depends on the source and on whose cells it counts (the cells shown, or all), not on the method or the
 * bins, so choosing another method or moving a threshold asks nothing again.
 */
import { GROUPING } from '../../utils/group-sources.js';
import { stableStringify } from '../../utils/url-history.js';

/**
 * @param {Object} o
 * @param {string} o.panelId
 * @param {string} o.id - the id of this source in the page's group sources (`axis:<panel>#bins`, read through the panel's `axisSource('bins')`)
 * @param {() => Object} o.groupSources - the page's group sources
 * @param {() => boolean} o.visible
 * @param {() => string} o.title
 * @param {() => void} o.repaint - the controls are drawn again: a histogram came
 */
export function createBinsHistogram({ panelId, id, groupSources, visible, title, repaint }) {
    let source = null;          // {version, partitionings: [{source, binning}], key}
    let handle = null;
    let held = null;            // {key, histogram}

    function take(snap) {
        const reply = snap && snap.state === 'ready' && snap.values && snap.values.reply;
        const part = reply && reply.partitionings && reply.partitionings[0];
        const histogram = part && part.histogram ? part.histogram : null;
        if (!source || !histogram || (held && held.key === source.key && held.histogram === histogram)) return;
        held = { key: source.key, histogram };
        repaint();
    }

    return {
        /** This input as a source of groups: its column alone, cut as the plot cuts it, whose cells the edges come from. */
        source: () => (source ? { title: title(), kind: 'count', recipe: () => source, shape: GROUPING } : null),
        /**
         * The histogram of an input, or null while it comes. Asks for it on the first call (the editor is open); called while
         * the controls paint, so it never paints itself.
         * @param {?Object} p - the stored input
         * @returns {?Object}
         */
        of(p) {
            if (!p) return null;
            const from = p.binning && p.binning.method !== 'manual' && p.binning.edges_from === 'all' ? 'all' : 'shown';
            const key = stableStringify({ source: p.source, from });
            if (!source || source.key !== key) {
                // the engine's own histogram does not depend on the method: equal width stands for every one (a zero bin, a range and
                // `outside` are the plot's, and a grouping refuses `exclude`)
                source = { version: 1, partitionings: [{ source: p.source, binning: { method: 'equal_width', edges_from: from } }], key };
                if (handle) groupSources().sources.sourceChanged(id);
                else {
                    handle = groupSources().sources.watch(id, {
                        consumer: { kind: 'inspect', role: 'bins', panelId }, option: { histograms: [0] }, visible,
                        onChange: take
                    });
                }
                take(handle.read());
            }
            return held && held.key === key ? held.histogram : null;
        },
        release() {
            if (handle) handle.release();
            handle = source = held = null;
        }
    };
}
