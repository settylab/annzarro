/**
 * Choose levels of a Count Plot input (category-order UX 4.2, design-091-cgene-levels Amendments 2 to 3d): the shared levels list (ui/level-list.js),
 * the plot's own "Unticked levels" choice, the New levels control, and the remembered levels the data lacks.
 *
 * An input remembers every manual tick and untick (`unticked`, `ticked`, `fixed`, utils/plot-levels.js) and sends the server only the list that
 * applies: `unticked` by default (a level new to the data is drawn), `levels` in a fixed list. The rules of levels.js read a KEPT list, so the
 * state is turned into one (`keptOf`) and the rule's answer back into a change (`diffOf`, `change`). An older link's `levels` reads as a fixed list.
 * Over the input's limit (3d) the list is the column's names, read alone: only a fixed list of at most `cap` ticked levels can be kept.
 */
import { levelList } from '../../ui/level-list.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { levelState, keptOf, diffOf, change, swapTo, staleOf, forgetStale, withLevelState } from '../../utils/plot-levels.js';
import { LEVEL_LIMIT_WORDS as L } from '../../utils/level-limit-words.js';
import { countLevelRows, countTick, untickEmpty, emptyTicked, visibleLevelRows, isGroupingAxis, tickableOf, offOf } from './levels.js';
import { setRest } from '../cell-grouping/factors.js';

/** The input as the rules of levels.js read it: a kept list (`levels`) and the labels, without the three keys of the model they would read first. */
function asKept(p, kept) {
    const out = { ...p, levels: kept };
    delete out.ticked;
    delete out.unticked;
    delete out.fixed;
    return out;
}

const WORDS = Object.freeze({
    absent: Object.freeze({ heading: 'Not in this dataset', ticked: 'ticked, not in this dataset', unticked: 'unticked, not in this dataset' }),
    forgetStep: 'forget levels that are gone',
    swapFixed: 'new levels start unticked',
    swapDefault: 'new levels start ticked',
    listFailed: 'The levels of this column could not be read.',
    wait: 'Levels follow once the names are read.'
});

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
 * @returns {{list: Function, over: Function}} `list(field, p, info, labels)`: the list of an input the reply shows; `over(field, p, state, labels)`:
 *   the list of an input over its limit (`state`: panel's overOf)
 */
export function createLevelChooser({ el, id, search, set, refill, close, openGrouping, nameOf, otherText, long }) {
    const O = VOCABULARY.order;
    const words = { searchPlaceholder: O.searchLevels, showing: O.showing, offHeading: O.off.levelsHeading, openGrouping: O.off.openGrouping,
        untickEmpty: O.untickEmpty, untickEmptyTitle: O.untickEmptyTitle };
    const restRow = (field, p) => {
        const restName = `ccnt-rest-${id}-${field}`;
        const rest = (value, text) => el('label', { class: 'ccnt-rest-opt az-pop-check' },
            el('input', { type: 'radio', class: 'ccnt-rest', name: restName, value, checked: (p.rest === 'exclude') === (value === 'exclude'),
                on: { change: () => set(field, setRest(p, value), value === 'exclude' ? 'leave unticked levels out' : 'group unticked levels') } }), ` ${text}`);
        return el('div', { class: 'ccnt-rest-row az-pop-field az-pop-field--block', role: 'radiogroup', aria: { label: 'Unticked levels' } },
            el('span', { class: 'az-pop-field__label', text: 'Unticked levels' }),
            el('span', { class: 'az-pop-field__control az-pop-field__control--stack' }, rest('other', `Count as '${otherText(nameOf(p.source))}'`), rest('exclude', 'Leave out')));
    };
    const absent = (state, tickable, off, only) => staleOf(state, tickable, off).map((r) => ({ id: r.id, ticked: r.ticked })).filter((r) => !only || only(r));
    const commonList = (field, p, shown, rows, isGroup, empties, handlers, mode) => levelList({ el, prefix: 'ccnt', label: VOCABULARY.plural.level, shown, rows,
        searchable: isGroup, long, search: search.get(field) || '', empties, onSearch: (text) => { search.set(field, text); refill(field); }, words,
        onOpenGrouping: () => { close(field); openGrouping(p.source); }, extra: [restRow(field, p)], mode, ...handlers });
    return {
        list(field, p, info, labels) {
            const state = levelState(p);
            const tickable = tickableOf(info);
            const off = offOf(info);
            const kept = () => asKept(p, keptOf(tickable, state));
            const write = (kept, label) => set(field, withLevelState(p, change(state, tickable, diffOf(state, tickable, kept === undefined ? tickable : kept))), label);
            const rows = countLevelRows(kept(), info, labels);
            const isGroup = isGroupingAxis(info);
            const shown = isGroup ? visibleLevelRows(rows, search.get(field) || '') : { rows, total: rows.length, limited: false };
            return commonList(field, p, shown, rows, isGroup, isGroup ? emptyTicked(rows) : 0, {
                onTick: (r, on) => write(countTick(kept(), info, r.id, on).levels, `${on ? 'tick' : 'untick'} ${r.label}`),
                actions: { tickAll: () => set(field, withLevelState(p, change(state, tickable, { on: tickable })), 'tick all levels'),
                    tickNone: () => set(field, withLevelState(p, change(state, tickable, { off: tickable })), 'tick no level'),
                    untickEmpty: () => write(untickEmpty(kept(), info).levels, O.untickEmptyStep) }
            }, { fixed: state.fixed, unticked: tickable.length - keptOf(tickable, state).length,
                onMode: (fixed) => set(field, withLevelState(p, swapTo(state, tickable, fixed)), fixed ? WORDS.swapFixed : WORDS.swapDefault),
                absent: absent(state, tickable, off), absentWords: WORDS.absent,
                onForget: (gone) => set(field, withLevelState(p, forgetStale(state, tickable, off, [gone])), WORDS.forgetStep),
                onForgetAll: () => set(field, withLevelState(p, forgetStale(state, tickable, off)), WORDS.forgetStep) });
        },
        /** The list of an input over its limit: the column's names (read alone), the sentence, the cap on ticking, a fixed list that cannot be swapped. */
        over(field, p, { lim, check, listing }, labels) {
            if (!listing || listing.state === 'loading') return [el('small', { class: 'ccnt-levels__wait az-pop-help', text: WORDS.wait })];
            if (listing.state === 'failed') return [el('small', { class: 'ccnt-levels__wait az-pop-help', text: WORDS.listFailed })];
            const state = levelState(p);
            const present = listing.ids;
            const info = { levels: present, counts: present.map(() => null), categories: present };
            const names = new Map(present.map((pid, i) => [pid, listing.names[i]]));
            for (const [k, v] of labels) if (!names.has(k)) names.set(k, v);
            const kept = keptOf(present, state, lim);
            const rows = countLevelRows(asKept(p, kept), info, names);
            const shown = visibleLevelRows(rows, search.get(field) || '');
            const write = (list, label) => set(field, withLevelState(p, change(state, present, diffOf(state, present, list, lim), lim)), label);
            return [el('p', { class: 'ccnt-levels__over az-pop-help', text: check.tooMany ? L.tooManyTicked(nameOf(p.source), check.ticked, lim.cap) : L.tooMany(nameOf(p.source), lim.count, lim.cap) }),
                ...commonList(field, p, shown, rows, true, 0, {
                    onTick: (r, on) => write(countTick(asKept(p, kept), info, r.id, on).levels || [], `${on ? 'tick' : 'untick'} ${r.label}`),
                    actions: { tickAll: () => {}, tickNone: () => set(field, withLevelState(p, change(state, present, { off: present }, lim)), 'tick no level'), untickEmpty: () => {} }
                }, { fixed: true, unticked: 0, onMode: () => {}, over: { cap: lim.cap, ticked: check.ticked, reached: check.reached },
                    absent: absent(state, present, []), absentWords: WORDS.absent,
                    onForget: (gone) => set(field, withLevelState(p, forgetStale(state, present, [], [gone])), WORDS.forgetStep),
                    onForgetAll: () => set(field, withLevelState(p, forgetStale(state, present)), WORDS.forgetStep) })];
        }
    };
}
