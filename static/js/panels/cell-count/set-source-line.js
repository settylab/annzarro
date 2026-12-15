/**
 * What a set reads from, as its row says it: the source's type and its name ("obs cell_type", "table Cell Table 1", "grouping Grouping 1").
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { sourceTitleOf } from '../../utils/group-host.js';
import { layerSourceLine } from './set-follow.js';
import { TABLE_SOURCE, GROUP_SOURCE, SCORE_SOURCE } from '../cell-grouping/factors.js';

const W = VOCABULARY.countSets;

/** What a set reads from, as its row says it: the source's type and its name ("obs cell_type", "table Cell Table 1", "grouping Grouping 1"). */
export function sourceLineOf(set) {
    const T = W.sourceTypes;
    const s = set.source || {};
    if (s.type === TABLE_SOURCE) return W.sourceLine(T.table, sourceTitleOf(s) || s.key);
    if (s.type === GROUP_SOURCE) return W.sourceLine(T.grouping, sourceTitleOf(s) || s.key);
    if (s.type === SCORE_SOURCE) return W.sourceLine(T.score, sourceTitleOf(s) || s.key);
    if (s.type === 'obs') return W.sourceLine(T.obs, s.key);
    if (s.type === 'obsp') return W.sourceLine(T.obsp, s.column ? `${s.key} (${s.column})` : s.key);
    if (s.type === 'layer') return layerSourceLine(set);
    return W.sourceLine(s.type || '', s.key || '');
}
