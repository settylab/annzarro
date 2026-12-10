/**
 * Choose levels of a Count Plot input (category-order UX 4.2, design-091-cgene-levels Amendments 2 to 3c): the shared levels list (ui/level-list.js),
 * the plot's own "Unticked levels" choice, the New levels control, and the remembered levels the dataset lacks.
 *
 * An input remembers every manual tick and untick (`unticked`, `ticked`, `fixed`, utils/plot-levels.js) and sends the server only the list that
 * applies: `unticked` by default (a level new to the data is drawn), `levels` in a fixed list. The rules of levels.js read a KEPT list, so the
 * state is turned into one (`keptOf`) and the rule's answer back into a change (`diffOf`, `change`). An older link's `levels` reads as a fixed list.
 */
import { levelList, staleBlock } from '../../ui/level-list.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { levelState, keptOf, diffOf, change, swapTo, staleOf, forgetStale, withLevelState } from '../../utils/plot-levels.js';
import { countLevelRows, countTick, untickEmpty, emptyTicked, visibleLevelRows, isGroupingAxis, tickableOf, offOf } from './levels.js';
import { setRest } from '../cell-grouping/factors.js';

const WORDS = Object.freeze({
    stale: (n) => `${n === 1 ? '1 remembered level is' : `${n} remembered levels are`} not in this dataset. ${n === 1 ? 'It applies' : 'They apply'} again if ${n === 1 ? 'it returns' : 'they return'}.`,
    ticked: 'ticked, not in this dataset',
    unticked: 'unticked, not in this dataset',
    forget: 'Forget them',
    forgetStep: 'forget levels that are gone',
    swapFixed: 'new levels start unticked',
    swapDefault: 'new levels start ticked'
});

/** The words of the link: the fixed list is said on it. */
export const chooseLinkText = (p, base) => (levelState(p).fixed ? `${base} (fixed list)` : base);

/**
 * @param {Object} env
 * @param {Function} env.el - the DOM helper
 * @param {string} env.id - the panel's id (names the radio group)
 * @param {Map<string, string>} env.search - each input's search text of a long list
 * @param {(field: string, next: Object, label: string) => void} env.set - commit the input
 * @param {(field: string) => void} env.refill - draw the open pop-over again, focus kept
 * @param {(field: string) => void} env.close - close the input's pop-over
 * @param {(source: Object) => void} env.openGrouping
 * @param {(source: Object) => string} env.nameOf - the source's name
 * @param {(other: string) => string} env.otherText - the "Other" level's name for the radio
 * @returns {(field: string, p: Object, info: Object, labels: Map<string, string>) => HTMLElement[]}
 */
export function createLevelChooser({ el, id, search, set, refill, close, openGrouping, nameOf, otherText, long }) {
    const O = VOCABULARY.order;
    return (field, p, info, labels) => {
        const state = levelState(p);
        const tickable = tickableOf(info);
        const off = offOf(info);
        const asKept = () => ({ ...p, levels: keptOf(tickable, state) });
        const write = (kept, label) => set(field, withLevelState(p, change(state, tickable, diffOf(state, tickable, kept === undefined ? tickable : kept))), label);
        const rows = countLevelRows(asKept(), info, labels);
        const isGroup = isGroupingAxis(info);
        const shown = isGroup ? visibleLevelRows(rows, search.get(field) || '') : { rows, total: rows.length, limited: false };
        const restName = `ccnt-rest-${id}-${field}`;
        const rest = (value, text) => el('label', { class: 'ccnt-rest-opt az-pop-check' },
            el('input', { type: 'radio', class: 'ccnt-rest', name: restName, value, checked: (p.rest === 'exclude') === (value === 'exclude'),
                on: { change: () => set(field, setRest(p, value), value === 'exclude' ? 'leave unticked levels out' : 'group unticked levels') } }), ` ${text}`);
        const kept = keptOf(tickable, state);
        return [
            // the list itself is the shared one (ui/level-list.js); the "Unticked levels" radio is this plot's own and goes in its slot
            ...levelList({ el, prefix: 'ccnt', label: VOCABULARY.plural.level, shown, rows, searchable: isGroup, long, search: search.get(field) || '',
                empties: isGroup ? emptyTicked(rows) : 0,
                onSearch: (text) => { search.set(field, text); refill(field); },
                words: { searchPlaceholder: O.searchLevels, showing: O.showing, offHeading: O.off.levelsHeading, openGrouping: O.off.openGrouping,
                    untickEmpty: O.untickEmpty, untickEmptyTitle: O.untickEmptyTitle },
                onTick: (r, on) => write(countTick(asKept(), info, r.id, on).levels, `${on ? 'tick' : 'untick'} ${r.label}`),
                onOpenGrouping: () => { close(field); openGrouping(p.source); },
                actions: { tickAll: () => set(field, withLevelState(p, change(state, tickable, { on: tickable })), 'tick all levels'),
                    tickNone: () => set(field, withLevelState(p, change(state, tickable, { off: tickable })), 'tick no level'),
                    untickEmpty: () => write(untickEmpty(asKept(), info).levels, O.untickEmptyStep) },
                extra: [el('div', { class: 'ccnt-rest-row az-pop-field az-pop-field--block', role: 'radiogroup', aria: { label: 'Unticked levels' } },
                    el('span', { class: 'az-pop-field__label', text: 'Unticked levels' }),
                    el('span', { class: 'az-pop-field__control az-pop-field__control--stack' }, rest('other', `Count as '${otherText(nameOf(p.source))}'`), rest('exclude', 'Leave out')))],
                mode: { fixed: state.fixed, unticked: tickable.length - kept.length,
                    onMode: (fixed) => set(field, withLevelState(p, swapTo(state, tickable, fixed)), fixed ? WORDS.swapFixed : WORDS.swapDefault) } }),
            ...staleBlock({ el, prefix: 'ccnt', stale: staleOf(state, tickable, off), onForget: () => set(field, withLevelState(p, forgetStale(state, tickable, off)), WORDS.forgetStep),
                words: { text: WORDS.stale, ticked: WORDS.ticked, unticked: WORDS.unticked, forget: WORDS.forget } })
        ];
    };
}
