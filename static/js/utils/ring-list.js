/**
 * The ring list of a pie of rings: which factors of the grouping are rings, and in what order, as the plot keeps them (`rings.factors`,
 * the sources of the factors in ring order). Pure: the config in, the next config out; the pop-over that shows it is
 * panels/cell-count/ring-list-ui.js.
 */
import { ringsOf, pathOf } from './factor-hierarchy.js';

const cfgRings = (config) => (config.rings && typeof config.rings === 'object' ? { ...config.rings } : {});
const withRings = (config, rings) => {
    const next = { ...config };
    if (Object.keys(rings).length) next.rings = rings; else delete next.rings;
    return next;
};

/** The ticked factors in ring order: none in Groups only (no `rings.by`). */
const currentOrder = (config, views) => (ringsOf(config).on ? pathOf(ringsOf(config).factors, views).path : []);

/** Whether the Groups row is ticked: it is in Groups only (the groups are the one ring), else as `rings.groups` says. */
export const groupsTicked = (config) => !ringsOf(config).on || ringsOf(config).groups;

/**
 * The rows of the list: the factors that are rings in ring order (numbered from the core), then the others in the grouping's order.
 * @param {Object} config
 * @param {{title: string}[]} views - the grouping's factors
 * @returns {{index: number, title: string, ticked: boolean, ring: number|null}[]}
 */
export function ringRows(config, views) {
    const path = currentOrder(config, views);
    const rest = views.map((_, i) => i).filter((i) => !path.includes(i));
    return [...path, ...rest].map((index, k) => ({ index, title: views[index].title, ticked: k < path.length, ring: k < path.length ? k + 1 : null }));
}

/** `config` with the rings' factors set to `order` (view indexes, in ring order, at least one): every factor in the grouping's order stores nothing. */
function withOrder(config, views, order, groups) {
    const rings = cfgRings(config);
    rings.by = 'factors';
    if (groups) rings.groups = true; else delete rings.groups;
    if (order.length === views.length && order.every((v, i) => v === i)) delete rings.factors; else rings.factors = order.map((i) => views[i].source);
    return withRings(config, rings);
}

/** The three presets: Groups only (today's pie), All factors, All factors then groups. Ratio, gap and legend are left as they are. */
export function applyPreset(config, name) {
    const rings = cfgRings(config);
    delete rings.by;
    delete rings.groups;
    delete rings.factors;
    if (name !== 'groups') rings.by = 'factors';
    if (name === 'factors-groups') rings.groups = true;
    return withRings(config, rings);
}

/** The preset the list is (`'groups'`, `'factors'`, `'factors-groups'`), or null once it was edited away from all three. */
export function presetOf(config, views) {
    const r = ringsOf(config);
    if (!r.on) return 'groups';
    const path = pathOf(r.factors, views).path;
    const every = path.length === views.length && path.every((v, i) => v === i) && !(r.factors && pathOf(r.factors, views).missing);
    return every ? (r.groups ? 'factors-groups' : 'factors') : null;
}

/**
 * Tick or untick a factor. From Groups only, a ticked factor is the one factor ring and Groups stays ticked; otherwise it becomes the
 * outermost factor ring. Unticking the last factor gives Groups only when Groups is ticked. Null when it would leave no ring at all.
 * @returns {?Object} the next config
 */
export function tickFactor(config, views, index, on) {
    const path = currentOrder(config, views);
    if (on === path.includes(index)) return config;
    if (on) return withOrder(config, views, [...path, index], groupsTicked(config));
    const order = path.filter((i) => i !== index);
    if (order.length) return withOrder(config, views, order, ringsOf(config).groups);
    return groupsTicked(config) && ringsOf(config).groups ? applyPreset(config, 'groups') : null;
}

/** Tick or untick the Groups row. Null where it is the last row ticked (Groups only cannot untick it). */
export function tickGroups(config, views, on) {
    if (on === groupsTicked(config)) return config;
    if (!ringsOf(config).on) return null;
    const rings = cfgRings(config);
    if (on) rings.groups = true; else delete rings.groups;
    return withRings(config, rings);
}

/**
 * Move a ring one place inward (`step` -1) or outward (+1) among the factor rings. Null where it cannot move (the first inward, the last
 * outward, a factor that is no ring).
 */
export function moveFactor(config, views, index, step) {
    const path = currentOrder(config, views);
    const at = path.indexOf(index);
    const to = at + step;
    if (at < 0 || to < 0 || to >= path.length) return null;
    const order = [...path];
    [order[at], order[to]] = [order[to], order[at]];
    return withOrder(config, views, order, ringsOf(config).groups);
}
