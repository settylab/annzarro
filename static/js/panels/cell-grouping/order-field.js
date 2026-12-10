/**
 * The Order field above a factor's level list (UX 3.1): a select and Reverse with the help line that follows them. Drawn by panels/cell-grouping.js.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { factorRule, orderSummary, orderHelp } from './factors.js';

const FO = VOCABULARY.factorOrder;

/**
 * The Order field above the level list: a select and Reverse, with the help line that follows them. In a grouping of one
 * factor there is none (the group list orders the groups); a rule still stored there is told, with Reset.
 */
export function orderField({ el, id, model, writeRule }, i, p, kind) {
    const m = model();
    const rule = factorRule(p);
    if (m.recipe.partitionings.length < 2) {
        const nodes = [el('div', { class: 'cgrp-order-note az-pop-help', text: FO.oneFactor })];
        if (rule.by || rule.reverse) {
            nodes.push(el('div', { class: 'cgrp-order-left az-pop-help' }, FO.leftover(orderSummary(p)), ' ',
                el('button', { type: 'button', class: 'btn btn-sm btn-link cgrp-order-reset', title: FO.leftoverResetHelp,
                    on: { click: () => writeRule(i, { by: null, reverse: false }) } }, FO.leftoverReset)));
        }
        return nodes;
    }
    const selectId = `cgrp-order-${id}-${i}`;
    const helpId = `${selectId}-help`;
    const groupingTitle = kind === 'grouping' ? (m.titleOf(p.source) || '') : '';
    const select = el('select', { class: 'form-select form-select-sm cgrp-order', id: selectId, aria: { describedby: helpId },
        on: { change: () => writeRule(i, { by: select.value || null, reverse: rule.reverse }) } },
        ...[['', FO.options.default], ['size', FO.options.size], ['name', FO.options.name]].map(([value, text]) =>
            el('option', { value, selected: (rule.by || '') === value }, text)));
    select.value = rule.by || '';
    const reverse = el('input', { type: 'checkbox', class: 'cgrp-order-reverse', checked: rule.reverse,
        on: { change: () => writeRule(i, { by: rule.by, reverse: reverse.checked }, true) } });
    return [
        el('div', { class: 'cgrp-order-field az-pop-field' },
            el('label', { class: 'az-pop-field__label', for: selectId, text: FO.label }),
            el('span', { class: 'az-pop-field__control' }, select,
                el('label', { class: 'az-pop-check' }, reverse, ` ${FO.reverse}`))),
        el('div', { class: 'cgrp-order-help az-pop-help', id: helpId, text: orderHelp(p, { groupingTitle }) })
    ];
}
