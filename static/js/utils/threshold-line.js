/**
 * Expressed above in a method menu (aggregation-hover-082.md 7): where something else owns the level (a grouping's or a table's
 * Methods), the menu has no box by default, only a line naming the owner's level with a link to where it is set. A plot that
 * may hold a level of its own (the Cell-Gene Plot's measures, the Count Plot's measure) adds the action "Use a different
 * level here…", and an override it holds is a second line with Change and Remove. A plot that owns the value itself keeps
 * its number box. Which value is in force is decided where it always was; this only builds the menu's `fields`.
 *
 * Pure (no DOM, no page state): the fields are the shapes ui/method-menu.js draws.
 */
import { VOCABULARY } from './vocabulary.js';

const S = VOCABULARY.cellGene.sources;

/**
 * @param {Object} o
 * @param {string} o.label - the box's label ("Expressed above")
 * @param {?{title: string, value: number, open?: () => void}} o.owner - who sets the level (null: the plot does, so the box)
 * @param {?number} [o.own] - the level this plot holds of its own, or null
 * @param {boolean} [o.canOverride] - whether this plot may hold a level of its own (false: the line only)
 * @param {boolean} [o.asking] - the box is open (the action or Change was pressed)
 * @param {string} [o.plainValue] - the box's value when the plot owns the level
 * @param {string} [o.plainPlaceholder]
 * @param {{ask: () => void, cancel: () => void, remove: () => void}} [o.on]
 * @returns {Object[]} fields for ui/method-menu.js
 */
export function thresholdFields({ label, owner, own = null, canOverride = false, asking = false, plainValue = '', plainPlaceholder = '', on = {} }) {
    if (!owner) return [{ key: 'above', label, value: plainValue, placeholder: plainPlaceholder, title: S.thresholdHelp }];
    const link = owner.open ? { text: S.thresholdMethods(owner.title), run: owner.open } : null;
    if (canOverride && asking) {
        return [{ key: 'above', label, value: own === null ? '' : String(own), placeholder: S.thresholdAuto(owner.value, owner.title), title: S.thresholdHelp,
            focus: true, cancel: on.cancel }];
    }
    if (canOverride && own !== null) {
        return [{ kind: 'line', key: 'above-line', text: S.thresholdHere(own, owner.title, owner.value),
            actions: [{ id: 'change', text: S.thresholdChange, run: on.ask }, { id: 'remove', text: S.thresholdRemove, run: on.remove }] }];
    }
    return [{ kind: 'line', key: 'above-line', text: S.thresholdSetIn(owner.title, owner.value), ...(link ? { link } : {}),
        ...(canOverride ? { actions: [{ id: 'other', text: S.thresholdOther, run: on.ask }] } : {}) }];
}

/**
 * Open the Methods pop-over of the grouping (or table) that sets a level, at Expressed above. False when the panel is closed
 * or its toolbar is not shown.
 * @param {string} panelId
 */
export function openMethodsOf(panelId) {
    const manager = globalThis.PanelManager;
    const panel = manager && panelId ? manager.getPanel(panelId) : null;
    return !!panel && typeof panel.revealMethods === 'function' && panel.revealMethods() !== false;
}
