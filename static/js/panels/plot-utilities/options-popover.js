/**
 * The shared Plot Options pop-over (WP-5a; design note options-ux-080 sections 2f, 4 and 5; operator decisions 25, 30
 * and 33): one renderer of options-schema.js on the pop-over primitive (ui/popover.js), with each kind's defaults, for
 * the Cell-Gene Plot and the Cell Count Plot. WP-5b puts the Cell Plot and Gene Plot on it.
 *
 * WHAT IT SHOWS, top to bottom (`ORDER` of the schema): Presets (Default, Publication, Bare: one step each), Text, Background, Axes, the panel's own sections, Legend,
 * Margins, Export, Apply. Each section folds (`<details>`; folding inside the pop-over moves nothing in the panel), its
 * open state kept per kind for the page's life; Presets, Text, Legend, Export and the panel's own sections start open. A common
 * section has a Reset that puts its fields back to the kind's defaults.
 *  - A field (`data-option=<id>`) edits the configuration live, one undoable step with a label (`ctx.commit`). A number
 *    box commits on change or Enter; empty is the default. A colour that follows the app theme has Auto.
 *  - A panel section is fields of the schema (`registerPanelFields`) or an element the panel made (`sections[id].element`,
 *    the Cell Count Plot's own controls), moved into the pop-over while it is open.
 *  - Export: PNG, SVG, JPEG and WEBP through exportPlot (plot-aesthetics-menu.js), at the size set or the size on screen,
 *    2x unless switched off; Download CSV.
 *  - Apply: the look to the other plots of the kind (after a question in place), and the session default
 *    (utils/session-style.js): make this plot's look the default, or go back to the built-in one.
 *
 * SESSION DEFAULT. A plot on Default (`styleDefault: true`, set by the chooser) takes the session default when it mounts
 * and whenever the default changes (`ctx.replace`, no undo step); any edit of a copied field gives it a look of its own.
 *
 * Usage (cell-gene/options.js, panels/cell-count.js):
 *   const po = mountPlotOptions({ anchor, kind, panelId, config, commit, replace, sections, exportImage, plotSize,
 *       csv, canExport, exportOff, classes });
 *   po.update();   // the configuration or the drawing changed
 *   po.destroy();
 */
import { createPopover } from '../../ui/popover.js';
import { bindNativeDrag } from './slider-gesture.js';
import {
    sectionsOf, readField, writeField, defaultOf, helpOf, isSet, pickLook, adoptLook, resolveStyle, applyPreset, PRESETS, PRESET_LABELS,
    placeholderOf, shownOf, disabledOf, hasDisabledRule, toPercent, fromPercent, resettable, readMargins, writeMargins, hasOwnPresets, readAuto, writeAuto
} from './options-schema.js';
import { exportSettings } from './plot-style.js';
import { isLightColour } from '../../utils/export-background.js';
import { currentTheme } from '../../utils/theme.js';
import { PLOT_PALETTES } from '../../utils/plot-theme.js';
import { SLIDER_STEPS, valueAt, trackValue } from '../../utils/slider-scales.js';
import { exportOptions } from './plot-options.js';
import { setSessionStyle, clearSessionStyle, hasSessionStyle, onSessionStyleChange, followLook } from '../../utils/session-style.js';

/** The image formats, in the order the Export section offers them. */
const IMAGE_FORMATS = Object.freeze(['png', 'svg', 'jpeg', 'webp']);
/** Why the JPEG button is off while the background is transparent, and what the help line says of light text on it (US spelling: interface text). */
const NO_JPEG_ALPHA = 'JPEG has no transparency. Use PNG, WebP or SVG, or turn off Transparent background.';
const TRANSPARENT_LIGHT_TEXT = 'Text is light, so this image suits a dark page. For a white page, set Text color or use the Publication preset.';

/** The plot kinds' names, as their panels are called. */
const KIND_NAMES = Object.freeze({ 'cell-gene': 'Cell-Gene', 'cell-count': 'Cell Count', 'cell-plot': 'Cell', 'gene-plot': 'Gene' });

/** Sections that start open; the rest fold until opened. */
const OPEN_FIRST = new Set(['presets', 'text', 'legend', 'export']);

/** Per kind and section, whether it was left open (for the page's life). */
const _open = new Map();

/** The mounted pop-overs, for the session default to reach. */
const _mounted = new Set();

function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v === undefined || v === null || v === false) continue;
        if (k === 'class') node.className = v;
        else if (k === 'text') node.textContent = v;
        else if (k === 'data') for (const [dk, dv] of Object.entries(v)) node.dataset[dk] = dv;
        else if (k === 'on') for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
        else if (k === 'aria') for (const [ak, av] of Object.entries(v)) node.setAttribute(`aria-${ak}`, av);
        else if (v === true) node.setAttribute(k, '');
        else node.setAttribute(k, v);
    }
    for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) node.append(c);
    return node;
}

/** '#abc' as '#aabbcc', what an <input type=color> takes. */
const sixDigits = (c) => (typeof c === 'string' && /^#[0-9a-f]{3}$/i.test(c) ? `#${[...c.slice(1)].map((h) => h + h).join('')}` : typeof c === 'string' ? c.slice(0, 7) : '#000000');

/** An undo step's label for a field set to `value`. */
function stepLabel(field, value) {
    const name = field.label.replace(/\s*\([^)]*\)\s*$/, '').toLowerCase();
    if (field.type === 'check') return `${value ? '' : 'no '}${name}`;
    return name;
}

/**
 * Mount the shared Plot Options on `anchor`.
 * @param {Object} ctx
 * @param {HTMLElement} ctx.anchor - the Plot Options button
 * @param {'cell-gene'|'cell-count'} ctx.kind
 * @param {string} ctx.panelId
 * @param {() => Object} ctx.config - the configuration now
 * @param {(next: Object, label: string) => void} ctx.commit - one undoable step
 * @param {(next: Object) => void} ctx.replace - the session default followed: no undo step
 * @param {Object<string, {title: string, element?: HTMLElement, paint?: Function, reset?: boolean}>} [ctx.sections] - the panel's sections
 * @param {(format: string, settings: Object, how?: 'full'|'shown') => void} [ctx.exportImage]
 * @param {() => ({blocked: boolean, why: string, note: string, shown: string[], size: string}|null)} [ctx.exportGuard] - the memory
 *   guard: a full export that does not fit is greyed out with `why`, `note` says so under the buttons, and `shown` formats of
 *   the plot as on screen (`size` its pixels) are offered beside them
 * @param {(sectionId: string) => string} [ctx.sectionKey] - the `data-section` of a section (the Cell Plot and Gene Plot keep their
 *   own names: 'points', not 'panel:points')
 * @param {Set<string>} [ctx.openFirst] - the sections that start open (a panel's own are shut unless named); their open state is kept per
 *   panel, not per kind. Absent: the kind's standard (Presets, Text, Legend, Export and the panel's own sections)
 * @param {(body: HTMLElement, ctl: Object) => (Function|void)} [ctx.onOpen] - after each open, with the body; may return a cleanup
 * @param {(reason: string) => void} [ctx.onClose] - after each close
 * @param {boolean} [ctx.ids] - the Cell Plot and Gene Plot's element ids on the buttons and boxes (`preset-<name>-<id>`, `download-<format>-<id>`,
 *   `copy-to-clipboard-<id>`, `apply-others-*-<id>`, `session-style-*-<id>`): their tests, the drift harness and the docs read them
 * @param {string} [ctx.guide] - a link to the guide beside the session default
 * @param {(preset: string) => string} [ctx.presetTitle] - a preset button's tooltip
 * @param {boolean} [ctx.noFollow] - the panel follows the session default itself (the Cell Plot and Gene Plot)
 * @param {{count: () => number, run: () => number}} [ctx.others] - the panel's own Apply to other plots (the kind's look is not the generic one)
 * @param {{set: () => void, clear: () => void, has: () => boolean, onDefault: () => boolean, state?: (onDefault: boolean, has: boolean) => string}} [ctx.session] - the same for the session default
 * @param {(settings: Object) => void} [ctx.copyImage] - the plot as a PNG on the clipboard (Export's Copy)
 * @param {() => {width?: number, height?: number}} [ctx.plotSize]
 * @param {() => void} [ctx.csv] - Download CSV
 * @param {() => boolean} [ctx.canExport] - whether there is a drawing to export
 * @param {() => Object} [ctx.facts] - what the panel drew now (`{drawn3d}`), for the controls that follow the view on screen
 * @param {(format: string) => string} [ctx.exportOff] - why a format is off now ('' when it is not)
 * @param {{export?: string, exportBtn?: string, csv?: string}} [ctx.classes] - the panel's own class names (test hooks)
 * @param {() => (HTMLElement|null)} [ctx.plot] - the graph: its modebar camera exports at the size and scale set here
 * @returns {{update: Function, destroy: Function, popover: Object, body: HTMLElement}}
 */
export function mountPlotOptions(ctx) {
    const { anchor, kind, panelId } = ctx;
    const classes = ctx.classes || {};
    const panelSections = ctx.sections || {};
    const controls = new Map();          // field id -> { field, input, wrap, auto? }
    const sectionEls = new Map();        // section id -> details
    const config = () => ctx.config() || {};
    let popCtl = null;                   // the pop-over's ctl while it is open (`peek`, for a slider being dragged)
    /** A slider row's drag as one transaction of the panel: previews without a step, the pop-over hidden but the row (slider-gesture.js). */
    const dragOf = (input, row, label, next) => bindNativeDrag({ input, row, transaction: ctx.transaction ? (l, o) => ctx.transaction(l, o) : null,
        label, next, ctl: () => popCtl, plot: () => (ctx.plot ? ctx.plot() : null) });

    /** The configuration `value` makes for `field`, as `set` commits it (a look of its own takes the plot off Default). */
    function fieldNext(field, value) {
        const now = config();
        const next = writeField(now, field, value, kind);
        if (field.copy !== false && field.look !== false && now.styleDefault === true) delete next.styleDefault;
        return next;
    }

    function set(field, value) {
        const now = config();
        const next = fieldNext(field, value);
        if (JSON.stringify(next) === JSON.stringify(now)) { paint(); return; }
        ctx.commit(next, stepLabel(field, value));
    }

    /**
     * The margins composite: one box and slider for all four sides while they are linked, a box for each side when they
     * are not, and the switch between. Writes the four sides at once while linked (the top one's value, as the menu did).
     */
    function marginsControl(field) {
        const num = (key, label, cls) => el('input', { type: 'number', id: `margin-${key}-${panelId}`, class: `form-control form-control-sm az-pop-num ${cls}`,
            min: field.min ?? 0, max: field.max ?? 200, step: 1, aria: { label } });
        const all = el('input', { type: 'range', id: `margin-all-${panelId}`, class: 'form-range az-pop-range', min: field.min ?? 0, max: field.max ?? 200, step: 1,
            aria: { label: 'All four sides' } });
        const allBox = num('all-input', 'All four sides', 'margin-all-box');
        const side = { t: num('top', 'Top', 'margin-input'), b: num('bottom', 'Bottom', 'margin-input'), l: num('left', 'Left', 'margin-input'), r: num('right', 'Right', 'margin-input') };
        const link = el('input', { type: 'checkbox', id: `margins-unlink-${panelId}`, class: 'form-check-input', data: { option: `${field.id}Unlinked` } });
        const sidesRow = el('div', { class: 'az-pop-margin-sides', id: `margin-sides-${panelId}` },
            [['t', 'Top (px)'], ['b', 'Bottom (px)'], ['l', 'Left (px)'], ['r', 'Right (px)']].map(([k, label]) =>
                el('div', { class: 'az-pop-field' }, el('label', { class: 'az-pop-field__label', for: side[k].id, text: label }),
                    el('span', { class: 'az-pop-field__control' }, side[k]))));
        const write = (sides, unlinked) => {
            const now = config();
            const next = writeMargins(now, field, { sides, unlinked }, kind);
            if (field.look !== false && now.styleDefault === true) delete next.styleDefault;
            if (JSON.stringify(next) === JSON.stringify(now)) { paint(); return; }
            ctx.commit(next, 'margins');
        };
        const linked = (v) => {
            if (!Number.isFinite(v)) { paint(); return; }
            const n = Math.max(field.min ?? 0, Math.min(field.max ?? 200, Math.round(v)));
            write({ ...readMargins(config(), field, kind).sides, t: n, r: n, b: n, l: n }, false);
        };
        const marginsNext = (v) => {
            const n = Math.max(field.min ?? 0, Math.min(field.max ?? 200, Math.round(v)));
            const next = writeMargins(config(), field, { sides: { ...readMargins(config(), field, kind).sides, t: n, r: n, b: n, l: n }, unlinked: false }, kind);
            if (field.look !== false && config().styleDefault === true) delete next.styleDefault;
            return next;
        };
        const marginsDrag = dragOf(all, null, () => 'margins', (v) => marginsNext(Number(v)));
        all.addEventListener('change', () => { if (!marginsDrag.swallow()) linked(Number(all.value)); });
        all.addEventListener('input', () => {
            allBox.value = all.value;
            if (marginsDrag.take(Number(all.value))) return;
            if (field.live) linked(Number(all.value));
        });
        allBox.addEventListener('change', () => linked(Number(allBox.value)));
        if (field.live) allBox.addEventListener('input', () => { if (allBox.value.trim() !== '') linked(Number(allBox.value)); });
        allBox.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); linked(Number(allBox.value)); } });
        for (const [k, box] of Object.entries(side)) {
            const commitSide = () => {
                const v = Number(box.value);
                if (box.value.trim() === '' || !Number.isFinite(v)) { paint(); return; }
                write({ ...readMargins(config(), field, kind).sides, [k]: v }, true);
            };
            box.addEventListener('change', commitSide);
            if (field.live) box.addEventListener('input', commitSide);
            box.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitSide(); } });
        }
        link.addEventListener('change', () => {
            const cur = readMargins(config(), field, kind).sides;
            // one value again: the top one
            write(link.checked ? cur : { ...cur, t: cur.t, r: cur.t, b: cur.t, l: cur.t }, link.checked);
        });
        const wrap = el('div', { class: 'az-pop-margins' },
            el('div', { class: 'az-pop-field' }, el('label', { class: 'az-pop-field__label', for: allBox.id, text: 'All sides (px)' }),
                el('span', { class: 'az-pop-field__control' }, all, allBox)),
            el('div', { class: 'az-pop-field az-pop-field--check' }, el('label', { class: 'az-pop-check', for: link.id }, link, ' Set each side separately')),
            sidesRow);
        marginsDrag.row(wrap);
        controls.set(field.id, { field, input: all, wrap, auto: null, margins: { all, allBox, side, link, sidesRow } });
        return wrap;
    }

    /**
     * A scaled field (the point size): a slider on a log scale, a number box that takes any value, and Auto. Each is one step of
     * the field: the slider writes the snapped value as it moves, the box on change, and either ends Auto; Auto sets the switch and
     * lets the plot work the value out (the field's apply hook). Ids as the panel's grid had them: `<domId>`, `<domId>-input`,
     * `<domId>-auto`.
     */
    function scaledControl(field, id) {
        const { scale } = field;
        const idOf = (suffix) => `${field.domId}-${suffix}-${panelId}`;
        const write = (value, auto) => {
            const now = config();
            let next = value === undefined ? now : writeField(now, field, value, kind);
            next = writeAuto(next, field, auto);
            if (JSON.stringify(next) === JSON.stringify(now)) { paint(); return; }
            ctx.commit(next, stepLabel(field, value));
        };
        const slider = el('input', { type: 'range', id, class: 'form-range az-pop-range', min: 0, max: SLIDER_STEPS, step: 1, data: { option: field.id },
            aria: { label: `${field.label} (log scale)` },
            on: { input: () => {
                const value = field.snap(valueAt(scale, slider.value), config(), true);
                if (drag.take(value)) { box.value = String(value); return; }
                write(value, false);
            } } });
        const box = el('input', { type: 'number', id: idOf('input'), class: 'form-control form-control-sm az-pop-num', min: 0, step: 'any', data: { option: `${field.id}Number` },
            on: { change: () => {
                const v = Number(box.value);
                if (box.value.trim() === '' || !Number.isFinite(v) || !(v > 0)) { paint(); return; }
                write(field.snap(v, config(), false), false);
            } } });
        const autoBtn = el('button', { type: 'button', id: idOf('auto'), class: 'btn btn-sm btn-outline-secondary az-pop-auto point-auto-btn', data: { auto: field.id },
            aria: { pressed: 'false' }, on: { click: () => write(undefined, true) } }, 'Auto');
        const drag = dragOf(slider, null, () => stepLabel(field, 0), (value) => writeAuto(fieldNext(field, value), field, false));
        const wrap = el('div', { class: 'az-pop-field az-pop-field--scaled', data: { concept: field.concept } },
            el('label', { class: 'az-pop-field__label', for: box.id, text: field.label }),
            el('span', { class: 'az-pop-field__control' }, slider, box, autoBtn));
        drag.row(wrap);
        controls.set(field.id, { field, input: slider, wrap, auto: null, scaled: { slider, box, autoBtn } });
        return wrap;
    }

    function fieldControl(field) {
        const id = field.domId ? `${field.domId}-${panelId}` : `po-${panelId}-${field.id}`;
        const help = helpOf(field, kind);
        const helpEl = help || typeof field.help === 'function' || (field.disabled && !field.quiet) ? el('small', { class: 'az-pop-help', id: field.helpId ? `${field.helpId}-${panelId}` : null, text: help }) : null;
        if (field.type === 'margins') return marginsControl(field);
        if (field.type === 'scaled') return scaledControl(field, id);
        let input;
        let wrap;
        let auto = null;
        let rangeDrag = null;
        if (field.type === 'check') {
            input = el('input', { type: 'checkbox', id, class: 'form-check-input', data: { option: field.id }, on: { change: () => set(field, input.checked) } });
            wrap = el('div', { class: 'az-pop-field az-pop-field--check' }, el('label', { class: 'az-pop-check', for: id }, input, ` ${field.label}`), helpEl);
        } else {
            if (field.type === 'select') {
                // a choice whose value is null is Auto: it writes absent (its option's value is '')
                input = el('select', { id, class: 'form-select form-select-sm', data: { option: field.id },
                    on: { change: () => set(field, input.value === '' && field.choices.some(([v]) => v === null) ? null : input.value) } },
                    field.choices.map(([v, t]) => el('option', { value: v === null ? '' : v, text: t })));
            } else if (field.type === 'color') {
                // `live`: the plot follows the picker while it is dragged (the Cell Plot and Gene Plot always did)
                input = el('input', { type: 'color', id, class: 'form-control form-control-sm form-control-color', data: { option: field.id },
                    on: { change: () => set(field, input.value), ...(field.live ? { input: () => set(field, input.value) } : {}) } });
                if (defaultOf(field, kind) === null) {
                    auto = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-pop-auto', data: { auto: field.id },
                        title: 'Follow the app theme', aria: { pressed: 'false' }, on: { click: () => set(field, null) } }, 'Auto');
                }
            } else if (field.type === 'range') {
                // a slider and a number box that say the same value; either commits one step (Cell Plot's sliders too, WP-5b)
                // percent: the slider and the box show 100 times the stored fraction
                const pc = field.percent === true;
                const scale = (v) => (v === undefined || v === null ? v : pc ? v * 100 : v);
                const unscale = (v) => (v === null ? v : pc ? fromPercent(v) : v);
                // with a domId the slider has it and the box `<domId>-input` (the margins' way); `live`: the plot follows the slider as it moves
                const box = el('input', { type: 'number', id: field.domId ? `${field.domId}-input-${panelId}` : id, class: 'form-control form-control-sm az-pop-num',
                    data: { option: `${field.id}Number` }, min: scale(field.min), max: scale(typeof field.typedMax === 'number' ? field.typedMax : field.max),
                    step: scale(field.step) ?? 'any', aria: { label: field.label } });
                input = el('input', { type: 'range', id: field.domId ? id : null, class: 'form-range az-pop-range', data: { option: field.id }, min: scale(field.min), max: scale(field.max),
                    step: scale(field.step) ?? 'any', aria: { label: field.label },
                    on: { input: () => {
                        box.value = input.value;
                        // a pointer drag is one transaction of the panel, drawn as it moves whether or not the field is `live`
                        if (rangeDrag.take(unscale(Number(input.value)))) return;
                        if (field.live) set(field, unscale(Number(input.value)));
                    }, change: () => { if (!rangeDrag.swallow()) set(field, unscale(Number(input.value))); } } });
                rangeDrag = dragOf(input, null, () => stepLabel(field, 0), (value) => fieldNext(field, value));
                const commitBox = () => {
                    const raw = box.value.trim();
                    const v = raw === '' ? null : Number(raw);
                    // `ignoreBelow` (as a number box): a value under the least is not taken, the box goes back
                    if (v !== null && (!Number.isFinite(v) || (field.ignoreBelow && unscale(v) < field.min))) { paint(); return; }
                    set(field, unscale(v));
                };
                box.addEventListener('change', commitBox);
                box.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitBox(); } });
                auto = box;          // painted with the slider
            } else {
                const number = field.type === 'number';
                input = el('input', { type: number ? 'number' : 'text', id, class: `form-control form-control-sm ${number ? 'az-pop-num' : 'az-pop-text'}`,
                    data: { option: field.id }, autocomplete: 'off',
                    ...(number ? { min: field.min, max: field.max, step: field.step ?? 'any' } : { maxlength: field.maxlength }) });
                const commitIt = () => {
                    const raw = input.value.trim();
                    if (!number) { set(field, raw); return; }
                    if (raw === '') { set(field, null); return; }
                    const v = Number(raw);
                    // `ignoreBelow`: a value under the least is not taken (the box goes back), rather than made the least
                    if (!Number.isFinite(v) || (field.ignoreBelow && v < field.min)) { paint(); return; }
                    set(field, v);
                };
                input.addEventListener('change', commitIt);
                // `live`: the plot follows each keystroke (the Cell Plot and Gene Plot's boxes always did); with ignoreBelow a half-typed value under the least is not taken
                if (field.live) input.addEventListener('input', commitIt);
                input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); commitIt(); } });
            }
            wrap = el('div', { class: `az-pop-field az-pop-field--${field.type}` },
                el('label', { class: 'az-pop-field__label', for: id, text: field.label }),
                el('span', { class: 'az-pop-field__control' }, input, auto), helpEl);
            if (field.type === 'range') rangeDrag.row(wrap);
        }
        if (field.concept) wrap.dataset.concept = field.concept;      // one name per concept on every plot (options-vocabulary.js)
        controls.set(field.id, { field, input, wrap, auto });
        return wrap;
    }

    // ---------------------------------------------------------------- Export and Apply
    // with a memory guard (the Cell Plot and Gene Plot) the buttons keep the ids their tests and the drift harness read
    const imageBtns = IMAGE_FORMATS.map((format) => el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary az-pop-export-btn ${classes.exportBtn || ''}`,
        id: ctx.ids ? `download-${format}-${panelId}` : null, data: { format, how: 'full' }, on: { click: () => exportAs(format) } }, format.toUpperCase()));
    const guardNote = el('div', { class: 'az-pop-help export-memory-note', role: 'note' });
    const transparentNote = el('small', { class: 'az-pop-help az-pop-transparent-note', role: 'note', hidden: true });
    const shownBtns = IMAGE_FORMATS.filter((f) => f === 'png' || f === 'svg').map((format) => el('button', { type: 'button',
        class: `btn btn-sm btn-outline-secondary az-pop-export-btn ${classes.exportBtn || ''}`, id: ctx.ids ? `download-shown-${format}-${panelId}` : null, data: { format, how: 'shown' },
        title: 'The plot as it is on screen; needs only its pixels', on: { click: () => exportAs(format, 'shown') } }, format.toUpperCase()));
    const shownLabel = el('span', { class: 'az-pop-help' });
    const shownRow = el('div', { class: 'az-pop-buttons export-shown-row' }, shownLabel, shownBtns);
    // Copy: the plot as a PNG on the clipboard, at Export's size (plot-aesthetics-menu.js copyPlotToClipboard, passed in)
    const copyBtn = ctx.copyImage ? el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary az-pop-copy-btn', id: ctx.ids ? `copy-to-clipboard-${panelId}` : null,
        on: { click: () => ctx.copyImage(exportSettings(resolveStyle(config(), kind), ctx.plotSize ? ctx.plotSize() : {})) } }, 'Copy') : null;
    const csvBtn = ctx.csv ? el('button', { type: 'button', class: `btn btn-sm btn-outline-secondary az-pop-csv-btn ${classes.csv || ''}`, on: { click: () => ctx.csv() } }, 'Download CSV') : null;

    function exportAs(format, how = 'full') {
        if (!ctx.exportImage) return;
        const style = resolveStyle(config(), kind);
        ctx.exportImage(format, exportSettings(style, ctx.plotSize ? ctx.plotSize() : {}), how);
    }

    const others = () => {
        if (ctx.others) return { length: ctx.others.count() };
        const pm = typeof window !== 'undefined' ? window.PanelManager : null;
        if (!pm || typeof pm.getActivePanels !== 'function') return [];
        return pm.getActivePanels().filter((p) => p && p.getType && p.getType() === kind && p.getId() !== panelId);
    };
    const name = KIND_NAMES[kind] || kind;
    const eid = (base) => (ctx.ids ? `${base}-${panelId}` : null);
    const applyBtn = el('button', { type: 'button', id: eid('apply-others'), class: 'btn btn-sm btn-outline-secondary az-pop-apply-others' }, `Apply to other ${name} plots`);
    const askText = el('span', { class: 'az-pop-help', id: eid('apply-others-text') });
    const askYes = el('button', { type: 'button', id: eid('apply-others-yes'), class: 'btn btn-sm btn-primary az-pop-apply-yes' }, 'Apply');
    const askNo = el('button', { type: 'button', id: eid('apply-others-no'), class: 'btn btn-sm btn-outline-secondary az-pop-apply-no' }, 'Cancel');
    const ask = el('div', { class: 'az-pop-ask', id: eid('apply-others-ask'), hidden: true }, askText, el('span', { class: 'az-pop-ask__buttons' }, askYes, askNo));
    const applyDone = el('div', { class: 'az-pop-help az-pop-apply-done', id: eid('apply-others-done'), role: 'status', aria: { live: 'polite' } });
    const sessionState = el('div', { class: 'az-pop-help az-pop-session-state', id: eid('session-style-state') });
    const sessionSet = el('button', { type: 'button', id: eid('session-style-set'), class: 'btn btn-sm btn-outline-secondary az-pop-session-set',
        title: 'Every plot on Default takes this look, now and when you change it. Plots with a look of their own keep it. It lasts for the session and travels with links, the autosave and panel sets.' }, 'Make this the session default');
    const sessionReset = el('button', { type: 'button', id: eid('session-style-reset'), class: 'btn btn-sm btn-outline-secondary az-pop-session-reset' }, 'Back to built-in');
    applyBtn.addEventListener('click', () => {
        const n = others().length;
        applyDone.textContent = '';
        if (!n) { applyDone.textContent = `There are no other ${name} plots.`; return; }
        askText.textContent = `Replace the look of ${n} other plot${n === 1 ? '' : 's'} with this one's?`;
        ask.hidden = false;
        applyBtn.hidden = true;
        askYes.focus();
    });
    askNo.addEventListener('click', () => { ask.hidden = true; applyBtn.hidden = false; applyBtn.focus(); });
    askYes.addEventListener('click', () => {
        ask.hidden = true;
        applyBtn.hidden = false;
        const n = ctx.others ? ctx.others.run() : applyToOthers();
        applyDone.textContent = `Applied to ${n} plot${n === 1 ? '' : 's'}.`;
        applyBtn.focus();
    });
    sessionSet.addEventListener('click', () => {
        if (ctx.session) { ctx.session.set(); paint(); return; }
        const now = config();
        setSessionStyle(kind, now);
        // its look is the default now: it follows it from here
        if (now.styleDefault !== true) ctx.replace({ ...now, styleDefault: true });
        paint();
    });
    sessionReset.addEventListener('click', () => { if (ctx.session) ctx.session.clear(); else clearSessionStyle(kind); paint(); });

    /** The look of this plot on every other plot of the kind; returns how many. */
    function applyToOthers() {
        const look = pickLook(config(), kind);
        const list = others();
        for (const p of list) {
            const next = adoptLook(p.getConfig(), look, kind);
            delete next.styleDefault;                      // a look of its own, whatever the default is
            const mine = mountedOf(p.getId());
            if (mine) mine.replace(next); else p.setConfig(next);
        }
        return list.length;
    }

    // ---------------------------------------------------------------- the sections
    const root = el('div', { class: `az-pop-options az-pop-options--${kind}`, data: { kind } });
    // An empty number box shows its default (a placeholder); its arrows step from that, not from the minimum (`stepFrom`)
    const stepFrom = (t) => t && t.matches && t.matches('input[type="number"][data-step-from]') && t.value === '';
    let primed = null;
    let formatsRow = null;               // the Export formats: the guard's note and the as-shown row go under it, only while there is something to say
    root.addEventListener('keydown', (e) => {
        if ((e.key !== 'ArrowUp' && e.key !== 'ArrowDown') || !stepFrom(e.target)) return;
        const t = e.target;
        e.preventDefault();
        t.value = t.dataset.stepFrom;
        if (e.key === 'ArrowUp') t.stepUp(); else t.stepDown();
        t.dispatchEvent(new Event('change', { bubbles: true }));
    });
    // the same with the mouse: a press on the arrows puts the default in first, and a press that steps nothing takes it out again
    root.addEventListener('pointerdown', (e) => {
        if (!stepFrom(e.target) || e.clientX < e.target.getBoundingClientRect().right - 24) return;
        e.target.value = e.target.dataset.stepFrom;
        primed = e.target;
    }, true);
    root.addEventListener('input', (e) => { if (e.target === primed) primed = null; }, true);
    root.addEventListener('pointerup', () => setTimeout(() => {
        const t = primed;
        primed = null;
        if (t && t.value === t.dataset.stepFrom) t.value = '';
    }, 0), true);
    for (const sec of sectionsOf(kind)) {
        const own = sec.panel ? panelSections[sec.id] : null;
        if (sec.panel && !own) continue;
        const title = sec.panel ? own.title : sec.title;
        const key = ctx.openFirst ? `${kind}:${panelId}:${sec.id}` : `${kind}:${sec.id}`;
        const open = _open.has(key) ? _open.get(key) : ctx.openFirst ? ctx.openFirst.has(sec.id) : (sec.panel || OPEN_FIRST.has(sec.id));
        const details = el('details', { class: `az-pop-section${sec.id === 'export' && classes.export ? ` ${classes.export}` : ''}`, data: { section: ctx.sectionKey ? ctx.sectionKey(sec.id) : sec.id, panel: panelId }, open },
            el('summary', { class: 'az-pop-section__title', text: title }));
        details.addEventListener('toggle', () => _open.set(key, details.open));
        const body = el('div', { class: 'az-pop-section__body' });
        if (own && own.element) body.append(own.element);
        for (const f of sec.fields) if (!f.hidden) body.append(fieldControl(f));      // `hidden`: a stored value no control edits (Bare)
        if (sec.id === 'export') {
            formatsRow = el('div', { class: 'az-pop-buttons az-pop-export-formats' }, imageBtns, copyBtn);
            body.prepend(formatsRow);
            if (csvBtn) body.append(el('div', { class: 'az-pop-buttons' }, csvBtn));
        }
        if (sec.id === 'presets') {
            body.append(el('div', { class: 'az-pop-buttons az-pop-presets' }, PRESETS.map((p) => el('button', { type: 'button',
                class: 'btn btn-sm btn-outline-secondary az-pop-preset', id: ctx.ids ? `preset-${p}-${panelId}` : null, title: ctx.presetTitle ? ctx.presetTitle(p) : null,
                data: { preset: p }, on: { click: () => preset(p) } }, PRESET_LABELS[p]))));
        }
        if (sec.id === 'apply') {
            body.append(el('div', { class: 'az-pop-buttons' }, applyBtn), ask, applyDone,
                sessionState, el('div', { class: 'az-pop-buttons' }, sessionSet, sessionReset),
                ctx.guide ? el('a', { class: 'az-pop-help', href: ctx.guide, target: '_blank', rel: 'noopener', title: 'Guide: the session default style' }, 'Guide') : null);
        }
        // a panel's own section has a Reset when the panel says so (`sections[id].reset`)
        if (sec.id !== 'presets' && (!sec.panel || (own && own.reset)) && resettable(sec.fields).length) {
            const reset = el('button', { type: 'button', class: 'btn btn-sm btn-link az-pop-reset', data: { reset: sec.id },
                id: ctx.sectionKey ? `reset-section-${ctx.sectionKey(sec.id)}-${panelId}` : null,
                on: { click: () => resetSection(sec) } }, 'Reset');
            body.append(el('div', { class: 'az-pop-section__foot' }, reset));
        }
        details.append(body);
        sectionEls.set(sec.id, details);
        root.append(details);
    }

    /**
     * A preset is one undoable step. Publication and Bare give the plot a look of its own; Default puts it back on the
     * session default (the built-in look when none is set), as Cell Plot's Default does.
     */
    function preset(name) {
        const now = config();
        const own = kindPresets();
        const next = own ? applyPreset(now, name, kind) : name === 'default' ? followLook(now, kind) : applyPreset(now, name, kind);
        if (!own && name !== 'default') delete next.styleDefault;
        if (JSON.stringify(next) === JSON.stringify(now)) return;
        ctx.commit(next, `${PRESET_LABELS[name].toLowerCase()} preset`);
    }

    /** Whether the kind has presets of its own (they decide everything, Default and the session default included). */
    const kindPresets = () => hasOwnPresets(kind);

    function resetSection(sec) {
        const now = config();
        let next = now;
        for (const f of resettable(sec.fields)) next = f.type === 'margins' ? writeMargins(next, f, { sides: defaultOf(f, kind, now), unlinked: false }, kind) : writeField(next, f, null, kind);
        if (sec.fields.some((f) => f.copy !== false && f.look !== false) && now.styleDefault === true) delete next.styleDefault;
        if (JSON.stringify(next) === JSON.stringify(now)) return;
        ctx.commit(next, `reset ${sec.title.toLowerCase()}`);
    }

    // ---------------------------------------------------------------- paint
    function paint() {
        const c = config();
        // what the panel drew (its 3D gate may have drawn a stored 3D in 2D): the controls follow the view on screen, not the stored one
        const env = { panelId, kind, ...(ctx.facts ? ctx.facts() : {}) };
        for (const { field, input, wrap, auto, margins, scaled } of controls.values()) {
            const hide = typeof field.when === 'function' ? !field.when(c, kind, env) : false;
            wrap.hidden = hide;
            const off = disabledOf(field, c, env, kind);
            if (margins) { paintMargins(field, c, margins, off); continue; }
            if (scaled) { paintScaled(field, c, scaled, off); continue; }
            const v = readField(c, field, kind);
            const shown = shownOf(field, c, env);
            input.disabled = !!off;
            // a select's entries a case cannot take: `field.choiceOff(config, env)` is `{value: reason}`
            if (field.type === 'select' && typeof field.choiceOff === 'function') {
                const offBy = field.choiceOff(c, env) || {};
                for (const o of input.options) { o.disabled = !!offBy[o.value]; if (offBy[o.value]) o.title = offBy[o.value]; else o.removeAttribute('title'); }
            }
            if (auto && auto !== input && auto.tagName === 'BUTTON') auto.disabled = !!off;
            const helpEl = wrap.querySelector('.az-pop-help');
            // a disabled control says why in its help line (`quiet`: only in its tooltip, another field of the group has the line)
            if (helpEl && field.disabled && !field.quiet) helpEl.textContent = off || helpOf(field, kind);
            // a help that follows the plot (a function of the configuration and the panel's facts) is written at every paint
            if (helpEl && typeof field.help === 'function') helpEl.textContent = field.help(c, env, kind);
            if (field.disabled) { if (off) input.title = off; else input.removeAttribute('title'); }
            // a control its kind's rule switches off (a pie has no axes) says why, on a line of its own, and in its tooltip
            if (!field.disabled && hasDisabledRule(kind)) {
                let why = wrap.querySelector('.az-pop-why');
                if (off && !why) { why = el('small', { class: 'az-pop-help az-pop-why' }); wrap.append(why); }
                if (why) { why.textContent = off; why.hidden = !off; }
                if (off) { input.title = off; input.dataset.why = '1'; } else if (input.dataset.why) { input.removeAttribute('title'); delete input.dataset.why; }
            }
            if (field.type === 'check') input.checked = v === null && shown !== undefined ? !!shown : !!v;
            else if (field.type === 'range') {
                // an unset range with a placeholder: the box is empty and shows it; the slider stands at stepFrom, else at
                // the placeholder's number. Moving either sets the value (Cell-Gene's Largest dot says an old link's px)
                const ph = v === null || v === undefined ? placeholderOf(field, c, env) : null;
                if (ph !== null) {
                    const at = typeof field.stepFrom === 'number' ? field.stepFrom : Number(ph);
                    if (document.activeElement !== input) input.value = String(Number.isFinite(at) ? (field.percent ? toPercent(at) : at) : input.min);
                    if (document.activeElement !== auto) auto.value = '';
                    auto.placeholder = String(ph);
                } else {
                    // an unset range whose field says what it stands for (`shown`, the Focused size and edge width): both show it
                    const val = (v === null || v === undefined) && shown !== undefined && shown !== null && shown !== '' ? shown : v;
                    const shownV = val === null || val === undefined ? val : field.percent ? toPercent(val) : val;
                    if (document.activeElement !== input) input.value = String(shownV);
                    if (document.activeElement !== auto) auto.value = String(shownV);
                    auto.removeAttribute('placeholder');
                }
                auto.disabled = !!off;
            }
            else if (field.type === 'color') {
                const isAuto = v === null;
                input.value = sixDigits(isAuto && shown ? shown : (v ?? '#000000'));
                if (auto) {
                    auto.setAttribute('aria-pressed', String(isAuto));
                    auto.classList.toggle('active', isAuto);
                }
                input.classList.toggle('az-pop-color--auto', isAuto);
            } else if (field.type === 'select') input.value = v === null || v === undefined ? '' : String(v);
            else if (document.activeElement !== input) {
                // an unset number shows what it stands for when the field says so (`shown`), else an empty box with a placeholder
                const showing = (v === null || v === undefined) && shown !== undefined && shown !== '' && shown !== null ? shown : v;
                input.value = showing === null || showing === undefined ? '' : String(showing);
            }
            if (field.type === 'text' && field.placeholder) input.placeholder = String(placeholderOf(field, c, env) ?? '');
            if (field.type === 'number') {
                const ph = placeholderOf(field, c, env) ?? (defaultOf(field, kind, c) !== null ? defaultOf(field, kind, c) : null);
                if (ph !== null) input.placeholder = String(ph); else input.removeAttribute('placeholder');
                const from = typeof field.stepFrom === 'function' ? field.stepFrom(c, env) : typeof field.stepFrom === 'number' ? field.stepFrom : field.stepFrom ? ph : null;
                if (from !== null) input.dataset.stepFrom = String(from); else delete input.dataset.stepFrom;
            }
        }
        for (const [id, details] of sectionEls) {
            const sec = sectionsOf(kind).find((s) => s.id === id);
            if (!sec) continue;
            const own = sec.panel ? panelSections[id] : null;
            const fields = sec.fields;
            const anyShown = (own && own.element) || fields.some((f) => controls.has(f.id) && !controls.get(f.id).wrap.hidden) || id === 'export' || id === 'apply' || id === 'presets';
            details.hidden = !anyShown || (own && typeof own.when === 'function' && !own.when(c, env));
            if (own && typeof own.paint === 'function') own.paint();
            const reset = details.querySelector('.az-pop-reset');
            if (reset) reset.disabled = !resettable(fields).some((f) => isSet(c, f, kind));
        }
        const can = ctx.canExport ? ctx.canExport() : true;
        const guard = ctx.exportGuard ? ctx.exportGuard() : null;
        // Transparent background: JPEG has no alpha (it would be black), so its button is off with the reason; light text on it is said
        const style = resolveStyle(c, kind);
        const clear = style.exportTransparent !== false;
        const transparentCtl = controls.get('exportTransparent');
        if (transparentCtl) {
            if (!transparentNote.isConnected) transparentCtl.wrap.append(transparentNote);
            const text = style.textColor || PLOT_PALETTES[currentTheme() === 'dark' ? 'dark' : 'light'].textColor;
            transparentNote.textContent = clear && isLightColour(text) ? TRANSPARENT_LIGHT_TEXT : '';
            transparentNote.hidden = !transparentNote.textContent;
        }
        for (const b of imageBtns) {
            const off = guard && guard.blocked ? guard.why : ((ctx.exportOff ? ctx.exportOff(b.dataset.format) : '') || (clear && b.dataset.format === 'jpeg' ? NO_JPEG_ALPHA : ''));
            b.disabled = !can || !!off;
            b.setAttribute('aria-disabled', String(b.disabled));
            if (off) b.title = off; else b.removeAttribute('title');
        }
        guardNote.textContent = guard && guard.note ? guard.note : '';
        guardNote.classList.toggle('text-danger', !!(guard && guard.blocked));
        guardNote.classList.toggle('text-warning-emphasis', !!(guard && guard.note && !guard.blocked));
        const showShown = !!(guard && guard.shown && guard.shown.length);
        if (formatsRow) {
            guardNote.hidden = false;
            shownRow.hidden = false;
            if (guard && guard.note) { if (!guardNote.isConnected) formatsRow.after(guardNote); } else guardNote.remove();
            if (showShown) { if (!shownRow.isConnected) (guardNote.isConnected ? guardNote : formatsRow).after(shownRow); } else shownRow.remove();
        }
        if (showShown) {
            shownLabel.textContent = `As shown (${guard.size}):`;
            for (const b of shownBtns) b.hidden = !guard.shown.includes(b.dataset.format);
        }
        if (csvBtn) csvBtn.disabled = !can;
        if (copyBtn) copyBtn.disabled = !can;
        if (ctx.presetTitle) for (const b of root.querySelectorAll('.az-pop-preset')) b.title = ctx.presetTitle(b.dataset.preset);
        const onDefault = ctx.session ? ctx.session.onDefault() : c.styleDefault === true;
        const hasSession = ctx.session ? ctx.session.has() : hasSessionStyle(kind);
        sessionState.textContent = ctx.session && ctx.session.state ? ctx.session.state(onDefault, hasSession)
            : onDefault ? (hasSession ? 'On Default: this plot follows the session default.' : 'On Default (built-in).') : 'Own style.';
        sessionReset.hidden = !hasSession;
    }

    function paintScaled(field, c, s2, off) {
        const v = readField(c, field, kind);
        const isAuto = readAuto(c, field);
        if (document.activeElement !== s2.slider) s2.slider.value = String(v === null ? 0 : trackValue(field.scale, v));
        if (document.activeElement !== s2.box) s2.box.value = v === null ? '' : String(v);
        s2.box.classList.toggle('is-auto', isAuto);
        s2.autoBtn.classList.toggle('active', isAuto);
        s2.autoBtn.setAttribute('aria-pressed', String(isAuto));
        for (const e of [s2.slider, s2.box, s2.autoBtn]) e.disabled = !!off;
    }

    function paintMargins(field, c, m, off) {
        const { sides, unlinked } = readMargins(c, field, kind);
        const set = (el2, v) => { if (document.activeElement !== el2) el2.value = String(v); };
        set(m.all, sides.t);
        set(m.allBox, sides.t);
        for (const k of ['t', 'r', 'b', 'l']) set(m.side[k], sides[k]);
        m.all.disabled = unlinked || !!off;
        m.allBox.disabled = unlinked || !!off;
        m.link.checked = unlinked;
        m.sidesRow.hidden = !unlinked;
    }

    const popover = createPopover({
        anchor, name: 'plot-options', title: 'Plot Options',
        onClose: ctx.onClose,
        render: (host, ctl) => {
            host.appendChild(root);
            popCtl = ctl;
            paint();
            const own = ctx.onOpen ? ctx.onOpen(host, ctl) : undefined;
            return () => { popCtl = null; if (typeof own === 'function') own(); };
        }
    });

    const me = {
        panelId, kind, config,
        replace: (next) => ctx.replace(next),
        follow() {
            const c = config();
            if (c.styleDefault !== true) return;
            const next = followLook(c, kind);
            if (JSON.stringify(next) !== JSON.stringify(c)) ctx.replace(next);
        }
    };
    if (!ctx.noFollow) _mounted.add(me);
    // the modebar camera (plot-aesthetics-menu.js registerCameraExport) exports at Export's size and scale too
    const gd = ctx.plot ? ctx.plot() : null;
    if (gd) gd.__exportOptions = () => exportOptions(exportSettings(resolveStyle(config(), kind), ctx.plotSize ? ctx.plotSize() : {}));
    // a plot on Default takes the session default when it is made (after the panel's own set-up)
    setTimeout(() => { if (_mounted.has(me)) me.follow(); }, 0);

    return {
        update: paint,
        popover,
        body: root,
        destroy() {
            _mounted.delete(me);
            popover.destroy();
        }
    };
}

function mountedOf(panelId) {
    for (const m of _mounted) if (m.panelId === panelId) return m;
    return null;
}

// The session default was set, changed, reset or loaded: the plots on Default follow it
onSessionStyleChange(() => { for (const m of [..._mounted]) m.follow(); });
