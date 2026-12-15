/**
 * A set condition on a layer that follows the focused gene, as a plot's axis does. Stored on the set beside its source:
 * `follows: true` while it tracks the focus, `locked: true` once pinned. A set with neither (every set saved before this
 * existed) keeps the gene it holds, so an old link draws what it drew.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { ITEM_CHOOSER_WORDS } from '../../utils/vocabulary-item-chooser.js';

const W = VOCABULARY.countSets;

/** Whether the set is a layer condition that tracks the focused gene. */
export function followsFocus(set) {
    return !!set && set.follows === true && set.locked !== true && !!set.source && set.source.type === 'layer' && !!set.member && set.member.op !== undefined;
}

/** The lock a condition's editor starts from: pinned unless the set follows (a set without either key is an old, fixed one). */
export function lockedOfSet(set) {
    return !(set && set.follows === true && set.locked !== true);
}

/** The keys a stored condition carries for its lock: nothing for a source that is no layer. */
export function lockKeys(source, locked) {
    if (!source || source.type !== 'layer') return {};
    return locked ? { locked: true } : { follows: true };
}

/** The sets with every following condition on the focused gene; null when nothing changes (no focus leaves them as they were). */
export function followSets(sets, gene) {
    if (!Array.isArray(sets) || !gene) return null;
    let changed = false;
    const out = sets.map((set) => {
        if (!followsFocus(set) || set.source.column === gene) return set;
        changed = true;
        return { ...set, source: { ...set.source, column: gene } };
    });
    return changed ? out : null;
}

/** The source line of a layer set: "layer X (GENE003)", or "layer X: Focused gene (GENE003)" while it follows. */
export function layerSourceLine(set) {
    const s = set.source;
    if (followsFocus(set)) return `${W.sourceLine(W.sourceTypes.layer, s.key)}: ${ITEM_CHOOSER_WORDS.followedGene(s.column || '')}`;
    return W.sourceLine(W.sourceTypes.layer, s.column ? `${s.key} (${s.column})` : s.key);
}
