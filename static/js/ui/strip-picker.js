/**
 * A menu of items that each carry a strip: a listbox in place of a native <select> (which cannot paint inside its
 * options). The color map menu (map-picker.js) and the palette menus use it; they differ in the items, in what a strip
 * shows and in the words, which they pass in.
 *
 * An item is `{ value, name, group, optionLabel, title, ariaName, meta, data }`:
 * What an item is says itself in a flyout (ui/info-tip.js): `info` is `{name, lines}` (or null: then `title` is the native tooltip). A row with
 * `info` has no native title; it has `aria-describedby` on a hidden copy of the text, and the flyout stands beside the whole list (or the
 * pop-over it is in), never over the row: after the pointer rests on the row, at once for the row that has the focus, and on a long
 * press on touch (which does not choose). The folded group's heading has one too (`groupInfo`, by label) and so has the closed button
 * (the `info` of `describe`, else the current item's). Escape closes the flyout and the list in one press.
 * `collapsed`: its group is folded: its heading is a row with a disclosure arrow and the count, and its rows show only when it is open
 * (open from the start when the current choice is in it); keys and type-ahead walk the open rows only.
 * `marked`: the row's strip carries the underline (the footer explains it, and only then). `name` is what the list and type-ahead show, `group` the heading it sits under (items without one are listed first,
 * loose), `meta` the muted text at the row's right, `title` and `ariaName` the tooltip and the accessible name, `data`
 * extra data-* attributes of the row.
 *
 * A hidden <select> stays in the DOM as the value holder: not displayed, out of the tab order, aria-hidden. The picker
 * sets its value and dispatches `change` once per choice, so the panel's own listeners (which hear that select) are
 * unchanged. A change somebody else dispatches on the holder is followed too (the button repaints). Pass the panel's
 * existing select as `select`, or let the picker make one. Items may change while the picker lives (`setItems`).
 *
 * Two modes, because one pop-over is open page-wide and a list opened as a second pop-over would close the Values
 * pop-over under it:
 *  - 'popover': the list is the body of a pop-over anchored on the button (the Cell Plot's and Gene Plot's control
 *    strip, which must not change the panel's flow). Commit on selection only.
 *  - 'inline': the list opens in the page under the button, at most 240 px high with its own scroll, and `onResize`
 *    runs so the host pop-over is placed again. Moving through the list calls `onPreview(value)`; Enter commits
 *    (`onCommit`), Escape (`onCancel`) closes the list and leaves the host pop-over open.
 *
 * Keys: Arrow Up and Down, Home, End move; type-ahead by name; Enter or Space commits; Escape closes without a
 * change; Tab commits nothing and leaves.
 */
import { createPopover, nextMenuIndex } from './popover.js';
import { createInfoTip } from './info-tip.js';

/**
 * The classes of a part: `az-strip-picker__<part>` carries its geometry (static/css/strip-picker.css, the one block of both
 * pickers); `az-map-picker__<part>` is the name tests and the panels have always selected it by.
 */
const part = (name) => `az-strip-picker__${name} az-map-picker__${name}`;

/** A type-ahead buffer older than this starts again. */
const TYPE_AHEAD_MS = 700;

/**
 * The index type-ahead moves to: the next name after `current` that starts with `typed` (case-insensitive), wrapping;
 * `current` itself when typed is one character repeated or the current name still matches; -1 when none match.
 * @param {string[]} names
 * @param {number} current
 * @param {string} typed
 */
// export-unused-ok: the Node test (strip-picker.test.mjs) holds it
export function typeAheadIndex(names, current, typed) {
    const t = typed.toLowerCase();
    if (!t) return -1;
    const starts = (i) => names[i].toLowerCase().startsWith(t);
    if (current >= 0 && starts(current) && t.length > 1) return current;
    const cycle = t.length > 1 && [...t].every((c) => c === t[0]) ? t[0] : t;
    const from = current >= 0 ? current + 1 : 0;
    for (let k = 0; k < names.length; k++) {
        const i = (from + k) % names.length;
        if (names[i].toLowerCase().startsWith(cycle)) return i;
    }
    return -1;
}

/**
 * The list's sections in display order: first the loose items (no group, a section with an empty label), then one
 * section per group in order of first appearance. Items keep their order inside a section. Display order is the
 * order keys and type-ahead walk.
 * @param {Array<{group?: string|null}>} items
 * @param {string[]} [order] - group labels in the order to list them (a label not here goes last)
 * @returns {Array<{label: string, items: Array, collapsed?: boolean}>} `collapsed`: some item says its group folds (closed until opened)
 */
// export-unused-ok: the Node test (strip-picker.test.mjs) holds it
export function sectionItems(items, order = []) {
    const loose = items.filter((i) => !i.group);
    const sections = loose.length ? [{ label: '', items: loose }] : [];
    for (const item of items) {
        if (!item.group) continue;
        let s = sections.find((x) => x.label === item.group);
        if (!s) { s = { label: item.group, items: [], collapsed: false }; sections.push(s); }
        if (item.collapsed) s.collapsed = true;
        s.items.push(item);
    }
    const rank = (s) => (s.label ? (order.includes(s.label) ? order.indexOf(s.label) : order.length) : -1);
    return order.length ? sections.slice().sort((a, b) => rank(a) - rank(b)) : sections;
}

/**
 * Whether the footer is shown: always when it carries a link; else only while some row's strip carries the mark that its legend
 * explains (and the picker has a legend).
 */
// export-unused-ok: the Node test (strip-picker.test.mjs) holds it
export function footerShown(items, hasLink = false, hasLegend = true) {
    return hasLink || (hasLegend && items.some((i) => !!i.marked));
}

/**
 * The value to show after the items changed: `value` if some item has it, else the first item in display order ('' when
 * there are none).
 * @param {Array<{value: string, group?: string|null}>} items
 * @param {string} value
 * @param {string[]} [order] - as for sectionItems
 */
// export-unused-ok: the Node test (strip-picker.test.mjs) holds it
export function settleValue(items, value, order = []) {
    if (items.some((i) => i.value === value)) return value;
    const first = sectionItems(items, order)[0];
    return first ? first.items[0].value : '';
}

/** Numbers the flyouts' element ids: two pickers on a page never share one. */
let stripUid = 0;

function strip(className) {
    const s = document.createElement('span');
    s.className = className;
    s.setAttribute('aria-hidden', 'true');
    return s;
}

/**
 * @param {Object} o
 * @param {HTMLElement} o.el - the element the picker is built in
 * @param {Array} o.items - see the file comment
 * @param {string} o.value - the current value
 * @param {(span: HTMLElement, item: object, where: 'button'|'option') => void} o.paint - fills a strip
 * @param {string[]} [o.groupOrder] - group labels in list order (default: order of first appearance)
 * @param {string} o.label - the listbox's name and the pop-over's title
 * @param {(item: object|null) => {text: string, name: string, title: string, info?: object|null}} [o.describe] - the button's words (and flyout)
 * @param {(item: object) => string} [o.meta] - the row's right-hand text (default: item.meta)
 * @param {'popover'|'inline'} [o.mode]
 * @param {HTMLSelectElement} [o.select] - an existing select to hold the value; options are added if it has none
 * @param {string} [o.id] - the button's id
 * @param {string} [o.name] - data-popover name in popover mode
 * @param {string|HTMLElement|null} [o.footer] - a line or element at the foot of the list; shown only while a row has `marked` (it carries the underline)
 * @param {{text: string, href: string}|null} [o.footerLink] - a link at the foot, always shown, the last stop of the arrow keys (Enter or Space opens it)
 * @param {Object<string, {name: string, lines: Array}>} [o.groupInfo] - the flyout of a group's heading, by its label
 * @param {(value: string) => void} [o.onPreview] - inline mode: the highlight moved to this value
 * @param {(value: string) => void} [o.onCommit] - a value was chosen (after the select's change event)
 * @param {() => void} [o.onCancel] - the list closed with no choice after previews (inline mode)
 * @param {() => void} [o.onResize] - inline mode: the list opened or closed
 * @returns {{ root: HTMLElement, button: HTMLButtonElement, select: HTMLSelectElement, set: Function, setItems: Function,
 *             refresh: Function, open: Function, close: Function, isOpen: Function, value: Function, destroy: Function }}
 */
export function createStripPicker({ el, items, value, paint, label, groupOrder = [], describe = null, meta = null, mode = 'popover', select = null,
    id = '', name = 'strip-picker', footer = null, footerLink = null, groupInfo = {}, onPreview = null, onCommit = null, onCancel = null, onResize = null }) {
    let all = items;
    let current = value;
    let list = null;                 // the listbox element while open
    let previewed = false;
    let typed = '';
    let typedAt = 0;
    let pop = null;
    let listParent = null;           // where the list is built: the picker's root (inline) or the pop-over's body
    let openGroups = null;           // the labels of the folded groups that are open; null until a list is built
    let descHost = null;             // the hidden copies of the flyout texts, beside the list
    let closedAt = 0;                // when the list last closed: the focus it gives back to the button shows no flyout
    const pressed = new WeakMap();   // row or heading -> reads (once) whether a long press just showed its flyout
    const alsoDescribedBy = [];      // ids a panel adds to the button's aria-describedby

    const itemOf = (v) => all.find((i) => i.value === v) || null;
    const words = describe || ((item) => ({ text: item ? item.name : '', name: item ? (item.ariaName || item.name) : '', title: item && item.title ? item.title : '' }));
    const metaOf = meta || ((item) => item.meta || '');

    const root = document.createElement('div');
    root.className = 'az-strip-picker az-map-picker';
    const infoBase = `az-strip-info-${++stripUid}`;
    const tip = createInfoTip({ id: infoBase, warm: true });

    const button = document.createElement('button');
    button.type = 'button';
    button.className = `${part('button')} form-select form-select-sm`;
    if (id) button.id = id;
    button.setAttribute('aria-haspopup', 'listbox');
    button.setAttribute('aria-expanded', 'false');
    const buttonName = document.createElement('span');
    buttonName.className = part('name');
    const buttonStrip = strip(part('strip'));
    button.append(buttonName, buttonStrip);
    const buttonDesc = document.createElement('span');          // the closed button's hidden description
    buttonDesc.className = 'visually-hidden';
    buttonDesc.id = `${infoBase}-button`;
    root.append(buttonDesc);

    const holder = select || document.createElement('select');
    holder.classList.add('az-strip-picker__value', 'az-map-picker__value');
    holder.tabIndex = -1;
    holder.setAttribute('aria-hidden', 'true');
    // The picker fills the holder's options only when it was handed none; a holder filled by its panel keeps them
    const ownsOptions = !holder.options.length;
    function fillHolder() {
        holder.textContent = '';
        for (const i of all) {
            const o = document.createElement('option');
            o.value = i.value;
            o.textContent = i.optionLabel || i.name;
            holder.appendChild(o);
        }
    }
    if (ownsOptions) fillHolder();
    holder.value = current;

    root.append(button);
    if (!select) root.append(holder);
    el.appendChild(root);

    /** Paint a strip, then say what it holds: blocks, a gradient on the element itself, or nothing (no bordered empty box). */
    function paintInto(span, item, where) {
        paint(span, item, where);
        const blocks = !!span.querySelector('.az-strip__run');
        const gradient = !blocks && !!span.style.backgroundImage;
        span.classList.toggle('az-strip--blocks', blocks);
        span.classList.toggle('az-strip--gradient', gradient);
        span.classList.toggle('az-strip--none', !blocks && !gradient);
    }

    let buttonInfo = null;           // what the closed button's flyout says: the current item's, Reverse and all

    function paintButton() {
        const item = itemOf(current);
        const t = describe ? describe(item) : words(item);
        buttonName.textContent = t.text;
        button.setAttribute('aria-label', t.name);
        buttonInfo = t.info !== undefined ? t.info : (item && item.info) || null;
        if (buttonInfo) button.removeAttribute('title'); else button.title = t.title;
        buttonDesc.textContent = buttonInfo ? buttonInfo.lines.map((l) => l.text).join(' ') : '';
        button.setAttribute('aria-describedby', [...alsoDescribedBy, ...(buttonInfo ? [buttonDesc.id] : [])].join(' '));
        if (!button.getAttribute('aria-describedby')) button.removeAttribute('aria-describedby');
        if (item) paintInto(buttonStrip, item, 'button');
        else buttonStrip.replaceChildren();
    }

    function optionOf(v) {
        return list && Array.from(list.querySelectorAll('[role=option]')).find((o) => o.dataset.value === v) || null;
    }

    function paintList() {
        if (!list) return;
        for (const o of list.querySelectorAll('[role=option]')) {
            const item = itemOf(o.dataset.value);
            if (!item) continue;
            paintInto(o.querySelector('.az-strip-picker__option-strip'), item, 'option');
            o.querySelector('.az-strip-picker__meta').textContent = metaOf(item) || '';
            const selected = item.value === current;
            o.setAttribute('aria-selected', selected ? 'true' : 'false');
            o.tabIndex = selected ? 0 : -1;
        }
    }

    let rowCount = 0;

    /** A row or heading's flyout: a hidden copy of the text for `aria-describedby`, and the flyout bound to the element. */
    function describe_(el, info, id) {
        const copy = document.createElement('span');
        copy.id = id;
        copy.textContent = info.lines.map((l) => l.text).join(' ');
        descHost.append(copy);
        el.setAttribute('aria-describedby', id);
        pressed.set(el, tip.bind(el, { content: () => info, beside: () => (list && list.closest('.az-popover')) || list }).consumePress);
    }

    function buildRow(item) {
        const o = document.createElement('div');
        o.className = part('option');
        o.setAttribute('role', 'option');
        o.dataset.value = item.value;
        for (const [k, v] of Object.entries(item.data || {})) o.dataset[k] = v;
        if (item.ariaName) o.setAttribute('aria-label', item.ariaName);
        if (item.info) describe_(o, item.info, `${infoBase}-r${rowCount++}`);
        else if (item.title) o.title = item.title;
        const text = document.createElement('span');
        text.className = part('option-name');
        text.textContent = item.name;
        const side = document.createElement('span');
        side.className = part('direction') + ' az-strip-picker__meta';
        o.append(strip(part('option-strip')), text, side);
        return o;
    }

    function buildList(parent) {
        typed = '';
        listParent = parent;
        const sections = sectionItems(all, groupOrder);
        // a folded group is open from the start when the current choice is in it
        if (!openGroups) openGroups = new Set(sections.filter((s) => s.collapsed && s.items.some((i) => i.value === current)).map((s) => s.label));
        descHost = document.createElement('div');
        descHost.className = 'visually-hidden';
        rowCount = 0;
        list = document.createElement('div');
        list.className = part('list');
        list.setAttribute('role', 'listbox');
        list.setAttribute('aria-label', label);
        list.setAttribute('data-az-own-escape', '');
        for (const s of sections) {
            if (!s.label) {                       // loose items sit in the list itself
                for (const item of s.items) list.append(buildRow(item));
                continue;
            }
            const group = document.createElement('div');
            group.setAttribute('role', 'group');
            group.setAttribute('aria-label', s.label);
            const head = document.createElement('div');
            head.className = part('group');
            if (s.collapsed) {
                // a folded group: its heading is a button row (arrow, label, count); Enter, Space or a click opens it in place
                const open = openGroups.has(s.label);
                head.className += ' az-strip-picker__fold';
                head.setAttribute('role', 'button');
                head.setAttribute('aria-expanded', String(open));
                head.tabIndex = -1;
                head.dataset.azToggle = s.label;
                head.textContent = `${open ? '\u25be' : '\u25b8'} ${s.label} (${s.items.length})`;
                if (groupInfo[s.label]) describe_(head, groupInfo[s.label], `${infoBase}-g${rowCount++}`);
                group.append(head);
                if (open) for (const item of s.items) group.append(buildRow(item));
            } else {
                head.setAttribute('aria-hidden', 'true');
                head.textContent = s.label;
                group.append(head);
                for (const item of s.items) group.append(buildRow(item));
            }
            list.append(group);
        }
        if (footerShown(all, !!footerLink, !!footer)) {
            const foot = document.createElement('div');
            foot.className = part('footer');
            if (footer && all.some((i) => !!i.marked)) {
                const legend = document.createElement('div');
                legend.setAttribute('aria-hidden', 'true');
                if (typeof footer === 'string') legend.textContent = footer; else legend.append(footer);
                foot.append(legend);
            }
            if (footerLink) {
                const a = document.createElement('a');
                a.className = 'az-pop-help az-strip-picker__guide';
                a.href = footerLink.href;
                a.target = '_blank';
                a.rel = 'noopener noreferrer';
                a.tabIndex = -1;
                a.dataset.azLink = '';
                a.textContent = footerLink.text;
                foot.append(a);
            }
            list.append(foot);
        }
        list.addEventListener('keydown', onListKey);
        list.addEventListener('click', onListClick);
        parent.append(list, descHost);
        paintList();
    }

    /** The list goes (a rebuild, a fold, a close): its flyout goes with it, and its hidden texts. */
    function removeList() {
        tip.hide();
        if (list) list.remove();
        if (descHost) descHost.remove();
        list = null;
        descHost = null;
    }

    /** What the keys walk, in display order: the open rows and the headings of the folded groups. */
    function walkables() {
        return list ? Array.from(list.querySelectorAll('[role=option], [data-az-toggle], [data-az-link]')) : [];
    }

    /** Open or fold a group in place; the list is built again and the heading keeps the focus. */
    function toggleGroup(label) {
        if (!list) return;
        if (openGroups.has(label)) openGroups.delete(label); else openGroups.add(label);
        const parent = listParent;
        removeList();
        buildList(parent);
        const head = Array.from(list.querySelectorAll('[data-az-toggle]')).find((h) => h.dataset.azToggle === label);
        if (head) focusOption(head);
        if (onResize) onResize();
    }

    function focusOption(o, { preview = false } = {}) {
        if (!o) return;
        for (const x of walkables()) x.tabIndex = x === o ? 0 : -1;
        if (typeof o.scrollIntoView === 'function') o.scrollIntoView({ block: 'nearest' });      // before the focus: its flyout is placed at the row
        o.focus({ preventScroll: true });
        if (preview && mode === 'inline' && onPreview && o.dataset.value !== undefined) {
            previewed = true;
            onPreview(o.dataset.value);
        }
    }

    function moveTo(index) {
        const rows = walkables();
        if (index >= 0 && index < rows.length) focusOption(rows[index], { preview: true });
    }

    function choose(v) {
        const changed = v !== current;
        previewed = false;
        if (changed) {
            current = v;
            holder.value = v;
            paintButton();
            paintList();
            holder.dispatchEvent(new Event('change', { bubbles: true }));
        }
        shut();
        button.focus({ preventScroll: true });
        if (changed && onCommit) onCommit(v);
    }

    function cancel() {
        if (previewed) { previewed = false; if (onCancel) onCancel(); }
        shut();
        button.focus({ preventScroll: true });
    }

    function onListClick(e) {
        const head = e.target.closest && e.target.closest('[data-az-toggle]');
        const o = e.target.closest && e.target.closest('[role=option]');
        const read = pressed.get(head || o);
        if (read && read()) return;                       // a long press showed the flyout: the next tap chooses
        if (head) { toggleGroup(head.dataset.azToggle); return; }
        if (o) choose(o.dataset.value);
    }

    function onListKey(e) {
        const rows = walkables();
        const at = rows.indexOf(document.activeElement);
        if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
            e.preventDefault();
            e.stopPropagation();
            moveTo(nextMenuIndex(at, rows.length, e.key));
        } else if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            e.stopPropagation();
            if (at >= 0 && rows[at].dataset.azLink !== undefined) rows[at].click();
            else if (at >= 0 && rows[at].dataset.azToggle !== undefined) toggleGroup(rows[at].dataset.azToggle);
            else if (at >= 0) choose(rows[at].dataset.value);
        } else if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            if (mode === 'inline') cancel();
            else if (pop) pop.close('escape');
        } else if (e.key === 'Tab') {
            // nothing is committed: the list goes, focus is on the button, and the browser tabs on from there
            e.stopPropagation();
            if (previewed) { previewed = false; if (onCancel) onCancel(); }
            shut();
            button.focus({ preventScroll: true });
        } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
            e.preventDefault();
            e.stopPropagation();
            const now = Date.now();
            typed = now - typedAt > TYPE_AHEAD_MS ? e.key : typed + e.key;
            typedAt = now;
            const i = typeAheadIndex(rows.map((o) => (itemOf(o.dataset.value) || { name: '' }).name), at, typed);
            if (i >= 0) moveTo(i);
        }
    }

    function openInline() {
        if (list) return;
        buildList(root);
        button.setAttribute('aria-expanded', 'true');
        if (onResize) onResize();
        focusOption(optionOf(current) || walkables()[0]);
        if (onResize) onResize();
    }

    function shut() {
        closedAt = Date.now();
        if (mode === 'inline') {
            if (!list) return;
            removeList();
            openGroups = null;
            button.setAttribute('aria-expanded', 'false');
            if (onResize) onResize();
        } else if (pop && pop.isOpen()) {
            pop.close('select');
        }
    }

    if (mode === 'popover') {
        pop = createPopover({
            anchor: button,
            name,
            title: label,
            render: (body) => {
                buildList(body);
                return () => { closedAt = Date.now(); tip.hide(); list = null; descHost = null; previewed = false; openGroups = null; };
            }
        });
        button.setAttribute('aria-haspopup', 'listbox');
    } else {
        button.addEventListener('click', () => (list ? cancel() : openInline()));
        button.addEventListener('keydown', (e) => {
            if (!list && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); openInline(); }
        });
    }

    // Somebody else set the holder and dispatched `change` (a panel restoring its state, a test): show it
    holder.addEventListener('change', () => {
        if (holder.value === current || !itemOf(holder.value)) return;
        current = holder.value;
        paintButton();
        paintList();
    });

    // the closed button's flyout: the current choice, under the button; the focus the list gives back shows none
    tip.bind(button, {
        content: () => buttonInfo,
        focusShows: () => Date.now() - closedAt > 150 && !(mode === 'inline' ? !!list : pop && pop.isOpen()),
        hoverShows: () => !(mode === 'inline' ? !!list : pop && pop.isOpen())
    });
    button.addEventListener('click', () => { if (tip.isFor(button)) tip.hide(); });
    button.addEventListener('keydown', (e) => { if (e.key === 'Escape' && tip.isFor(button)) { e.stopPropagation(); tip.hide(); } });

    paintButton();

    return {
        root, button, select: holder,
        /** Show another value (the panel's own state changed); the select follows. */
        set({ value: next } = {}) {
            if (next !== undefined && next !== null) { current = next; holder.value = next; }
            paintButton();
            paintList();
        },
        /** The items changed: keep the choice when an item still has it, else fall to the first. */
        setItems(next, nextValue = current) {
            all = next;
            current = settleValue(all, nextValue, groupOrder);
            if (ownsOptions) fillHolder();
            holder.value = current;
            paintButton();
            if (list) {
                const parent = list.parentElement;
                removeList();
                buildList(parent);
            }
        },
        /** Paint again from the same items (a strip's colors changed). */
        refresh() { paintButton(); paintList(); },
        value: () => current,
        /** A panel's own description of the picker (a sentence under it): kept in the button's aria-describedby beside the flyout's text. */
        describedBy(id) { if (id && !alsoDescribedBy.includes(id)) alsoDescribedBy.push(id); paintButton(); },
        open: () => (mode === 'inline' ? openInline() : pop.open()),
        close: () => (mode === 'inline' ? cancel() : pop.close('api')),
        isOpen: () => (mode === 'inline' ? !!list : pop.isOpen()),
        destroy() {
            if (pop) pop.destroy();
            if (list) shut();
            tip.hide();
            root.remove();
        }
    };
}
