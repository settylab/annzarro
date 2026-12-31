/** Gene Set Analysis: its input table and the sections shown. */
import { keyed, changed, isObject } from './common.js';

export function summarizeGeneSet(config, ctx) {
    const input = typeof config.tableFilter === 'string' && config.tableFilter && config.tableFilter !== 'none'
        ? (ctx.titleOf(config.tableFilter) || config.tableFilter) : '';
    const inputs = input ? [{ label: 'Input table', value: input }] : [];
    const settings = [];
    changed(settings, 'Gene id column', config.idColumn, 'auto');
    changed(settings, 'Gene id type', config.idType, 'auto');
    changed(settings, 'Update by itself', config.autoUpdate, false, () => 'on');
    if (isObject(config.sections)) {
        const shown = Object.values(config.sections).filter(s => isObject(s) && s.visible).length;
        settings.push({ label: 'Sections shown', value: String(shown) });
    }
    keyed(inputs, { 'Input table': ['tableFilter'] });
    keyed(settings, { 'Gene id column': ['idColumn'], 'Gene id type': ['idType'], 'Update by itself': ['autoUpdate'], 'Sections shown': ['sections'] });
    return { short: input ? `from ${input}` : 'no input table', inputs, settings, size: [{ label: 'Results', value: 'Known when the panel is open.' }] };
}
