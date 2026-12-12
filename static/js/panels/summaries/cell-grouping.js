/** Cell Grouping: its factors, and what is saved for its groups. */
import { keyed, isObject, sourceName } from './common.js';

export function summarizeGrouping(config, ctx) {
    const factors = Array.isArray(config.partitionings) ? config.partitionings : [];
    const names = factors.map(p => sourceName(isObject(p) ? p.source : null, ctx)).filter(Boolean);
    const inputs = names.map((name, i) => ({ label: `Factor ${i + 1}`, value: name }));
    const overrides = Array.isArray(config.groupOverrides) ? config.groupOverrides : [];
    // which groups are shown: `visible` (0.8.3), or the `off: true` entries of a set saved by 0.8.2, both read as saved
    const visible = isObject(config.visible) && Array.isArray(config.visible.keys) ? config.visible : null;
    const settings = [];
    if (overrides.length) settings.push({ label: 'Groups', value: `${overrides.length} custom` });
    if (visible && visible.mode === 'only') settings.push({ label: 'Shown', value: `only ${visible.keys.length}` });
    else {
        const old = overrides.filter(o => isObject(o) && o.off === true).map(o => (Array.isArray(o.key) ? JSON.stringify(o.key) : `n:${o.name}`));
        const named = new Set([...(visible ? visible.keys.map(k => JSON.stringify(k)) : []), ...old]);
        if (named.size) settings.push({ label: 'Shown', value: `all but ${named.size}` });
    }
    const small = isObject(config.small) ? config.small : null;
    if (small && small.threshold != null) settings.push({ label: 'Small groups', value: `under ${small.threshold} cells${small.mode ? ` ${small.mode}` : ''}` });
    if (isObject(config.order) && (config.order.anchors || config.order.by)) settings.push({ label: 'Order', value: 'changed' });
    keyed(inputs, { 'Factor #': ['partitionings'] });
    keyed(settings, { Groups: ['groupOverrides'], Shown: ['visible', 'groupOverrides'], 'Small groups': ['small'], Order: ['order'] });
    return {
        short: names.length ? names.slice(0, 3).join(' × ') + (names.length > 3 ? ` +${names.length - 3}` : '') : 'no factors',
        inputs, settings,
        size: [{ label: 'Groups', value: 'Known when the grouping has been computed.' }],
    };
}
