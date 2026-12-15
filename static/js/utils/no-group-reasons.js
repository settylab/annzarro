/**
 * Why cells are in no group of a grouping, in the grouping's own words: each factor that leaves cells out (its levels' cells
 * fall short of the cells shown), and the hidden small groups. The Cell Grouping's status and details read it, and so does the
 * Cell Count Plot's strip for a grouping used as an input. Pure.
 */
import { VOCABULARY } from './vocabulary.js';

const W = VOCABULARY.word;
const P = VOCABULARY.phrase;
const fmt = (n) => Number(n).toLocaleString('en-US');
const plural = (n, one, many) => (n === 1 ? one : many);

/** What a factor is, for its reason: a cell table's two levels, a number's bins, or a category's levels. */
const kindOf = (p) => (p.source.type === 'table' ? 'table' : p.binning ? 'binned' : 'categorical');

/**
 * Why cells are in no group: each factor that leaves cells out (its levels' cells fall short of the cells shown), and
 * the hidden small groups. A cell may be left out by more than one factor, so the lines are not a sum.
 * @param {Object} recipe
 * @param {Object} reply - as the group store reads it (levels with their counts apart)
 * @param {(i: number) => string} nameOf - the short name of factor i's source (a table's title)
 * @returns {string[]}
 */
export function noGroupReasons(recipe, reply, nameOf) {
    const out = [];
    const shown = Number(reply.n_shown) || 0;
    recipe.partitionings.forEach((p, i) => {
        if (p.rest !== 'exclude') return;
        const info = reply.partitionings && reply.partitionings[i];
        if (!info || !Array.isArray(info.counts)) return;
        const counted = info.counts.reduce((sum, n) => sum + (typeof n === 'number' ? n : 0), 0);
        // edges within the kept cells: the factor gave no level to the cells an earlier factor left out, so those are not
        // its own; its cells with no value are what it counted itself
        const n = info.edges_within === 'kept' ? (Number(info.n_no_value) || 0) : shown - counted;
        if (n <= 0) return;
        const kind = kindOf(p);
        const name = nameOf(i);
        out.push(kind === 'table' ? `${fmt(n)} are ${P.notInTable(name)}`
            : kind === 'binned' ? `${fmt(n)} have ${W.noValue} for ${name}`
                : `${fmt(n)} are in no ticked ${W.level} of ${name}`);
    });
    const small = reply.small;
    if (small && small.mode === 'hide' && small.n_small > 0) {
        const n = small.n_small;
        const cells = small.n_cells > 0 ? `: ${fmt(small.n_cells)} cells` : '';
        out.push(`${n} ${plural(n, W.smallGroup, `${W.smallGroup}s`)} (under ${small.threshold} cells) ${plural(n, 'is', 'are')} hidden${cells}`);
    }
    return out;
}
