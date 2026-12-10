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
 * @param {{fixed: boolean, unticked: number, onMode: (fixed: boolean) => void}} [o.mode] - the choice's mode (Amendment 3b/3c): `fixed` is Start unticked,
 *   `unticked` the present levels not ticked; given, the list ends with the New levels control and a fixed list pins its line above the list
 * @param {{rows: Object[], onForget: (row: Object) => void, onForgetAll: (rows: Object[]) => void}} [o.absent] - the remembered levels the dataset lacks
 *   (`levelAbsentBlock`): given and not empty, the block "Not in this dataset" follows the list
 * @returns {HTMLElement[]} the search field, the list, the "showing n of m" line, the extra rows and the buttons, in that order
 */
export function levelList({ el, prefix, label, shown, rows, searchable, long, search, onSearch, empties, words, onTick, onOpenGrouping, actions, extra = [], mode = null, absent = null }) {
    const p = (name) => `${prefix}-${name}`;
    let offHeading = false;
    const list = el('ul', { class: p('levels__list'), role: 'list', aria: { label } }, shown.rows.flatMap((r) => {
        const head = [];
        // the groups turned off in the grouping come last, under a heading with the way to its list
        if (r.off && !offHeading) {
            offHeading = true;
            head.push(el('li', { class: p('levels__off-head'), role: 'presentation' },
                el('span', { text: words.offHeading(r.offIn) }),
                el('button', { type: 'button', class: `btn btn-sm btn-link ${p('levels__open')}`, data: { action: 'open-grouping' }, on: { click: () => onOpenGrouping() } }, words.openGrouping)));
        }
        const li = el('li', { class: `${p('level')}${r.empty ? ` ${p('level--empty')}` : ''}${r.off ? ` ${p('level--off')}` : ''}`, data: { id: r.id } });
        const name = el('span', { class: p('level__label'), text: r.label });
        const n = el('span', { class: p('level__n'), text: r.n === null ? '' : Number(r.n).toLocaleString('en-US') });
        if (r.tickable) {
            const box = el('input', { type: 'checkbox', checked: r.ticked, aria: { label: r.label } });
            box.addEventListener('change', () => onTick(r, box.checked));
            li.append(el('label', { class: p('level__tick') }, box, name), n);
        } else {
            li.append(name, n);
        }
        return [...head, li];
    }));
    // a long list: a search field and the first rows (UX 4.2); the tick buttons still act on all
    const isLong = searchable && rows.length > long;
    const field = isLong ? el('input', { type: 'search', class: `form-control form-control-sm ${p('levels__search')}`, value: search || '',
        placeholder: words.searchPlaceholder, aria: { label: words.searchPlaceholder }, on: { input: (e) => onSearch(e.target.value) } }) : null;
    const more = shown.limited ? el('small', { class: `${p('levels__more')} az-pop-help`, role: 'status', text: words.showing(shown.rows.length, shown.total) }) : null;
    return [
        ...(field ? [field] : []),
        ...(mode && mode.fixed ? [pinnedLine(el, p, mode)] : []),
        list,
        ...(more ? [more] : []),
        ...(absent && absent.rows.length ? [levelAbsentBlock({ el, prefix, ...absent })] : []),
        ...extra,
        el('div', { class: `${p('levels__actions')} az-pop-buttons` },
            el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', on: { click: () => actions.tickAll() } }, 'Tick all'),
            el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary', on: { click: () => actions.tickNone() } }, 'Tick none'),
            ...(empties ? [el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary ${p('untick-empty')}`, title: words.untickEmptyTitle,
                on: { click: () => actions.untickEmpty() } }, words.untickEmpty)] : [])),
        ...(mode ? [modeControl(el, p, mode)] : [])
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
    return el('div', { class: p('levels__pinned'), role: 'note' }, el('span', { class: p('levels__pin'), aria: { hidden: 'true' }, text: '\u2691 ' }),
        el('strong', { text: mode.unticked > 0 ? MODE_WORDS.pinnedLeft(mode.unticked) : MODE_WORDS.pinned }));
}

/** New levels [Start ticked | Start unticked]: a radio group of two (one tab stop, the arrows move and select), with a help line for the one selected. */
function modeControl(el, p, mode) {
    const seg = [[false, MODE_WORDS.ticked], [true, MODE_WORDS.unticked]];
    const group = el('div', { role: 'radiogroup', class: `az-seg ${p('levels__mode')}`, aria: { label: MODE_WORDS.label } });
    const buttons = seg.map(([fixed, text], i) => {
        const on = mode.fixed === fixed;
        const b = el('button', { type: 'button', role: 'radio', class: 'az-seg__btn', tabindex: on ? '0' : '-1', aria: { checked: on ? 'true' : 'false' }, data: { fixed: String(fixed) },
            on: { click: () => { if (!on) mode.onMode(fixed); },
                keydown: (e) => {
                    const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
                    if (!step) return;
                    if (e.preventDefault) e.preventDefault();
                    const to = seg[(i + step + seg.length) % seg.length][0];
                    if (to !== mode.fixed) mode.onMode(to);
                } } }, text);
        return b;
    });
    group.append(...buttons);
    return el('div', { class: p('levels__new') }, el('span', { class: p('levels__new-label'), text: MODE_WORDS.label }), group,
        el('small', { class: `${p('levels__mode-help')} az-pop-help`, text: mode.fixed ? MODE_WORDS.helpUnticked : MODE_WORDS.helpTicked }));
}

/** The pinned line of a fixed list ("Fixed list: new levels start unticked"), for a surface that draws its own list (the factor editor). */
export function levelPinnedLine({ el, prefix, mode }) {
    return pinnedLine(el, (name) => `${prefix}-${name}`, mode);
}

/** The New levels control, for a surface that draws its own list. */
export function levelModeControl({ el, prefix, mode }) {
    return modeControl(el, (name) => `${prefix}-${name}`, mode);
}

/** The words of the block of remembered levels the dataset lacks, the same on every surface. */
// export-unused-ok: the Node test (level-list.test.mjs) reads the wording
export const ABSENT_WORDS = Object.freeze({
    heading: (n) => `Not in this dataset (${n})`,
    forgetAll: 'Forget all',
    forgetAllTitle: 'Remove them all from this list, with their names and colors. If one returns it starts as any new level.',
    disabledTitle: 'Not in this dataset. It keeps its tick if it returns.',
    state: (ticked) => (ticked ? 'ticked, not in this dataset' : 'unticked, not in this dataset'),
    forget: (name) => `Forget ${name}`,
    forgetTitle: "Remove it from this list, with its name and color. If it returns it starts as any new level.",
    collapseAbove: 10
});

/**
 * "Not in this dataset (n)": the levels the list remembers that the data lacks (Amendment 3, F4 and H6), after the list. Rows are greyed, show the
 * stored name (with "was:" the default), the state they keep as a disabled box and in words, and no count; the x button of each is Forget <name>,
 * and Forget all in the heading (from 2 rows) does the same for every row. Above 10 rows the block is a collapsed details.
 * @param {{el: Function, prefix: string, rows: Array<{id: string, label: string, was: (string|null), ticked: boolean}>,
 *   onForget: (row: Object) => void, onForgetAll: (rows: Object[]) => void}} o
 */
export function levelAbsentBlock({ el, prefix, rows, onForget, onForgetAll }) {
    const p = (name) => `${prefix}-${name}`;
    const W = ABSENT_WORDS;
    const items = rows.map((r) => {
        const box = el('input', { type: 'checkbox', checked: r.ticked, disabled: true, aria: { label: r.label, disabled: 'true' }, title: W.disabledTitle });
        return el('li', { class: `${p('level')} ${p('level--absent')}`, data: { id: r.id, absent: 'true' } },
            el('label', { class: p('level__tick') }, box, el('span', { class: p('level__label'), text: r.label, title: r.was ? `Was: ${r.was}` : undefined })),
            el('span', { class: p('level__state'), text: W.state(r.ticked) }),
            el('button', { type: 'button', class: `btn btn-sm btn-link ${p('level__forget')}`, title: W.forgetTitle, aria: { label: W.forget(r.label) },
                data: { action: 'forget', id: r.id }, on: { click: () => onForget(r) } }, '\u00d7'));
    });
    const head = el('div', { class: p('levels__absent-head') },
        el('span', { class: p('levels__absent-title'), text: W.heading(rows.length) }),
        ...(rows.length >= 2 ? [el('button', { type: 'button', class: `btn btn-sm btn-link ${p('levels__forget-all')}`, title: W.forgetAllTitle,
            data: { action: 'forget-all' }, on: { click: () => onForgetAll(rows) } }, W.forgetAll)] : []));
    const list = el('ul', { class: p('levels__absent-list'), role: 'list', aria: { label: W.heading(rows.length) } }, items);
    if (rows.length > W.collapseAbove) {
        return el('details', { class: p('levels__absent'), data: { section: 'absent' } }, el('summary', {}, head), list);
    }
    return el('div', { class: p('levels__absent'), data: { section: 'absent' } }, head, list);
}
