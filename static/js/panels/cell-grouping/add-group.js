/**
 * Add group (0.8.2 UX 2.6, model 2.6): a dialog that makes a custom group with 0 cells by choosing one level per factor, a level
 * the data lacks included (typed, read by `canonLabel` as the engine reads it). The pure parts (what a factor offers, what the
 * typed text means, what the status box says) are exported for Node; `createAddGroup` is the pop-over.
 */
import { createPopover } from '../../ui/popover.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { parseLevelId } from '../../utils/level-id.js';
import { typedLevelId, duplicateOf, addGroup } from '../../utils/grouping-order.js';
import { keyNamer, levelLabeller, sourceName } from '../../utils/cell-grouping.js';
import { toHex } from './colours.js';

const A = VOCABULARY.order.add;
const TYPED = '__typed__';
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;

/** The text of a category id, or null for an id that is not one. */
const textOf = (id) => { const l = parseLevelId(id); return l && l.kind === 'category' ? l.text : null; };

/**
 * What the factor `i` offers to choose, from the recipe and the reply it was made from.
 * @returns {{options: {id: string, label: string}[], typed: boolean, numeric: boolean, kept: boolean}}
 *   `typed`: a value may be typed (a categorical column with no kept list); `numeric`: its categories are numbers; `kept`: it has a kept list
 */
// export-unused-ok: the Node test holds what the dialog and its questions say
export function factorChoices(recipe, reply, i, titleOf) {
    const p = recipe.partitionings[i];
    const info = (reply.partitionings && reply.partitionings[i]) || { levels: [] };
    const label = levelLabeller(recipe, reply, titleOf);
    const renamed = (id) => (p.labels && typeof p.labels[id] === 'string' && p.labels[id] !== '' ? p.labels[id] : label(i, id));
    const ids = Array.isArray(info.order) && info.order.length ? info.order : (info.levels || []);
    const options = ids.map((id) => ({ id, label: renamed(id) }));
    const column = p.source.type === 'obs' && !p.binning && !info.boolean;
    const cats = (info.levels || []).map(textOf).filter((t) => t !== null);
    const numeric = cats.length > 0 && cats.every((t) => NUMBER.test(t) && String(Number(t)) === t);
    return { options, typed: column && !Array.isArray(p.levels), numeric, kept: column && Array.isArray(p.levels) };
}

/**
 * What the typed text says: the id it makes and the line that tells how it is read.
 * @returns {{id: ?string, line: string, warn: boolean, spaces: boolean, refused: boolean, empty: boolean}}
 */
// export-unused-ok: the Node test holds what the dialog and its questions say
export function typedReading(text, { numeric, factor }) {
    if (typeof text !== 'string' || text === '') return { id: null, line: '', warn: false, spaces: false, refused: false, empty: true };
    const got = typedLevelId(text, { numeric });
    if (got.error) return { id: null, line: A.notNumber(factor), warn: true, spaces: false, refused: true, empty: false };
    if (got.kind === 'number') return { id: got.id, line: A.readNumber(String(got.value)), warn: false, spaces: false, refused: false, empty: false };
    if (got.spaces) {
        const start = text !== text.trimStart();
        const end = text !== text.trimEnd();
        const where = start && end ? A.spaceWhere.both : (start ? A.spaceWhere.start : A.spaceWhere.end);
        return { id: got.id, line: A.readSpace(text, where), warn: true, spaces: true, refused: false, empty: false };
    }
    return { id: got.id, line: A.readText(text), warn: false, spaces: false, refused: false, empty: false };
}

/**
 * The status box and whether Add group is enabled, for the levels chosen so far.
 * @param {(string|null)[]} ids - the level id chosen for each factor (null: none, or a typed value not yet read)
 * @param {boolean} refused - a typed value was refused
 * @param {Object} ord - `orderOf`'s result
 * @returns {{text: string, enabled: boolean, exists: ?Object}}
 */
// export-unused-ok: the Node test holds what the dialog and its questions say
export function addStatus(ids, refused, ord) {
    if (refused || ids.some((id) => !id)) return { text: A.statusNone, enabled: false, exists: null };
    const dup = duplicateOf(ord, ids);
    if (!dup) return { text: A.statusNew, enabled: true, exists: null };
    if (dup.reason === 'limit') return { text: A.statusLimit(dup.limit), enabled: false, exists: null };
    return { text: A.statusExists(dup.group.name, dup.group.n), enabled: false, exists: dup.group };
}

/**
 * The Add group dialog, anchored to `anchor`.
 * @param {Object} opts
 * @param {Function} opts.el - the DOM builder
 * @param {HTMLElement} opts.anchor
 * @param {() => ?{recipe: Object, reply: Object, ord: Object}} opts.model - the grouping as drawn now; null while there is none
 * @param {(recipe: Object) => string} [opts.titleOf]
 * @param {(patch: Object, label: string, opts: {said: string}) => void} opts.set - one undo step of the recipe
 * @param {(key: string[]) => void} opts.show - scroll to the group's row, focus and tint it
 * @param {(source: Object) => string|undefined} opts.sourceTitle
 */
export function createAddGroup({ el, anchor, model, set, show, sourceTitle }) {
    return createPopover({ anchor, name: 'add-group', title: A.title, wide: true,
        render: (body, ctl) => {
            const m = model();
            if (!m) { ctl.close(); return; }
            const { recipe, reply, ord } = m;
            const fieldName = (i) => sourceName(recipe.partitionings[i].source, sourceTitle);
            const choices = recipe.partitionings.map((_, i) => factorChoices(recipe, reply, i, sourceTitle));
            const state = recipe.partitionings.map(() => ({ id: '', typed: false, text: '' }));
            let nameText = '';
            let colour = null;
            const status = el('div', { class: 'cgg-add__status', role: 'status' });
            const addButton = el('button', { type: 'button', class: 'btn btn-sm btn-primary cgg-add__go' }, A.button);
            const cancel = el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary' }, A.cancel);
            const nameBox = el('input', { type: 'text', class: 'form-control form-control-sm cgg-add__name', aria: { label: A.name }, autocomplete: 'off' });
            const swatch = el('input', { type: 'color', class: 'cgg-add__color', value: '#969696', aria: { label: A.color } });
            const auto = el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-add__auto', title: A.autoTitle }, A.auto);
            const rows = [];

            const keyNow = () => state.map((s, i) => (s.typed ? readings[i].id : (s.id || null)));
            const readings = state.map(() => ({ id: null, empty: true, refused: false, line: '', warn: false, spaces: false }));
            const generated = keyNamer(recipe, reply, sourceTitle, true);
            const shownName = keyNamer(recipe, reply, sourceTitle, false);

            function refresh() {
                state.forEach((s, i) => {
                    const row = rows[i];
                    const id = row.select.value;
                    s.typed = id === TYPED;
                    s.id = s.typed ? '' : id;
                    row.typedBox.hidden = !s.typed;
                    readings[i] = s.typed ? typedReading(row.text.value, { numeric: choices[i].numeric, factor: fieldName(i) }) : { id: null, empty: true, refused: false, line: '', warn: false, spaces: false };
                    // a typed value that is a level of the data is that level
                    if (s.typed && readings[i].id && choices[i].options.some((o) => o.id === readings[i].id)) {
                        row.select.value = readings[i].id;
                        s.typed = false;
                        s.id = readings[i].id;
                        readings[i] = { ...readings[i], line: A.isLevel(row.text.value, fieldName(i)), warn: false, spaces: false };
                    }
                    row.read.textContent = readings[i].line;
                    row.read.classList.toggle('is-warn', readings[i].warn);
                    row.fix.hidden = !readings[i].spaces;
                });
                const key = keyNow();
                const stat = addStatus(key, readings.some((r) => r.refused), ord);
                nameBox.placeholder = key.every(Boolean) ? generated(key) : '';
                status.replaceChildren(stat.text);
                if (stat.exists) {
                    status.append(' ', el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-add__show', on: { click: () => { ctl.close(); show(stat.exists.key); } } }, A.showIt));
                }
                status.classList.toggle('is-warn', !stat.enabled && key.every(Boolean) && !readings.some((r) => r.refused));
                addButton.disabled = !stat.enabled;
                addButton.title = stat.enabled ? '' : stat.text;
                addButton.setAttribute('aria-describedby', status.id);
            }

            status.id = `cgg-add-status-${Math.random().toString(36).slice(2, 8)}`;
            const levels = el('div', { class: 'az-pop-section__body' });
            recipe.partitionings.forEach((_, i) => {
                const c = choices[i];
                const select = el('select', { class: 'form-select form-select-sm cgg-add__level', aria: { label: fieldName(i) }, data: { factor: String(i) } },
                    el('option', { value: '' }, A.choose), ...c.options.map((o) => el('option', { value: o.id }, o.label)),
                    ...(c.typed ? [el('option', { value: TYPED }, A.other)] : []));
                const text = el('input', { type: 'text', class: 'form-control form-control-sm cgg-add__value', placeholder: A.typePlaceholder, autocomplete: 'off',
                    aria: { label: `${fieldName(i)}: ${A.other}` } });
                const read = el('div', { class: 'cgg-add__read az-pop-help', role: 'status' });
                text.setAttribute('aria-describedby', (read.id = `cgg-add-read-${i}-${Math.random().toString(36).slice(2, 6)}`));
                const fix = el('button', { type: 'button', class: 'btn btn-sm btn-link cgg-add__fix', hidden: true, on: { click: () => { text.value = text.value.trim(); refresh(); text.focus(); } } }, A.removeSpace);
                const typedBox = el('div', { class: 'cgg-add__typed', hidden: true }, text, read, fix);
                const field = el('div', { class: 'az-pop-field' }, el('label', { class: 'az-pop-field__label', text: fieldName(i) }), el('span', { class: 'az-pop-field__control' }, select));
                levels.append(field, typedBox);
                if (c.kept) levels.append(el('div', { class: 'az-pop-help cgg-add__kept' }, A.keptList(fieldName(i))));
                select.addEventListener('change', () => { refresh(); if (select.value === TYPED) text.focus(); });
                text.addEventListener('input', refresh);
                text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !addButton.disabled) { e.preventDefault(); addButton.click(); } });
                rows.push({ select, text, typedBox, read, fix });
            });
            nameBox.addEventListener('input', () => { nameText = nameBox.value; });
            nameBox.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !addButton.disabled) { e.preventDefault(); addButton.click(); } });
            swatch.addEventListener('input', () => { colour = swatch.value; auto.disabled = false; });
            auto.disabled = true;
            auto.addEventListener('click', () => { colour = null; swatch.value = toHex('#969696'); auto.disabled = true; });
            addButton.addEventListener('click', () => {
                const key = keyNow();
                if (!key.every(Boolean) || addButton.disabled) return;
                const settings = { label: nameText.trim(), color: colour || undefined };
                const out = addGroup(recipe, ord, key, settings, generated);
                if (out.error) return;
                const name = settings.label || shownName(key);
                ctl.close();
                set(out.patch, A.undo(name), { said: A.said(name) });
                show(key);
            });
            cancel.addEventListener('click', () => ctl.close());
            body.append(
                el('details', { class: 'az-pop-section', open: true }, el('summary', { class: 'az-pop-section__title', text: A.levels }), levels),
                el('details', { class: 'az-pop-section', open: true }, el('summary', { class: 'az-pop-section__title', text: A.nameColor }),
                    el('div', { class: 'az-pop-section__body' },
                        el('div', { class: 'az-pop-field' }, el('label', { class: 'az-pop-field__label', text: A.name }), el('span', { class: 'az-pop-field__control' }, nameBox)),
                        el('div', { class: 'az-pop-field' }, el('label', { class: 'az-pop-field__label', text: A.color }), el('span', { class: 'az-pop-field__control cgg-add__colorbox' }, swatch, auto)))),
                status,
                el('div', { class: 'az-pop-section__foot cgg-add__foot' }, cancel, addButton));
            refresh();
        } });
}
