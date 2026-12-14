/**
 * What a Count Plot does with the Cell Grouping an input is (UX 4.1): the order its bars have, offered back to the grouping, and a way
 * to its panel. Split out of panels/cell-count.js to make room.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { parseLevelId } from '../../utils/level-id.js';
import { isSmallKey } from '../../utils/grouping-order.js';

const V_ORDER = VOCABULARY.order;

/**
 * What "Use this order in the grouping" would write for an input that is a grouping: the keys of the groups as the plot
 * draws them (its sort and Reverse on top of the grouping's order), and whether that differs from the grouping's own order
 * of those groups. Null when the input is not a grouping, or the plot shows no order of it (3D, a pie).
 */
export function orderPushOf(infos, drawing, field) {
    const info = infos[field];
    const shown = drawing && drawing.shownOrder ? drawing.shownOrder[field] : null;
    if (!info || !Array.isArray(info.order) || !shown) return null;
    const listed = new Set(info.order);
    const ids = shown.filter((id) => listed.has(id));
    const keys = ids.map((id) => parseLevelId(id)).filter((l) => l && l.kind === 'group' && !isSmallKey(l.key)).map((l) => l.key);
    const own = info.order.filter((id) => ids.includes(id));
    return { keys, differs: ids.length > 0 && ids.join('\u0001') !== own.join('\u0001') };
}

/**
 * "Use this order in the grouping": the grouping keeps the order the plot shows, as one step of its own; the message undoes that step.
 * @param {{field: string, config: Object, infos: Object, drawing: ?Object, title: string, titleOf: Function, controls: ?{say: Function}, panels: Object}} o
 */
export function pushOrder({ field, config, infos, drawing, title, titleOf, controls, panels }) {
    const p = config[field];
    const push = orderPushOf(infos, drawing, field);
    const panel = p && p.source ? panels.getPanel(p.source.key) : null;
    if (!push || !push.differs || !panel || typeof panel.setOrderFromPlot !== 'function') return;
    const pushed = panel.setOrderFromPlot(push.keys, title);
    if (typeof pushed === 'string') { if (controls) controls.say(pushed, null, { undo: false }); return; }
    if (!pushed) return;
    if (controls) controls.say(V_ORDER.push.strip(titleOf(p.source) || p.source.key), () => panel.undoLast());
}

/** Go to a grouping's list (Edit names and order…): its panel opened beside the plot, or shown, the first group focused. */
export function openGrouping(panels, key, nextTo) {
    const found = panels.getPanel(key);
    if (!found) return;
    const open = panels.getActivePanels().includes(found);
    const panel = open ? found : panels.reopenClosedPanel(key, { nextTo });
    if (panel && typeof panel.focusGroupList === 'function') panel.focusGroupList();
}
