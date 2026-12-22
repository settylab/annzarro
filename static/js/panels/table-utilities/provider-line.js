/**
 * A provider's line in the Columns list: `[entity] [group] [layer] [aggregation] [Add]`, with the notes of the entity and of the pair held,
 * and for a provider with no entity yet the sentence and the button that makes one. The words and menus are the provider's
 * (utils/table-source.js `chooser`); Enter anywhere on the line adds.
 */
import { bindPairSelects } from '../../utils/pair-selects.js';
import { createAggregationButton } from '../../ui/aggregation-button.js';
import { gradedOptions } from '../../utils/definitions.js';
import { thresholdFields } from '../../utils/threshold-line.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { providerColumn } from './column-sources.js';

/** An option of a select: its value and its text. */
export function optionOf(value, text, disabled = false) {
    const o = document.createElement('option');
    o.value = value;
    o.textContent = text;
    if (disabled) o.disabled = true;
    return o;
}

const part = (tag, className, props = {}) => Object.assign(document.createElement(tag), { className, ...props });

/**
 * @param {Object} o
 * @param {Object} o.provider
 * @param {string} o.tableId
 * @param {Object} o.kept - what the line held when it was last drawn (entity, group, layer, method), updated as it changes
 * @param {(column: Object) => void} o.onAdd
 * @param {() => void} o.onEntity - another entity was chosen
 * @returns {{element: HTMLElement, entity: ?Object}}
 */
export function providerLine({ provider, tableId, kept, onAdd, onEntity }) {
    const chooser = provider.table.chooser;
    const element = part('div', 'az-col-line');
    element.dataset.provider = provider.type;
    const entities = provider.entities();
    if (!entities.length) {
        element.append(part('span', 'az-col-line__note', { textContent: chooser.empty.text }),
            part('button', 'btn btn-sm btn-outline-primary az-score-new', { type: 'button', textContent: chooser.empty.button,
                onclick: () => { if (provider.newEntity) provider.newEntity.run(tableId); } }));
        return { element, entity: null };
    }
    const add = chooser.add;
    if (!add) return { element, entity: null };      // one column per entity: they are the list's rows
    const entity = entities.find((e) => e.id === kept.entity) || entities[0];
    kept.entity = entity.id;
    const pick = part('select', 'form-select form-select-sm az-col-entity');
    pick.setAttribute('aria-label', `${provider.table.tab} of a new column`);
    for (const e of entities) pick.appendChild(optionOf(e.id, `${chooser.entityLabel(e)}${e.open ? '' : ' (closed)'}`));
    pick.value = entity.id;
    pick.addEventListener('change', () => { kept.entity = pick.value; onEntity(); });
    element.appendChild(pick);
    const note = part('div', 'az-score-add-note form-text');
    note.setAttribute('role', 'status');
    const why = chooser.entityNote ? chooser.entityNote(entity, tableId) : '';
    const layer = part('select', 'form-select form-select-sm az-score-add-layer');
    layer.setAttribute('aria-label', `Layer of a new ${entity.title} column`);
    let pair = null;
    const agg = createAggregationButton({
        label: `Aggregation of a new ${entity.title} column`, axis: 'add', parent: () => element,
        methods: () => (pair ? gradedOptions(add.family, add.menus(entity, pair.value()).methods, pair.value().method) : null),
        // Expressed above is set in the entity's Methods: the menu names its level and links there (aggregation-hover-082.md 7.2)
        fields: () => {
            const t = pair && add.threshold ? add.threshold(entity, pair.value()) : null;
            return t ? thresholdFields({ label: VOCABULARY.cellGene.sources.above, owner: t }) : [];
        },
        onPick: (value) => { pair.pick('method', value); keep(); }
    });
    agg.button.classList.add('az-score-add-agg');
    let group = null;
    if (add.group) {
        group = part('select', 'form-select form-select-sm az-score-add-group');
        group.setAttribute('aria-label', `Group of a new ${entity.title} column`);
        for (const o of add.group.menu(entity).options) group.appendChild(optionOf(o.value, o.text, !!o.disabled));
        const usable = [...group.options].filter((o) => o.value && !o.disabled);
        group.value = usable.some((o) => o.value === kept.group) ? kept.group : (usable[0] ? usable[0].value : '');
    }
    pair = bindPairSelects({ layer, note, onPaint: () => agg.update(), start: () => add.start(entity),
        menus: (p) => add.menus(entity, p), after: (changed, value, p) => add.after(entity, changed, value, p) });
    agg.update();                       // the button's first paint came before the pair existed
    // what was chosen stays where it can still be chosen; a layer or statistic that is gone falls back to the start
    const usable = (list, v) => list.some((o) => o.value === v && !o.disabled);
    if (kept.layer && kept.layer !== pair.value().layer && usable(add.menus(entity, pair.value()).layers, kept.layer)) pair.pick('layer', kept.layer);
    if (kept.method && kept.method !== pair.value().method && usable(add.menus(entity, pair.value()).methods, kept.method)) pair.pick('method', kept.method);
    function keep() { Object.assign(kept, pair.value(), { entity: entity.id, group: group ? group.value : null }); }
    layer.addEventListener('change', keep);
    if (group) group.addEventListener('change', keep);
    const press = () => {
        const p = pair.value();
        keep();
        if (!group) { onAdd(providerColumn(provider, entity, { column: p.method, layer: p.layer })); return; }
        if (!group.value) { note.textContent = 'Choose a group first.'; return; }
        const made = chooser.columnOf(entity, { group: JSON.parse(group.value), groupWas: add.group.groupWas(entity, group.value), stat: p.method, layer: p.layer });
        onAdd(providerColumn(provider, entity, { column: made.column, layer: made.layer, extra: { stat: made.stat, groupWas: made.groupWas } }));
    };
    const button = part('button', 'btn btn-sm btn-primary az-score-add-btn', { type: 'button', textContent: 'Add', onclick: press });
    element.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && e.target.tagName === 'SELECT') { e.preventDefault(); press(); }
    });
    element.append(...(group ? [group] : []), layer, agg.button, button);
    if (why) element.appendChild(part('div', 'az-col-line__note az-entity-note', { textContent: why }));
    element.appendChild(note);
    return { element, entity };
}
