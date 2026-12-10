/**
 * Choose levels on the Cell-Gene Plot's Groups row (design-091-cgene-levels): one link, **Choose levels ▾**, beside the Groups selects; its pop-over
 * holds the levels list (the Count Plot's, ui/level-list.js: ticks with counts, a search above 200 rows, the groups the grouping turned off apart,
 * Tick all, Tick none, Untick empty groups) and, under Names and order, **Edit names and order…**.
 *
 * The plot remembers every manual tick and untick (`cellAxis.unticked`, `ticked`, `fixed`, utils/plot-levels.js); the New levels control says what a
 * group in neither does. The Count Plot's rules (cell-count/levels.js) read a kept list: `keptOf` and `diffOf` convert, and remembered ids the
 * grouping lacks stay through every change.
 */
import { createPopover } from '../../ui/popover.js';
import { levelList } from '../../ui/level-list.js';
import { orderSection } from '../../ui/order-section.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { RESERVED } from '../../utils/level-id.js';
import { levelInfo, keptOf, diffOf, change, swapTo, staleOf, forgetStale, levelState, groupId, checkOf, limitOf } from '../../utils/plot-levels.js';
import { LEVEL_LIMIT_WORDS as L, chooseLinkText } from '../../utils/level-limit-words.js';
import { countLevelRows, countTick, untickEmpty, emptyTicked, visibleLevelRows, isGroupingAxis } from '../cell-count/levels.js';
import { LEVELS_WORDS as W } from './levels-words.js';

const O = VOCABULARY.order;
/** More groups than this and the list has a search field. */
const LONG = 200;

/**
 * @param {Object} o
 * @param {Object} o.D - the page's DOM helper (D.el)
 * @param {() => {name: string, reply: ?{groups: Array}, ord: ?Object, names: ?string[], grouping: ?{id: string, title: string, status: ?Object}, column: ?string,
 *   axis: ?Object, lim: ?Object, listing: ?{state: string, ids: string[], names: string[]}}} o.model - the Groups row now; `reply` null while the groups are not read
 * @param {{set: (state: {unticked: string[], ticked: string[], fixed: boolean}, label: string, said?: string) => void, openGrouping: (id: string) => void, makeGrouping: () => void}} o.on
 * @returns {{element: HTMLElement, notice: HTMLElement, paint: (shown: boolean) => void, isOpen: () => boolean, open: () => void, destroy: () => void}}
 */
export function createChooseLevels({ D, model, on }) {
    const { el } = D;
    const link = el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-choose', hidden: true }, W.link);
    const noticeText = el('span', { class: 'cgene-inactive__text' });
    const noticeGo = el('button', { type: 'button', class: 'btn btn-sm btn-outline-warning cgene-inactive__go' }, L.linkWarn);
    const notice = el('div', { class: 'cgene-inactive', role: 'status', hidden: true }, noticeText, ' ', noticeGo);
    let focusFirst = false;
    let body = null;
    let ctl = null;
    let search = '';
    let shownName = '';
    const pop = createPopover({
        anchor: link, name: 'cgene-levels', wide: true, title: '',
        render: (host, control) => {
            body = host;
            ctl = control;
            search = '';
            focusFirst = true;
            fill();
            return () => { body = null; ctl = null; };
        }
    });

    /** The rows and the lists the rules read, from the reply: the tickable ids in the grouping's order. */
    function read(m) {
        const info = levelInfo(m.reply.groups, m.ord, m.grouping ? m.grouping.title : '');
        const defaults = new Map();
        m.reply.groups.forEach((g, i) => defaults.set(groupId(g.key), (m.names && m.names[i]) || groupId(g.key)));
        if (m.ord && Array.isArray(m.ord.all)) for (const g of m.ord.all) if (!defaults.has(groupId(g.key))) defaults.set(groupId(g.key), g.name || groupId(g.key));
        const off = new Set(info.off || []);
        const reserved = new Set([RESERVED.other, RESERVED.na, RESERVED.small]);
        const tickable = isGroupingAxis(info) ? info.order.filter((id) => !reserved.has(id) && !off.has(id)) : info.categories;
        return { info, defaults, tickable, off: info.off || [] };
    }

    function section(title, ...kids) {
        return el('details', { class: 'az-pop-section', open: true }, el('summary', { class: 'az-pop-section__title', text: title }), el('div', { class: 'az-pop-section__body' }, ...kids));
    }

    function levelsPart(m) {
        if (m.lim && m.lim.over) return overPart(m);
        if (!m.reply) return [el('small', { class: 'cgene-levels__wait az-pop-help', text: W.wait })];
        const { info, defaults, tickable, off } = read(m);
        const state = levelState(m.axis);
        const asKept = () => ({ levels: keptOf(tickable, state) });
        const write = (kept, label, said) => on.set(change(state, tickable, diffOf(state, tickable, kept === undefined ? tickable : kept)), label, said);
        const rows = countLevelRows(asKept(), info, defaults);
        const isGroup = isGroupingAxis(info);
        const shown = isGroup ? visibleLevelRows(rows, search) : { rows, total: rows.length, limited: false };
        const stale = staleOf(state, tickable, off);
        return [
            ...levelList({ el, prefix: 'cgene', label: VOCABULARY.plural.level, shown, rows, searchable: isGroup, long: LONG, search, empties: isGroup ? emptyTicked(rows) : 0,
                onSearch: (text) => { search = text; fill(); const again = body && body.querySelector('.cgene-levels__search'); if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); } },
                words: { searchPlaceholder: O.searchLevels, showing: O.showing, offHeading: O.off.levelsHeading, openGrouping: O.off.openGrouping, untickEmpty: O.untickEmpty, untickEmptyTitle: O.untickEmptyTitle },
                onTick: (r, on_) => write(countTick(asKept(), info, r.id, on_).levels, W.tickStep(on_, r.label), W.said(on_, r.label)),
                onOpenGrouping: () => { pop.close('button'); on.openGrouping(m.grouping.id); },
                actions: { tickAll: () => on.set(change(state, tickable, { on: tickable }), W.tickAll), tickNone: () => on.set(change(state, tickable, { off: tickable }), W.tickNone),
                    untickEmpty: () => write(untickEmpty(asKept(), info).levels, O.untickEmptyStep) },
                extra: [el('p', { class: 'cgene-levels__left az-pop-help', text: W.left })],
                mode: { fixed: state.fixed, unticked: tickable.filter((id) => !keptOf(tickable, state).includes(id)).length,
                    onMode: (fixed) => on.set(swapTo(state, tickable, fixed), fixed ? W.swapFixed : W.swapDefault),
                    absent: stale.map((r) => ({ id: r.id, ticked: r.ticked })), absentWords: W.absent,
                    onForget: (id) => on.set(forgetStale(state, tickable, off, [id]), W.forgetStep), onForgetAll: () => on.set(forgetStale(state, tickable, off), W.forgetStep) } })
        ];
    }

    /**
     * The list over the level limit (Amendment 3d, I3): the column's names (read alone), the ticked ones first, the first 200 rows and a search with
     * the focus; Tick all is off, a box cannot be ticked past the cap, and the mode is a fixed list that cannot be swapped.
     */
    function overPart(m) {
        const { lim, listing } = m;
        const name = m.name;
        if (!listing || listing.state === 'loading') return [el('small', { class: 'cgene-levels__wait az-pop-help', text: W.wait })];
        if (listing.state === 'failed') return [el('small', { class: 'cgene-levels__wait az-pop-help', text: W.listFailed })];
        const state = levelState(m.axis);
        const present = listing.ids;
        const kept = keptOf(present, state, lim);
        const check = checkOf(state, lim, present);
        const info = { levels: present, counts: present.map(() => null), categories: present };
        const defaults = new Map(present.map((id, i) => [id, listing.names[i]]));
        const rows = countLevelRows({ levels: kept }, info, defaults);
        const shown = visibleLevelRows(rows, search);
        const write = (list, label, said) => on.set(change(state, present, diffOf(state, present, list, lim), lim), label, said);
        return [
            el('p', { class: 'cgene-levels__over az-pop-help', text: L.tooMany(name, lim.count, lim.cap) }),
            ...levelList({ el, prefix: 'cgene', label: VOCABULARY.plural.level, shown, rows, searchable: true, long: LONG, search, empties: 0,
                onSearch: (text) => { search = text; fill(); const again = body && body.querySelector('.cgene-levels__search'); if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); } },
                words: { searchPlaceholder: O.searchLevels, showing: O.showing, offHeading: O.off.levelsHeading, openGrouping: O.off.openGrouping, untickEmpty: O.untickEmpty, untickEmptyTitle: O.untickEmptyTitle },
                onTick: (r, on_) => write(countTick({ levels: kept }, info, r.id, on_).levels || [], W.tickStep(on_, r.label), W.said(on_, r.label)),
                onOpenGrouping: () => {},
                actions: { tickAll: () => {}, tickNone: () => on.set(change(state, present, { off: present }, lim), W.tickNone), untickEmpty: () => {} },
                mode: { fixed: true, unticked: 0, onMode: () => {}, over: { cap: lim.cap, ticked: check.ticked, reached: check.reached },
                    absent: staleOf(state, present).map((r) => ({ id: r.id, ticked: r.ticked })), absentWords: W.absent,
                    onForget: (id) => on.set(forgetStale(state, present, [], [id]), W.forgetStep), onForgetAll: () => on.set(forgetStale(state, present), W.forgetStep) } })
        ];
    }

    /** Names and order: a grouping's two orders and Edit names and order… (which opens it); a column's way to make a grouping of it. */
    function orderPart(m) {
        if (m.grouping) {
            return orderSection(document, { title: O.sectionCount, grouping: m.grouping.title, plot: { text: O.follows(m.grouping.title), wins: null }, status: m.grouping.status,
                onEdit: () => { pop.close('button'); on.openGrouping(m.grouping.id); } });
        }
        if (!m.column) return null;
        const edit = el('button', { type: 'button', class: 'btn btn-sm btn-outline-primary az-pop-order__edit cgene-make-grouping',
            on: { click: () => { pop.close('button'); on.makeGrouping(); } } }, O.edit);
        return el('details', { class: 'az-pop-section az-pop-order', open: true }, el('summary', { class: 'az-pop-section__title', text: O.sectionCount }),
            el('div', { class: 'az-pop-section__body' }, el('p', { class: 'az-pop-help', text: O.columnHelp }), edit, el('p', { class: 'az-pop-help', text: O.makes(m.column, 'Groups') })));
    }

    function fill() {
        if (!body) return;
        const m = model();
        const heading = body.parentElement && body.parentElement.querySelector('.az-popover-title');
        if (heading) heading.textContent = W.title(m.name);
        const at = Array.from(body.querySelectorAll('input, button')).indexOf(document.activeElement);
        D.clear(body);
        const order = orderPart(m);
        body.appendChild(el('div', { class: 'az-pop-options' }, section('Levels', el('div', { class: 'cgene-levels' }, ...levelsPart(m))), ...(order ? [order] : [])));
        if (at >= 0) { const again = Array.from(body.querySelectorAll('input, button'))[at]; if (again) again.focus({ preventScroll: true }); }
        if (focusFirst) { const first = body.querySelector('[data-focus=first]'); if (first) { first.focus({ preventScroll: true }); focusFirst = false; } }
        if (ctl) ctl.update();
    }

    noticeGo.addEventListener('click', () => { setTimeout(() => pop.open(), 0); });

    return {
        element: link,
        notice,
        /** Shown with groups chosen; the open pop-over follows the plot (a tick is a commit, the panel paints again). */
        paint(visible) {
            link.hidden = !visible;
            if (!visible && pop.isOpen()) pop.close('button');
            const m = visible ? model() : null;
            const check = m ? checkOf(levelState(m.axis), m.lim || limitOf(null, null), m.listing && m.listing.state === 'ready' ? m.listing.ids : levelState(m.axis).ticked) : null;
            if (m) {
                shownName = m.name;
                link.title = check.inactive ? `${L.linkWarnTitle}. ${W.title(shownName)}` : W.title(shownName);
                link.textContent = chooseLinkText(levelState(m.axis), check);
                link.classList.toggle('cgene-choose--warn', check.inactive);
            }
            notice.hidden = !(m && check.inactive);
            if (m && check.inactive) noticeText.textContent = check.tooMany ? L.tooManyTicked(m.name, check.ticked, m.lim.cap) : L.tooMany(m.name, m.lim.count, m.lim.cap);
            if (body) fill();
        },
        isOpen: () => pop.isOpen(),
        open: () => pop.open(),
        destroy: () => pop.destroy()
    };
}

/**
 * The plot's Levels notice (a status tag) for `note` (utils/plot-levels.js levelsNote), or null: "5 of 12 groups drawn. 7 are unticked in this plot
 * (38,112 cells)." with the way to the pop-over. Separate from the tag of groups the grouping turned off: the two causes are never one count.
 */
export function levelsTag(note, fixed = false) {
    if (!note || note.none) return null;
    const text = fixed ? `${W.note(note)} ${W.fixedNote}` : W.note(note);
    return { text: W.tag(note), title: text, severity: 'notice', pop: { text, actions: [['cgene-choose-levels', W.choose]] } };
}
