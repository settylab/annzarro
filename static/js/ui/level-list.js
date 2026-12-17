/**
 * The levels list of a "Choose levels" pop-over (category-order UX 4.2), as the Count Plot's X input has it, lifted out of that panel's
 * closure so the Cell-Gene Plot's Groups row can show the same list: a tick list with each level's cells, a search above LONG rows, the
 * groups that are off in their grouping listed apart under a heading with the way to that grouping, then Tick all, Tick none and
 * Untick empty groups. The panel owns what a tick does and which rows there are (utils-level rules of the Count Plot's levels.js); this owns the markup.
 *
 * `prefix` names the classes (`ccnt` gives `ccnt-levels__list`, `ccnt-level`, `ccnt-level--off`, ...), so a panel keeps its own class names
 * and its tests and styles stay as they were. `extra` is a slot of rows between the list and the buttons (the Count Plot's "Unticked
 * levels" radio).
 */

import { LEVEL_LIMIT_WORDS as L } from '../utils/level-limit-words.js';

/**
 * @param {Object} o
 * @param {(tag: string, props?: Object, ...kids: any[]) => HTMLElement} o.el - the DOM helper (D.el)
 * @param {string} o.prefix - the class prefix, without the dash
 * @param {string} o.label - the list's accessible name
 * @param {{rows: Object[], total: number, limited: boolean}} o.shown - the rows to draw (visibleLevelRows)
 * @param {Object[]} o.rows - every row (the tick buttons act on all, and the search shows when the list is long)
 * @param {boolean} o.searchable - whether the list may be searched (a grouping's list)
 * @param {number} o.long - more rows than this show the search field
 * @param {string} o.search - the search text now
 * @param {(text: string) => void} o.onSearch - the text changed: the panel draws the list again and returns the focus to the field
 * @param {number} o.empties - how many ticked groups have 0 cells (Untick empty groups is offered when above 0)
 * @param {{searchPlaceholder: string, showing: Function, offHeading: Function, openGrouping: string, untickEmpty: string, untickEmptyTitle: string}} o.words
 * @param {(row: Object, on: boolean) => void} o.onTick
 * @param {() => void} o.onOpenGrouping
 * @param {{tickAll: () => void, tickNone: () => void, untickEmpty: () => void}} o.actions
 * @param {HTMLElement[]} [o.extra]
 * @param {{fixed: boolean, unticked: number, onMode: (fixed: boolean) => void, over?: {cap: number, ticked: number}, absent?: Array<{id: string, label?: string, ticked: boolean}>,
 *   onForget?: (id: string) => void, onForgetAll?: () => void, absentWords?: {heading: string, ticked: string, unticked: string}}} [o.mode] - the choice's mode (Amendment 3b/3c): `fixed` is Start unticked,
 *   `unticked` the present levels not ticked; `over` (Amendment 3d: the source is over its limit) forces the fixed list, disables Tick all, the control and the boxes
 *   once `cap` are ticked, and shows the counter; `absent` the remembered levels the data lacks, in the "Not in this dataset" block; given, the list ends with the New levels control and a fixed list pins its line above the list
 * @returns {HTMLElement[]} the search field, the list, the "showing n of m" line, the extra rows and the buttons, in that order
 */
export function levelList({ el, prefix, label, shown, rows, searchable, long, search, onSearch, empties, words, onTick, onOpenGrouping, actions, extra = [], mode = null }) {
    const p = (name) => `${prefix}-${name}`;
    const s = (name) => `${p(name)} az-${name}`;   // the panel's class and the shared one (static/css/level-list.css)
    let offHeading = false;
    const list = el('ul', { class: s('levels__list'), role: 'list', aria: { label } }, shown.rows.flatMap((r) => {
        const head = [];
        // the groups turned off in the grouping come last, under a heading with the way to its list
        if (r.off && !offHeading) {
            offHeading = true;
            head.push(el('li', { class: p('levels__off-head'), role: 'presentation' },
                el('span', { text: words.offHeading(r.offIn) }),
                el('button', { type: 'button', class: `btn btn-sm btn-link ${p('levels__open')}`, data: { action: 'open-grouping' }, on: { click: () => onOpenGrouping() } }, words.openGrouping)));
        }
        const li = el('li', { class: `${s('level')}${r.empty ? ` ${s('level--empty')}` : ''}${r.off ? ` ${s('level--off')}` : ''}`, data: { id: r.id } });
        const name = el('span', { class: s('level__label'), text: r.label });
        const n = el('span', { class: s('level__n'), text: r.n === null ? '' : Number(r.n).toLocaleString('en-US') });
        if (r.tickable) {
            const capped = !!(mode && mode.over && mode.over.reached && !r.ticked);      // over the limit and the cap is reached: no more can be ticked
            const box = el('input', { type: 'checkbox', checked: r.ticked, disabled: capped, title: capped ? L.capReached(mode.over.cap) : undefined, aria: { label: r.label } });
            box.addEventListener('change', () => onTick(r, box.checked));
            li.append(el('label', { class: s('level__tick') }, box, name), n);
        } else {
            li.append(name, n);
        }
        return [...head, li];
    }));
    // a long list: a search field and the first rows (UX 4.2); the tick buttons still act on all
    const isLong = searchable && rows.length > long;
    const field = isLong ? el('input', { type: 'search', class: `form-control form-control-sm az-levels__search ${p('levels__search')}`, value: search || '',
        placeholder: words.searchPlaceholder, aria: { label: words.searchPlaceholder }, data: mode && mode.over ? { focus: 'first' } : undefined,
        on: { input: (e) => onSearch(e.target.value) } }) : null;
    const more = shown.limited ? el('small', { class: `${s('levels__more')} az-pop-help`, role: 'status', text: words.showing(shown.rows.length, shown.total) }) : null;
    return [
        ...(field ? [field] : []),
        ...(mode && (mode.fixed || mode.over) ? [pinnedLine(el, p, mode)] : []),
        list,
        ...(more ? [more] : []),
        ...extra,
        el('div', { class: `${s('levels__actions')} az-pop-buttons` },
            el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', disabled: !!(mode && mode.over), title: mode && mode.over ? L.tickAllOver(mode.over.cap) : undefined,
                on: { click: () => actions.tickAll() } }, 'Tick all'),
            el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', on: { click: () => actions.tickNone() } }, 'Tick none'),
            ...(empties ? [el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary ${p('untick-empty')}`, title: words.untickEmptyTitle,
                on: { click: () => actions.untickEmpty() } }, words.untickEmpty)] : [])),
        ...(mode ? [modeControl(el, p, mode)] : []),
        ...(mode && mode.absent && mode.absent.length ? [absentBlock(el, p, mode)] : [])
    ];
}

/** The one wording of the New levels control, the same on every surface that has it. */
const MODE_WORDS = Object.freeze({
    label: 'New levels',
    ticked: 'Start ticked',
    unticked: 'Start unticked',
    helpTicked: 'Levels that appear later are drawn. The unticked ones are remembered.',
    helpUnticked: 'Only the ticked levels are kept. Levels that appear later stay out until you tick them.',
    pinned: 'Fixed list: new levels start unticked',
    pinnedLeft: (n) => `Fixed list: ${n === 1 ? '1 level of this dataset is' : `${n} levels of this dataset are`} not ticked`
});

function pinnedLine(el, p, mode) {
    const over = mode.over;
    const text = over ? L.required(over.cap) : mode.unticked > 0 ? MODE_WORDS.pinnedLeft(mode.unticked) : MODE_WORDS.pinned;
    return el('div', { class: p('levels__pinned'), role: 'note' }, el('span', { class: p('levels__pin'), aria: { hidden: 'true' }, text: '\u2691 ' }), el('strong', { text }),
        ...(over ? [el('span', { class: p('levels__counter'), text: ` ${L.counter(over.ticked, over.cap)}` })] : []));
}

/**
 * The remembered levels the data lacks (H6), of both sets: each with its state as a disabled box, "ticked, not in this dataset" or "unticked, ...",
 * a Forget button, and Forget all. The same in both modes.
 */
function absentBlock(el, p, mode) {
    const w = mode.absentWords || { heading: 'Not in this dataset', ticked: 'ticked, not in this dataset', unticked: 'unticked, not in this dataset' };
    const head = el('strong', { class: p('levels__absent-head'), text: `${w.heading} (${mode.absent.length})` });
    const rows = el('ul', { class: p('levels__absent-list'), role: 'list' }, mode.absent.map((r) => el('li', { class: p('levels__absent-row'), data: { id: r.id } },
        el('input', { type: 'checkbox', disabled: true, checked: r.ticked, aria: { label: r.label || r.id } }),
        el('span', { class: p('levels__absent-label'), text: ` ${r.label || r.id}: ${r.ticked ? w.ticked : w.unticked}` }),
        el('button', { type: 'button', class: `btn btn-sm btn-link ${p('levels__forget')}`, aria: { label: `Forget ${r.label || r.id}` }, on: { click: () => mode.onForget(r.id) } }, '\u00d7'))));
    // Forget all only from two rows; above ten rows the block is a collapsed details (Amendment 3, F4)
    const all = mode.absent.length >= 2 ? [el('button', { type: 'button', class: `btn btn-sm btn-link ${p('levels__forget-all')}`, on: { click: () => mode.onForgetAll() } }, 'Forget all')] : [];
    if (mode.absent.length > 10) return el('details', { class: p('levels__absent'), aria: { label: w.heading } }, el('summary', {}, head), rows, ...all);
    return el('div', { class: p('levels__absent'), role: 'group', aria: { label: w.heading } }, head, rows, ...all);
}

/** New levels [Start ticked | Start unticked]: a radio group of two (one tab stop, the arrows move and select), with a help line for the one selected. */
function modeControl(el, p, mode) {
    const seg = [[false, MODE_WORDS.ticked], [true, MODE_WORDS.unticked]];
    const fixedNow = !!(mode.fixed || mode.over);
    const group = el('div', { role: 'radiogroup', class: `az-seg ${p('levels__mode')}`, aria: { label: MODE_WORDS.label } });
    const buttons = seg.map(([fixed, text], i) => {
        const on = fixedNow === fixed;
        const b = el('button', { type: 'button', role: 'radio', class: 'az-seg__btn', tabindex: on ? '0' : '-1', disabled: !!mode.over, aria: { checked: on ? 'true' : 'false', ...(mode.over ? { disabled: 'true' } : {}) }, data: { fixed: String(fixed) },
            on: { click: () => { if (!on && !mode.over) mode.onMode(fixed); },
                keydown: (e) => {
                    const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
                    if (!step || mode.over) return;
                    if (e.preventDefault) e.preventDefault();
                    const to = seg[(i + step + seg.length) % seg.length][0];
                    if (to !== fixedNow) mode.onMode(to);
                } } }, text);
        return b;
    });
    group.append(...buttons);
    return el('div', { class: p('levels__new') }, el('span', { class: p('levels__new-label'), text: MODE_WORDS.label }), group,
        el('small', { class: `${p('levels__mode-help')} az-pop-help`, text: mode.over ? L.modeOver : fixedNow ? MODE_WORDS.helpUnticked : MODE_WORDS.helpTicked }));
}

/** The pinned line of a fixed (or over-limit) list, for a surface that draws its own list (the factor editor); `mode` as `levelList` takes it. */
export function levelPinnedLine({ el, prefix, mode }) {
    return pinnedLine(el, (name) => `${prefix}-${name}`, mode);
}

/** The New levels control, for a surface that draws its own list. */
export function levelModeControl({ el, prefix, mode }) {
    return modeControl(el, (name) => `${prefix}-${name}`, mode);
}

/** The block "Not in this dataset" of `mode.absent`, for a surface that draws its own list. */
export function levelAbsentBlock({ el, prefix, mode }) {
    return absentBlock(el, (name) => `${prefix}-${name}`, mode);
}
