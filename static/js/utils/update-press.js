/**
 * A press of Update means the whole chain: what it makes the panels below ask about is applied too, not held for a second press.
 * utils/group-sources.js follows the sources that read each other; a chain also goes through panels that are no such source (a
 * grouping, a table with a column of it, a grouping of that table) and from scores to groupings. So the panels that read the one
 * pressed are found here over the declared references. A press is over once the page has had nothing under way for QUIET_MS.
 */
import { dependsOn, usersOf } from './panel-references.js';
import { onSettleChange, workUnderWay } from './settle-bus.js';

const QUIET_MS = 1000;      // chosen: longer than the pause in which a change passes from a table to what reads it
const pressed = new Set();
let timer = null;

/** The panel of a source's id: a plot's own axis (`axis:P#boxes`) and a table's cells (`table-cells:T`) have ids of their own. */
const panelOf = (id) => String(id).replace(/^(axis|table-cells):/, '').split('#')[0];

/** Update was pressed for this source. @param {string} id */
export function pressChain(id) {
    const walk = (one) => {
        for (const { panelId } of usersOf(one)) if (!pressed.has(panelId) && dependsOn(panelId).includes(one)) { pressed.add(panelId); walk(panelId); }
    };
    walk(panelOf(id));
    watch();
}

/** Whether a change of this source comes from a press above it. @param {string} id @returns {boolean} */
export const isPressed = (id) => pressed.has(panelOf(id));

function watch() {
    if (!pressed.size) return;
    if (workUnderWay().length) { clearTimeout(timer); timer = null; } else if (timer === null) timer = setTimeout(() => { timer = null; pressed.clear(); }, QUIET_MS);
}
onSettleChange(watch);
