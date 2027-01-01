/**
 * The palette menu of every plot and card (palette unification S4): a <select> whose options and groups come from one
 * model, `paletteOptions` (utils/palettes.js), so the four menus (Cell and Gene Plot, Count Plot Level palette, a factor's
 * Palette, a grouping's Palette) say the same things the same way. The first option names what is drawn when nothing is
 * chosen: Dataset colors, Grouping colors or Default colors.
 */
import { paletteOptions } from '../utils/palettes.js';
import { setStatusTag } from '../utils/panel-surface.js';
import { COLOUR_ENTRY_WORDS } from '../utils/vocabulary-colour-entries.js';
import { COLOUR_ENTRIES_TAG } from '../utils/colour-entries-table.js';

/**
 * Fill a select with the entries of `paletteOptions`, loose ones first, then an <optgroup> per group.
 * @param {HTMLSelectElement} select
 * @param {{value: string, text: string, title?: string, group: string|null}[]} entries
 * @param {string} [value] - the value to show; the first option when the select has no such option
 */
export function fillPaletteSelect(select, entries, value) {
    const doc = select.ownerDocument;
    select.textContent = '';
    const groups = new Map();
    for (const e of entries) {
        const option = doc.createElement('option');
        option.value = e.value;
        option.textContent = e.text;
        if (e.title) option.title = e.title;
        if (e.group === null) { select.appendChild(option); continue; }
        if (!groups.has(e.group)) {
            const g = doc.createElement('optgroup');
            g.label = e.group;
            groups.set(e.group, g);
            select.appendChild(g);
        }
        groups.get(e.group).appendChild(option);
    }
    const wanted = value === undefined || value === null ? '' : String(value);
    select.value = entries.some((e) => e.value === wanted) ? wanted : (entries[0] ? entries[0].value : '');
    select._paletteEntries = entries;
    // the strip picker on this select (ui/palette-picker.js) lists the same entries, with the colors its first entry draws
    if (select._palettePicker) select._palettePicker.sync(entries, select.value, select._paletteColours || (select._paletteModel && select._paletteModel.of && select._paletteModel.of.colours));
}

/**
 * Build a palette menu and remember its model, so that `setPaletteFirst` can rebuild it when the plot says where its colors
 * come from. The select keeps its element, its id and its listeners.
 * @param {HTMLSelectElement} select
 * @param {Object} model - the arguments of `paletteOptions` but `current`
 * @param {string} [value]
 */
export function buildPaletteMenu(select, model, value) {
    select._paletteModel = model;
    fillPaletteSelect(select, paletteOptions({ ...model, current: value || '' }), value);
}

/**
 * Say what the first option stands for now, keeping the choice. A no-op when it is already so.
 * @param {HTMLSelectElement} select
 * @param {'dataset'|'grouping'|'default'} first
 * @param {{key?: string, title?: string}} [of]
 */
export function setPaletteFirst(select, first, of = {}) {
    const model = select && select._paletteModel;
    if (!model || (model.first === first && model.of === of)) return;
    const value = select.value;
    select._paletteModel = { ...model, first, of };
    fillPaletteSelect(select, paletteOptions({ ...select._paletteModel, current: value }), value);
}

/**
 * A plot drew its categories: from the dataset's stored colors, or from the default (stored colors absent or unfit). The
 * Cell or Gene Plot's menu says which. `plotContainer` is the plot's `#plot-container-<panel id>`.
 * @param {HTMLElement} plotContainer
 * @param {'stored'|'palette'|'default'} source - `categoricalColours`'s `source`
 * @param {string[]|null} [colours] - the stored colors that fit the column, whichever palette is chosen (`categoricalColours`'s
 *   `available`): while there are some the first entry is Dataset colors, and its strip shows them
 * @param {Object|null} [entriesTag] - the strip's tag of the colour entries (`entriesStatusTag`), null for none
 */
export function notePaletteSource(plotContainer, source, colours = null, entriesTag) {
    // how a column with more than 64 categories is drawn: set by the paths that know it (undefined leaves the strip alone)
    if (entriesTag !== undefined) setStatusTag(plotContainer, COLOUR_ENTRIES_TAG, entriesTag);
    const id = plotContainer && typeof plotContainer.id === 'string' ? plotContainer.id.replace(/^plot-container-/, '') : '';
    const doc = (plotContainer && plotContainer.ownerDocument) || (typeof document !== 'undefined' ? document : null);
    const select = id && doc && typeof doc.getElementById === 'function' ? doc.getElementById(`category-palette-${id}`) : null;
    applyPaletteSource(select, source, colours, entriesTag);
}

/**
 * The heart of `notePaletteSource`, on a palette `<select>` directly: a menu whose select is not `category-palette-<id>`
 * (the Cell Count Plot's) names its first entry the same way, from the same drawing facts and the one routine. The count
 * plot calls this after each drawing. `entriesTag` left `undefined` leaves the >64-category strip tag and the palette note
 * alone (the count plot keeps its own note).
 * @param {HTMLSelectElement|null} select - the palette menu's value holder
 * @param {'stored'|'palette'|'default'|'dataset'|'grouping'} source - `categoricalColours`'s `source`, or `countColourSource`'s `first`
 * @param {string[]|null} [colours] - the stored colours that fit the column; the first entry is Dataset colors while there are some
 * @param {Object|null} [entriesTag] - the strip's tag of the colour entries, or `undefined` to leave the note and tag alone
 */
export function applyPaletteSource(select, source, colours = null, entriesTag) {
    if (!select || !select.dataset) return;
    const drawn = entriesTag && entriesTag.drawn;
    // the line under the palette menu: how many categories are combined, and where to change it (undefined: the path did not say)
    if (entriesTag !== undefined) select._colourEntries = drawn || null;
    if (entriesTag !== undefined) select._paletteNote = drawn ? COLOUR_ENTRY_WORDS.paletteLine(drawn.choice, drawn.categories, drawn.entries) : '';
    const stored = Array.isArray(colours) && colours.length > 0;
    if (stored && String(select._paletteColours) !== String(colours)) {
        select._paletteColours = colours.slice();
        if (select._palettePicker) select._palettePicker.sync(select._paletteEntries || [], select.value, select._paletteColours);
    }
    select.dataset.paletteSource = !stored && source !== 'stored' ? 'default' : source === 'grouping' ? 'grouping' : 'dataset';
    if (select.dataset.paletteGrouping !== '1') setPaletteFirst(select, select.dataset.paletteSource);
}

/**
 * The select's value was set the way the strip picker cannot hear (jQuery's `.val()` selects the option and leaves `value`
 * alone): show it in the picker's button. A no-op without a picker.
 * @param {HTMLSelectElement|null} select
 */
export function syncPaletteMenu(select) {
    if (select && select._palettePicker) select._palettePicker.picker.set({ value: select.value });
}
