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
 * @returns {HTMLElement[]} the search field, the list, the "showing n of m" line, the extra rows and the buttons, in that order
 */
export function levelList({ el, prefix, label, shown, rows, searchable, long, search, onSearch, empties, words, onTick, onOpenGrouping, actions, extra = [], mode = null }) {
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

/**
 * The remembered levels the source does not have now (Amendment 3c, H6): one help block with each level's remembered state as a disabled box, and
 * Forget, which removes them all. Class names follow `prefix` (`cgene-levels__stale`, `ccnt-levels__forget`, ...).
 * @param {{el: Function, prefix: string, stale: Array<{id: string, ticked: boolean}>, words: {text: (n: number) => string, ticked: string, unticked: string, forget: string}, onForget: () => void}} o
 * @returns {HTMLElement[]} the block, or none when nothing is remembered
 */
export function staleBlock({ el, prefix, stale, words, onForget }) {
    if (!stale.length) return [];
    return [el('div', { class: `${prefix}-levels__stale az-pop-help`, role: 'status' }, el('span', { text: words.text(stale.length) }),
        el('ul', { class: `${prefix}-levels__stale-list` }, stale.map((r) => el('li', { class: `${prefix}-levels__stale-row`, data: { id: r.id } },
            el('input', { type: 'checkbox', disabled: true, checked: r.ticked, aria: { label: r.id } }), ` ${r.id}: ${r.ticked ? words.ticked : words.unticked}`))), ' ',
        el('button', { type: 'button', class: `btn btn-sm btn-link ${prefix}-levels__forget`, on: { click: () => onForget() } }, words.forget))];
}
