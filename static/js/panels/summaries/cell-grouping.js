/** Cell Grouping: its factors, and what is saved for its groups. */
import { isObject, sourceName } from './common.js';

export function summarizeGrouping(config, ctx) {
    const factors = Array.isArray(config.partitionings) ? config.partitionings : [];
    const names = factors.map(p => sourceName(isObject(p) ? p.source : null, ctx)).filter(Boolean);
    const inputs = names.map((name, i) => ({ label: `Factor ${i + 1}`, value: name }));
    const overrides = Array.isArray(config.groupOverrides) ? config.groupOverrides : [];
    const off = overrides.filter(o => isObject(o) && o.off === true).length;
    const settings = [];
    if (overrides.length) settings.push({ label: 'Groups', value: off ? `${overrides.length} custom, ${off} off` : `${overrides.length} custom` });
    const small = isObject(config.small) ? config.small : null;
    if (small && small.threshold != null) settings.push({ label: 'Small groups', value: `under ${small.threshold} cells${small.mode ? ` ${small.mode}` : ''}` });
    if (isObject(config.order) && (config.order.anchors || config.order.by)) settings.push({ label: 'Order', value: 'changed' });
    return {
        short: names.length ? names.slice(0, 3).join(' × ') + (names.length > 3 ? ` +${names.length - 3}` : '') : 'no factors',
        inputs, settings,
        size: [{ label: 'Groups', value: 'Known when the grouping has been computed.' }],
    };
}
