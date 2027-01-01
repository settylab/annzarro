/**
 * The Colors of a grouping in the Cell Grouping panel (operator decision 33): a section of a factor's Edit pop-over (a
 * palette and a color for each level) and a section of Settings (what the groups are colored by, their palette, their
 * own colors). What the colors are is decided in utils/grouping-colours.js; this builds the controls and the new
 * recipe fields. Every change is one undo step of the panel, made by the caller, and asks nothing of the server.
 */
import { listAvailableColormaps } from '../plot-utilities/colors.js';
import { paletteOptions, paletteNote } from '../../utils/palettes.js';
import { fillPaletteSelect } from '../../ui/palette-select.js';
import { createPaletteMenu } from '../../ui/palette-picker.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { resetGroupColors } from '../../utils/grouping-order.js';
import { FAMILY, SHADES, shadesFactor } from '../../utils/shades.js';
import { SHADE_WORDS } from '../../utils/vocabulary-shades.js';

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

/** A colour as the #rrggbb an `<input type=color>` holds; black for text the browser cannot read as a colour. */
export function toHex(color) {
    if (typeof color !== 'string' || typeof document === 'undefined') return '#000000';
    const probe = document.createElement('canvas').getContext('2d');
    if (!probe) return '#000000';
    probe.fillStyle = '#000000';
    probe.fillStyle = color;
    const out = String(probe.fillStyle);
    return /^#[0-9a-f]{6}$/i.test(out) ? out : '#000000';
}

/**
 * The palettes a factor offers (utils/palettes.js `paletteOptions`, the one list of every menu): its default first, then
 * the palettes that suit it (sequential maps for bins, categorical ones otherwise).
 * @param {{binning?: Object}} p - the factor
 * @param {{colors?: Object}} info - the reply's partitioning of it
 * @param {string} kind - the card's kind: categorical, grouping or binned
 * @param {string} [current] - the palette the factor stores
 * @returns {{value: string, text: string, title?: string, group: string|null}[]} `value` '' is the default of the factor, which is not stored
 */
function factorPalettes(p, info, kind, current) {
    const lists = listAvailableColormaps();
    if (kind === 'binned') {
        return paletteOptions({ binned: true, firstValue: '', continuous: lists['Continuous palettes'] || [], current });
    }
    const own = info && isObject(info.colors) && Object.keys(info.colors).length > 0;
    return paletteOptions({ first: own ? (kind === 'grouping' ? 'grouping' : 'dataset') : 'default', firstValue: '',
        discrete: lists['Discrete palettes'] || [], current, start: own ? 0 : (p.colors && p.colors.start) || 0 });
}

/** The colors a factor's levels have of their own (the dataset's, or a grouping's), in level order: what its first menu entry draws. */
function ownColours(info) {
    if (!info || !isObject(info.colors)) return [];
    const ids = Array.isArray(info.levels) ? info.levels : Object.keys(info.colors);
    return ids.map((id) => info.colors[id]).filter((c) => typeof c === 'string' && c);
}

/** The palettes a grouping offers for its own colors. */
function groupPalettes(current) {
    return paletteOptions({ first: 'default', firstValue: '', discrete: listAvailableColormaps()['Discrete palettes'] || [], current });
}

/** `colors` with `patch` applied (a value of undefined or '' removes the field); the recipe's normaliser drops what is left empty. */
function patched(colors, patch) {
    const out = { ...(isObject(colors) ? colors : {}) };
    for (const [k, v] of Object.entries(patch)) {
        if (v === undefined || v === '' || (isObject(v) && !Object.keys(v).length)) delete out[k]; else out[k] = v;
    }
    return Object.keys(out).length ? out : undefined;
}

/** A partitioning or recipe with its `colors` changed by `patch`, the field left out when nothing is set. */
function withColors(holder, patch) {
    const next = { ...holder };
    const colors = patched(holder.colors, patch);
    if (colors) next.colors = colors; else delete next.colors;
    return next;
}

/** `holder` with the colour of one id (a level, a group) set. */
export function withOverride(holder, id, css) {
    const was = holder.colors && isObject(holder.colors.overrides) ? holder.colors.overrides : {};
    return withColors(holder, { overrides: { ...was, [id]: css } });
}

/** `holder` with every override removed (and with `all`, the palette and `by` too). */
function withoutOverrides(holder, all = false) {
    return all ? withColors(holder, { palette: undefined, overrides: undefined, by: undefined }) : withColors(holder, { overrides: undefined });
}

/** An entry still holds something: a label, a colour or a `key` (0.8.2: an entry with a key is a custom group, however little else it sets). */
const sets = (o) => (typeof o.label === 'string' && o.label !== '') || (typeof o.color === 'string' && o.color !== '') || Array.isArray(o.key);

/**
 * One field of the entry of group `name`, set or (with no value) removed. The entry records the group's `key` when it is made
 * (0.8.2): the entry belongs to the group of that key. An entry with a key stays, however little it holds (the group is custom
 * until Reset or Drop); one with neither a key, a label nor a colour goes. Undefined when none is left.
 */
function withEntryField(recipe, name, field, value, key) {
    const list = Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [];
    const text = Array.isArray(key) ? JSON.stringify(key) : null;
    let at = text ? list.findIndex((o) => Array.isArray(o.key) && JSON.stringify(o.key) === text) : -1;
    if (at < 0) at = list.findIndex((o) => o.name === name && !(text && Array.isArray(o.key)));
    const entry = { ...(at >= 0 ? list[at] : { name }) };
    if (value) entry[field] = value; else delete entry[field];
    if (Array.isArray(key) && key.length && !Array.isArray(entry.key)) entry.key = key;
    const next = list.filter((_, i) => i !== at);
    if (sets(entry)) next.splice(at >= 0 ? at : next.length, 0, entry);
    return next.length ? next : undefined;
}

/**
 * A recipe's `groupOverrides` (decision 38) with the color of the group of generated name `name` set (or, with no `css`,
 * removed); the entry keeps its other fields (a label); `key` is the group's key, recorded with it.
 */
export function withGroupColor(recipe, name, css, key) {
    return withEntryField(recipe, name, 'color', css, key);
}

/**
 * A recipe's `groupOverrides` with the label of the group of generated name `name` set (an empty label clears it); the entry
 * keeps its colour; `key` is the group's key, recorded with it.
 */
export function withGroupLabel(recipe, name, label, key) {
    return withEntryField(recipe, name, 'label', label, key);
}

/** A recipe's `groupOverrides` without the entry of `name` (Reset, Drop), that of `key` when it is given; undefined when none is left. */
// export-unused-ok: unit-tested helper; "Not in these groups" drops a whole record now (utils/grouping-order.js dropMissing)
export function withoutGroupOverride(recipe, name, key) {
    const text = Array.isArray(key) ? JSON.stringify(key) : null;
    const next = (Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : [])
        .filter((o) => (text && Array.isArray(o.key) ? JSON.stringify(o.key) !== text : o.name !== name));
    return next.length ? next : undefined;
}

/** A recipe's `groupOverrides` without the entries no current group (`generated` names) matches; undefined when none is left. */
// export-unused-ok: unit-tested helper; the list "Not in these groups" is drawn from the rows now
export function withoutInactiveOverrides(recipe, generated) {
    const names = new Set(generated);
    const next = (Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : []).filter((o) => names.has(o.name));
    return next.length ? next : undefined;
}

/** A recipe's `groupOverrides` with every group's label removed, its colors kept; an entry left with neither goes. Undefined when none is left. */
// export-unused-ok: unit-tested helper of this module's own buttons
export function withoutGroupLabels(recipe) {
    const list = (Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides : []).map((o) => {
        const out = { ...o };
        delete out.label;
        return out;
    }).filter(sets);
    return list.length ? list : undefined;
}

/** How many groups the user has named by hand, active or not. */
// export-unused-ok: unit-tested helper of this module's own buttons
export const groupLabelCount = (recipe) => (Array.isArray(recipe.groupOverrides) ? recipe.groupOverrides.filter((o) => typeof o.label === 'string' && o.label !== '').length : 0);

/** A factor without the names given to its levels (a copy; its colors and levels stay). */
// export-unused-ok: unit-tested helper of this module's own buttons
export function withoutLevelLabels(p) {
    const out = { ...p };
    delete out.labels;
    return out;
}

/** Whether a recipe's groups are colored in shades of its first categorical factor. */
const inShades = (recipe) => !!recipe.colors && recipe.colors.by === SHADES;

/** What an edit says when it took the choice of shades away with the factors it needs (the recipe's normaliser drops it), or ''. */
export const shadesLeft = (before, now) => (inShades(before) && !inShades(now) && shadesFactor(now.partitionings) < 0 ? SHADE_WORDS.left : '');

/**
 * What is said under Colors of a grouping colored in shades, a sentence each: how its colors came out, over the whole grouping, and
 * whether the shades may still change (utils/whole-groups.js).
 * @param {Object} sources - the page's group sources
 * @param {string} id
 * @param {?Object} reply
 * @returns {string[]}
 */
export function shadeNotes(sources, id, reply) {
    const shades = reply ? sources.coloursOf(id, reply).shades : null;
    if (!shades) return [];
    const factor = sources.factorsOf(id, reply)[shades.factor];
    const names = (ids) => ids.map(factor.labelOf);
    const state = (sources.shadesSaid().find(([of]) => of === id) || [])[1];
    return [
        state ? SHADE_WORDS[state].text : '',
        shades.gray.length ? SHADE_WORDS.gray(names(shades.gray), factor.title) : '',
        shades.alike.length ? SHADE_WORDS.alike(names(shades.alike[0]), shades.alike.length - 1) : '',
        shades.repeat.length ? SHADE_WORDS.repeat(names(shades.repeat), factor.title, FAMILY) : ''
    ].filter(Boolean);
}

let paletteSerial = 0;

function selectOf(el, className, label, options, value) {
    const select = el('select', { class: `form-select form-select-sm ${className}`, aria: { label } });
    fillPaletteSelect(select, options, value);
    return select;
}

/**
 * The Colors section of a factor's Edit pop-over: its palette and a reset. The color of each level is a swatch on its row
 * (`levelSwatch`).
 * @param {{D: Object, p: Object, info: Object, kind: string, commit: (next: Object, label: string) => void, name: string}} opts
 *   `commit` takes the factor's new partitioning and the undo label
 */
export function factorColorsSection({ D, p, info, kind, commit, name }) {
    const { el } = D;
    const palette = selectOf(el, 'cgrp-palette', `Palette of ${name}`, factorPalettes(p, info, kind, (p.colors && p.colors.palette) || ''), (p.colors && p.colors.palette) || '');
    palette.id = `cgrp-palette-${++paletteSerial}`;
    palette._paletteColours = ownColours(info);
    const paletteMenu = createPaletteMenu(palette, { mode: 'inline', name: palette.id, label: `Palette of ${name}` });
    // choosing a palette (or the explicit Default) takes the factor's stored start away; the first entry (Default colors, from color k) keeps it
    palette.addEventListener('change', () => commit(withColors(p, palette.value === '' ? { palette: '' } : { palette: palette.value, start: undefined }), `palette ${palette.value || 'default colors'} for ${name}`));
    // colors the palette does not have: more than 64 levels, fewer colors than levels, the default past its checked colors
    const text = kind === 'binned' ? null : paletteNote((p.colors && p.colors.palette) || '', info && Array.isArray(info.levels) ? info.levels.length : 0, 'Levels');
    const note = el('small', { class: 'az-pop-help cgrp-palette-note', text: text || '' });
    note.hidden = !text;
    const reset = el('button', { type: 'button', class: 'btn btn-sm btn-link az-pop-reset cgrp-colors-reset', disabled: !p.colors,
        on: { click: () => commit(withoutOverrides(p, true), `reset colors of ${name}`) } }, 'Reset colors');
    const labelled = p.labels && Object.keys(p.labels).length;
    const resetNames = el('button', { type: 'button', class: 'btn btn-sm btn-link az-pop-reset cgrp-names-reset', disabled: !labelled,
        title: 'Back to the generated names of the levels; their colors stay',
        on: { click: () => commit(withoutLevelLabels(p), `reset level names of ${name}`) } }, 'Reset names');
    return el('details', { class: 'az-pop-section cgrp-colors', open: true },
        el('summary', { class: 'az-pop-section__title', text: 'Colors' }),
        el('div', { class: 'az-pop-section__body' },
            el('div', { class: 'az-pop-field' }, el('label', { class: 'az-pop-field__label', for: `${palette.id}-button`, text: VOCABULARY.palette.label }),
                el('span', { class: 'az-pop-field__control' }, paletteMenu.element)),
            note,
            el('div', { class: 'az-pop-section__foot' }, reset, resetNames)));
}

/**
 * The swatch of a level's row: a native color picker showing the level's color; choosing one is the level's own color.
 * @param {{D: Object, id: string, label: string, colour: string, pick: (css: string) => void}} opts
 */
export function levelSwatch({ D, id, label, colour, pick }) {
    const input = D.el('input', { type: 'color', class: 'cgrp-level-color', value: toHex(colour), data: { id },
        title: `Set the color of ${label}`, aria: { label: `Color of ${label}` } });
    input.addEventListener('change', () => pick(input.value));
    return input;
}

/**
 * The Colors section of Settings: what the groups are colored by (several factors) and the palette that colors them. The
 * palette control is shown for every grouping and never disabled: it edits whatever colors the groups now (design 6.2),
 *  - one factor: that factor's palette, labeled "Palette";
 *  - several factors, "Color groups by" Own palette: the recipe's palette;
 *  - several factors, colored by factor k, or in shades of it (the first categorical one): factor k's palette, labeled "Palette of <factor>".
 * The factor's own card edits the same field. Under it, each only when it applies: the palette's past-length note, and, when groups
 * keep colors saved by hand or by Freeze, a note with a link-style button "Reset group colors (n)". Custom colors always win, so a
 * palette change repaints only groups with no saved color. Moving through the list previews the palette on every reader of the
 * grouping (`preview`, Escape restores); choosing is one undo step.
 *
 * @param {Object} o
 * @param {Object} o.D - the panel's DOM helpers
 * @param {string} o.id - the panel's id
 * @param {() => Object} o.recipe
 * @param {() => string[]} o.names - the title of each factor
 * @param {(patch: Object, label: string) => void} o.set - one undo step; takes `{colors}`, `{partitionings}` or `{groupOverrides}`
 * @param {(patch: Object) => void} [o.preview] - the same patch shown, with no step; undone by `endPreview`
 * @param {() => void} [o.endPreview]
 * @param {(i: number) => {info: Object|null, kind: string}} [o.factor] - what the factor at `i` has now, for its entries and note
 * @param {() => number} [o.groups] - how many groups there are now
 * @param {() => string[]} [o.shades] - what is said of the groups' shades now (`shadeNotes`)
 * @returns {{element: HTMLElement, paint: () => void}}
 */
export function groupColorsSection({ D, id, recipe, names, set, preview = null, endPreview = null, factor = null, groups = null, shades = null }) {
    const { el } = D;
    const by = el('select', { class: 'form-select form-select-sm cgrp-color-by', id: `cgrp-colorby-${id}`, aria: { label: 'Color groups by' } });
    const palette = el('select', { class: 'form-select form-select-sm cgrp-group-palette', id: `cgrp-grouppal-${id}`, aria: { label: 'Palette of the groups' } });
    fillPaletteSelect(palette, groupPalettes(), '');
    const paletteMenu = createPaletteMenu(palette, { mode: 'inline', name: `cgrp-grouppal-${id}`, label: 'Palette of the groups',
        onPreview: (value) => previewPalette(value), onCancel: () => { if (endPreview) endPreview(); },
        // the change event is sent while the list is still open and paint() leaves an open list alone: paint once it has shut
        onCommit: () => paint() });
    const paletteLabel = el('label', { class: 'az-pop-field__label', for: `${palette.id}-button`, text: VOCABULARY.palette.label });
    const byLine = el('div', { class: 'az-pop-field' },
        el('label', { class: 'az-pop-field__label', for: by.id, text: 'Color groups by' }), el('span', { class: 'az-pop-field__control' }, by));
    const paletteLine = el('div', { class: 'az-pop-field' }, paletteLabel, el('span', { class: 'az-pop-field__control' }, paletteMenu.element));
    const note = el('small', { class: 'az-pop-help cgrp-palette-note' });
    const shadesNote = el('div', { class: 'cgrp-shades-notes', hidden: true });
    const saved = el('small', { class: 'az-pop-help cgrp-saved-note' });
    const resetSaved = el('button', { type: 'button', class: 'btn btn-sm btn-link az-pop-reset cgrp-group-colors-reset' });
    const savedLine = el('div', { class: 'cgrp-saved-line' }, saved, resetSaved);
    const element = el('details', { class: 'az-pop-section cgrp-settings__colors', open: true },
        el('summary', { class: 'az-pop-section__title', text: 'Colors' }),
        el('div', { class: 'az-pop-section__body' }, byLine, paletteLine, note, shadesNote, savedLine));

    /** Where the palette lives now: a factor (`index`), or the recipe, or nowhere (no factor yet). */
    function target() {
        const r = recipe();
        const ps = r.partitionings || [];
        if (!ps.length) return null;
        if (ps.length === 1) return { index: 0, label: VOCABULARY.palette.label };
        const k = inShades(r) ? shadesFactor(ps) : r.colors && Number.isInteger(r.colors.by) && r.colors.by < ps.length ? r.colors.by : -1;
        return k < 0 ? { index: -1, label: VOCABULARY.palette.label } : { index: k, label: `${VOCABULARY.palette.label} of ${names()[k]}` };
    }
    const storedOf = (t) => {
        const r = recipe();
        const holder = t.index >= 0 ? r.partitionings[t.index] : r;
        return (holder.colors && holder.colors.palette) || '';
    };
    /** The recipe fields that put `value` in the palette of the target. */
    function patchFor(t, value) {
        const r = recipe();
        if (t.index < 0) return { colors: patched(r.colors, { palette: value }) };
        const list = [...r.partitionings];
        list[t.index] = withColors(list[t.index], { palette: value });
        return { partitionings: list };
    }
    function previewPalette(value) {
        const t = target();
        if (t && preview) preview(patchFor(t, value));
    }
    const changeBy = (patch, label) => set({ colors: patched(recipe().colors, patch) }, label);
    by.addEventListener('change', () => changeBy({ by: by.value === 'own' ? undefined : by.value === SHADES ? SHADES : Number(by.value) },
        by.value === 'own' ? 'color groups by their own palette' : `color groups by ${by.selectedOptions[0].textContent}`));
    palette.addEventListener('change', () => {
        const t = target();
        if (!t) return;
        if (endPreview) endPreview();                      // the step is made from the recipe as it was before the previews
        set(patchFor(t, palette.value), `group palette ${palette.value || 'default colors'}`);
    });
    resetSaved.addEventListener('click', () => {
        const reset = resetGroupColors(recipe());
        if (reset) set(reset.patch, VOCABULARY.order.bulk.undo.colors);
    });

    function entriesFor(t, current) {
        if (t.index < 0 || !factor) return { entries: groupPalettes(current), colours: [] };
        const p = recipe().partitionings[t.index];
        const f = factor(t.index) || { info: null, kind: 'categorical' };
        return { entries: factorPalettes(p, f.info, f.kind, current), colours: ownColours(f.info) };
    }

    function paint() {
        const r = recipe();
        const factors = names();
        element.hidden = false;
        byLine.hidden = factors.length < 2;
        if (document.activeElement !== by) {
            by.textContent = '';
            by.appendChild(el('option', { value: 'own', text: 'Own palette' }));
            factors.forEach((n, i) => by.appendChild(el('option', { value: String(i), text: n })));
            const first = shadesFactor(r.partitionings);
            if (first >= 0) by.appendChild(el('option', { value: SHADES, text: SHADE_WORDS.choice(factors[first]) }));
            const k = inShades(r) ? SHADES : r.colors && Number.isInteger(r.colors.by) && r.colors.by < factors.length ? String(r.colors.by) : 'own';
            by.value = k;
        }
        const t = target();
        paletteLine.hidden = !t;
        const said = shades ? shades() : [];
        shadesNote.replaceChildren(...said.map((text) => el('div', { class: 'az-pop-help cgrp-shades-note', text })));
        shadesNote.hidden = !said.length;
        if (!t) { note.hidden = true; savedLine.hidden = true; return; }
        // the list is open and being walked (each step previews, which paints): leave it as it is, it is rebuilt when it closes
        if (paletteMenu.picker.isOpen()) return;
        paletteLabel.textContent = t.label;
        const stored = storedOf(t);
        const { entries, colours } = entriesFor(t, stored);
        palette._paletteColours = colours;
        fillPaletteSelect(palette, entries, stored);
        palette.setAttribute('aria-label', t.label);
        // colors the palette does not have: more than 64, fewer than groups, the default past its checked colors
        const n = typeof groups === 'function' ? groups() : 0;
        const f = t.index >= 0 && factor ? factor(t.index) : null;
        const binned = !!(f && f.kind === 'binned');
        const text = binned ? null : (r.partitionings.length === 1 || t.index < 0 ? paletteNote(stored, n, 'Groups')
            : paletteNote(stored, f && f.info && Array.isArray(f.info.levels) ? f.info.levels.length : 0, 'Levels'));
        note.textContent = text || '';
        note.hidden = !text;
        const reset = resetGroupColors(r);
        const count = reset ? reset.count : 0;
        savedLine.hidden = !count;
        saved.textContent = count ? VOCABULARY.palette.notes.saved(count) : '';
        resetSaved.textContent = VOCABULARY.order.bulk.resetColors(count);
        resetSaved.title = VOCABULARY.order.bulk.resetColorsTitle;
    }

    return { element, paint };
}
