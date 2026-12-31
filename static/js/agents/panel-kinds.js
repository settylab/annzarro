/**
 * The name of a panel kind in the Agents panel: the `label` of its type in static/js/panels/schema/ ("Cell Plot"), AnnZarro's own text,
 * never the raw id and never text from a request. A type with no label here reads "Panel" (M2-CONTRACT 3c, 4).
 */
import { DESCRIPTORS } from '../panels/schema/index.js';

/** @param {*} type - a panel type id as a request names it (never shown itself) */
export function kindLabel(type) {
    return (typeof type === 'string' && Object.hasOwn(DESCRIPTORS, type) && DESCRIPTORS[type].label) || 'Panel';
}
