/**
 * A table's filter, in the bar: the Filter button and its pop-over (the search of every column, SearchBuilder's own conditions
 * and the count of rows), and one line under the bar that says what is in effect, only while something is.
 *
 * The pop-over is outside the tile, so the builder is moved into it while it is open and back to its hidden row (`az-sb-row`)
 * when it closes; the search box and its toggles are the bar's own and read and write through the DataTable. A table built
 * again is `adopt`ed: the pop-over stays, with the new builder.
 */
import { Config } from '../../config.js';
import { createPopover } from '../../ui/popover.js';
import { lineSelectButton } from './line-select-ui.js';
import { filterSummary } from './table-filter-words.js';

/** Table panel id → its bar. */
const BARS = new Map();

/** The bar of the table panel `id`, if it has one. */
export const filterBarOf = (id) => BARS.get(id) || null;

/** F: the filter of the table under the pointer, else of the one with the focus; not while typing, not under a dialog. */
function onKey(e) {
    if ((e.key || '').toLowerCase() !== Config.KEYBOARD_SHORTCUTS.FILTER_TABLE.key || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    if (e.target.closest?.('input, textarea, select, [contenteditable="true"]') || document.querySelector('.modal.show')) return;
    const tile = document.querySelector('.tile[data-tile-id]:hover') || document.activeElement?.closest('.tile[data-tile-id]');
    const bar = tile && BARS.get(tile.dataset.tileId);
    if (!bar) return;
    e.preventDefault();
    bar.open();
}
if (typeof document !== 'undefined') document.addEventListener('keydown', onKey);

const element = (tag, props) => Object.assign(document.createElement(tag), props);

/**
 * @param {string} id - the panel's
 * @param {'cells'|'genes'} rows
 * @param {Object} at
 * @param {HTMLElement} at.after - the bar's button the filter's two follow
 * @param {HTMLElement} at.line - the empty line under the bar
 */
export function createFilterBar(id, rows, { after, line }) {
    BARS.get(id)?.destroy();
    const button = element('button', { type: 'button', className: 'btn btn-sm btn-outline-primary az-filter-btn' });
    button.dataset.guide = 'table.filter';
    button.innerHTML = '<i class="fas fa-filter" aria-hidden="true"></i> <span class="az-filter-word">Filter</span> <span class="az-filter-count"></span> <span aria-hidden="true">&#9662;</span>';
    const lineButton = lineSelectButton(id, rows);

    const lineText = element('button', { type: 'button', className: 'az-filter-line__text' });
    const lineCount = element('span', { className: 'az-filter-line__count' });
    const clear = element('button', { type: 'button', className: 'btn btn-sm btn-link az-filter-line__clear', textContent: 'Clear' });
    line.append(lineText, lineCount, clear);

    const search = element('div', { className: 'az-filter-search' });
    search.innerHTML = '<input type="search" class="form-control form-control-sm" placeholder="Search every column" aria-label="Search every column">'
        + '<button type="button" class="dt-search-option btn btn-sm" title="Regular expression mode">.*</button>'
        + '<button type="button" class="dt-search-option btn btn-sm"><i class="fas fa-magic" aria-hidden="true"></i></button>'
        + '<button type="button" class="dt-search-option btn btn-sm" title="Case sensitive">Aa</button>';
    const [input, regex, smart, sensitive] = search.children;
    for (const [b, name] of [[regex, 'btnRegex'], [smart, 'btnSmart'], [sensitive, 'btnCase']]) b.id = `${name}_${id}`;
    regex.setAttribute('aria-label', 'Regular expression');
    smart.setAttribute('aria-label', 'Smart search');
    sensitive.setAttribute('aria-label', 'Case sensitive');
    const builderSlot = element('div', { className: 'az-filter-builder' });
    const foot = element('div', { className: 'az-filter-foot' });

    let table = null;           // { dataTable, settings, smartFor }, while a table stands
    let builder = null;         // SearchBuilder's box and the place it is kept while the pop-over is closed
    let home = null;
    let focusAt = -1;           // across a rebuild with the pop-over open: the control with the focus, and its caret
    let caret = null;
    let missed = false;         // typed into the search while no table stood
    let waiting = '';           // what the foot says instead of a count while a rebuild waits for the user

    const controls = () => [...search.parentElement.querySelectorAll('input, select, button')];
    const takeBuilder = () => { if (builder) builderSlot.append(builder); };
    // SearchBuilder places each group's AND/OR button by measuring the box, which measures nothing while it is kept out of
    // sight; its top group places them all again when told (not by a window resize, which it throttles)
    const placeLogic = () => builder && globalThis.$?.(builder).find('.dtsb-group').first().trigger('dtsb-redrawLogic');
    // a select is only as wide as its ceiling allows: what it cuts off is said whole on hover
    const titleSelects = () => {
        for (const select of builder?.querySelectorAll('select') || []) select.title = select.selectedOptions[0]?.textContent.trim() || '';
    };
    builderSlot.addEventListener('change', () => queueMicrotask(titleSelects));
    const pop = createPopover({
        anchor: button, name: 'table-filter', title: 'Filter', wide: true, stay: true, fit: true, trigger: 'manual',
        render(body, ctl) {
            ctl.surface.dataset.table = id;
            body.append(search, builderSlot, foot);
            takeBuilder();
            paint();
            queueMicrotask(() => { placeLogic(); titleSelects(); });      // once the surface is in the page
            return () => { if (builder && home) home.append(builder); };
        }
    });

    const smartTitle = () => (table?.settings.searchRegex ? 'Smart search does not apply to a regular expression' : 'Smart search (default)');
    const paintToggles = () => {
        const s = table?.settings || {};
        regex.classList.toggle('active', s.searchRegex === true);
        smart.classList.toggle('active', s.searchSmart !== false);
        sensitive.classList.toggle('active', s.searchCaseInsensitive === false);
        for (const [b, on] of [[regex, s.searchRegex === true], [smart, s.searchSmart !== false], [sensitive, s.searchCaseInsensitive === false]]) b.setAttribute('aria-pressed', String(on));
        smart.disabled = s.searchRegex === true;
        smart.title = smartTitle();
    };
    const applySearch = () => {
        if (!table) { missed = true; return; }
        const s = table.settings;
        table.dataTable.search(input.value, s.searchRegex, table.smartFor(s.searchRegex, s.searchSmart), s.searchCaseInsensitive).draw();
    };
    const toggle = (key) => () => {
        if (!table) return;
        const s = table.settings;
        s[key] = !(key === 'searchRegex' ? s[key] === true : s[key] !== false);
        paintToggles();
        applySearch();
    };
    regex.addEventListener('click', toggle('searchRegex'));
    smart.addEventListener('click', toggle('searchSmart'));
    sensitive.addEventListener('click', toggle('searchCaseInsensitive'));
    input.addEventListener('input', applySearch);
    input.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        pop.close('button');                 // back to the Filter button, the search kept
    });

    /** What is in effect, from the settings (a saved filter whose rows are held is in effect too). */
    function paint() {
        let text = '', count = 0, drawn = 0, counted = '';
        if (table) {
            const { dataTable, settings } = table;
            const term = settings.searchText || '';
                        const summary = filterSummary(settings.searchBuilderConfig, settings.columns);
            count = summary.count + (term ? 1 : 0);
            drawn = summary.drawn;
            text = [term && `search "${term}"${settings.searchRegex ? ' (regex)' : ''}`, summary.text].filter(Boolean).join(' \u00b7 ');
            const info = dataTable.page.info();
            const held = !!dataTable.table().container().closest('.table-panel')?.querySelector('.az-score-held');
            counted = held ? '' : `${info.recordsDisplay.toLocaleString('en-US')} of ${info.recordsTotal.toLocaleString('en-US')} ${rows}`;
            if (document.activeElement !== input) input.value = term;
        }
        button.querySelector('.az-filter-count').textContent = count || '';
        button.classList.toggle('active', count > 0);
        button.setAttribute('aria-label', count ? `Filter: ${count} in effect` : 'Filter');
        lineButton.classList.toggle('is-on', drawn > 0);
        lineButton.title = `Line filter: draw a line on a plot of ${rows}. The side to the right of the line is filtered out of this table.`
            + (drawn ? ` ${drawn} drawn line${drawn > 1 ? 's' : ''} in effect.` : '');
        line.hidden = !count;
        lineText.textContent = text ? `\u25bd ${text}` : '';
        lineText.title = text;
        lineText.setAttribute('aria-label', count ? `Filtered by ${text}: ${counted}. Edit the filter` : '');
        lineCount.textContent = counted;
        foot.textContent = waiting || counted;
    }

    button.addEventListener('click', () => (pop.isOpen() ? pop.close('anchor') : open()));

    /** Open the pop-over, with the bar shown first if the panel's controls are hidden. */
    function open() {
        if (!button.parentElement) return;
        if (!button.getClientRects().length) document.querySelector(`.tile[data-tile-id="${CSS.escape(id)}"] .tile-toggle-controls`)?.click();
        pop.open();
        input.focus();
    }
    lineText.addEventListener('click', (e) => { e.stopPropagation(); open(); });
    // search and conditions go in one click, so one step takes them back
    clear.addEventListener('click', () => {
        if (!table) return;
        const all = builder?.querySelector('.dtsb-clearAll');
        input.value = '';
        applySearch();
        all?.click();
    });

    /** The focus goes back into the same control of the table built again. A list keeps its keys, as the text field it replaced
     * did: the page has shortcuts on letters. */
    function giveFocusBack() {
        const field = controls()[focusAt];
        focusAt = -1;
        if (!field) return;
        field.focus({ preventScroll: true });
        if (field.tagName === 'INPUT') { if (caret) field.setSelectionRange(...caret); return; }
        if (field.tagName !== 'SELECT') return;
        const keep = (e) => { if (e.key !== 'Escape' && e.key !== 'Tab') e.stopPropagation(); };
        field.addEventListener('keydown', keep);
        field.addEventListener('blur', () => field.removeEventListener('keydown', keep), { once: true });
    }

    const bar = {
        open,
        /** Whether the user is in a field of the pop-over: the search, or a condition's list or value. */
        editing: () => pop.isOpen() && !!pop.surface.contains(document.activeElement)
            && document.activeElement.matches('.az-filter-search input, .dtsb-searchBuilder input, .dtsb-searchBuilder select'),
        /** Before the table is built again: remember where the user is. The builder is taken down with the old table before
         * anyone is told, so until the new one stands the keys go to the search field, not to the page. */
        keepFocus() {
            if (!pop.isOpen()) return;
            const field = document.activeElement;
            focusAt = controls().indexOf(field);
            caret = field.tagName === 'INPUT' && field.selectionStart !== null ? [field.selectionStart, field.selectionEnd] : null;
            if (builder?.contains(field)) input.focus({ preventScroll: true });
        },
        /** Say `text` in the pop-over's foot in place of the count; '' gives the count back. */
        note(text) {
            waiting = text;
            if (text) foot.textContent = text;
        },
        /**
         * A table was built.
         * @param {Object} dataTable
         * @param {Object} settings - the panel's
         * @param {function(boolean, boolean): boolean} smartFor - the smart flag for (regex, smart button)
         */
        adopt(dataTable, settings, smartFor) {
            table = { dataTable, settings, smartFor };
            // the buttons join the bar with the first table: a panel that cannot have one (large-plot mode) has none
            if (!button.parentElement) after.after(button, lineButton);
            const box = dataTable.searchBuilder?.container?.();
            builder = box ? (box.jquery ? box[0] : box) : null;
            home = builder?.parentElement || null;
            paintToggles();
            waiting = '';
            if (!missed) input.value = settings.searchText || '';
            if (pop.isOpen()) {
                takeBuilder();
                placeLogic();
                titleSelects();
                giveFocusBack();
            }
            focusAt = -1;
            dataTable.on('draw.dt.azFilterBar', paint);
            dataTable.one('destroy.dt', () => {
                if (focusAt < 0) bar.keepFocus();
                dataTable.off('.azFilterBar');
                builder?.remove();
                table = builder = home = null;
            });
            if (missed) { missed = false; applySearch(); }
            paint();
        },
        destroy() {
            pop.destroy();
            BARS.delete(id);
        }
    };
    BARS.set(id, bar);
    return bar;
}
