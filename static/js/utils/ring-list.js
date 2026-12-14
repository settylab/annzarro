/**
 * The ring list of a pie of rings: which factors of the grouping are rings, and in what order, as the plot keeps them (`rings.factors`,
 * the sources of the factors in ring order). Pure: the config in, the next config out; the pop-over that shows it is
 * panels/cell-count/ring-list-ui.js.
 */
import { ringsOf, pathOf } from './factor-hierarchy.js';

/**
 * The rows of the list: the factors that are rings in ring order (numbered from the core), then the others in the grouping's order.
 * @param {Object} config
 * @param {{title: string}[]} views - the grouping's factors
 * @returns {{index: number, title: string, ticked: boolean, ring: number|null}[]}
 */
export function ringRows(config, views) {
    const { path } = pathOf(ringsOf(config).factors, views);
    const rest = views.map((_, i) => i).filter((i) => !path.includes(i));
    return [...path, ...rest].map((index, k) => ({ index, title: views[index].title, ticked: k < path.length, ring: k < path.length ? k + 1 : null }));
}

/** `config` with the rings' factors set to `order` (view indexes, in ring order): the default, every factor in the grouping's order, stores nothing. */
function withOrder(config, views, order) {
    const rings = { ...(config.rings && typeof config.rings === 'object' ? config.rings : {}) };
    if (order.length === views.length && order.every((v, i) => v === i)) delete rings.factors; else rings.factors = order.map((i) => views[i].source);
    const next = { ...config };
    if (Object.keys(rings).length) next.rings = rings; else delete next.rings;
    return next;
}

const currentOrder = (config, views) => pathOf(ringsOf(config).factors, views).path;

/**
 * Tick or untick a factor. A ticked factor becomes the outermost factor ring. Null when it would leave no ring: a pie needs one.
 * @returns {?Object} the next config
 */
export function tickFactor(config, views, index, on) {
    const path = currentOrder(config, views);
    if (on === path.includes(index)) return config;
    const order = on ? [...path, index] : path.filter((i) => i !== index);
    return order.length ? withOrder(config, views, order) : null;
}

/**
 * Move a ring one place inward (`step` -1) or outward (+1) among the rings. Null where it cannot move (the first inward, the last
 * outward, a factor that is no ring).
 */
export function moveFactor(config, views, index, step) {
    const path = currentOrder(config, views);
    const at = path.indexOf(index);
    const to = at + step;
    if (at < 0 || to < 0 || to >= path.length) return null;
    const order = [...path];
    [order[at], order[to]] = [order[to], order[at]];
    return withOrder(config, views, order);
}

/** Every factor a ring again, in the grouping's order. */
export function resetFactors(config) {
    const rings = { ...(config.rings && typeof config.rings === 'object' ? config.rings : {}) };
    delete rings.factors;
    const next = { ...config };
    if (Object.keys(rings).length) next.rings = rings; else delete next.rings;
    return next;
}
