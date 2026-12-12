/** Cell Table and Gene Table: the columns, the search and the filters. */
import { keyed, changed, count, isObject, listText, sourceName } from './common.js';

export function summarizeTable(config, ctx) {
    const columns = Array.isArray(config.columns) ? config.columns : [];
    const names = columns.map(c => sourceName(c, ctx)).filter(Boolean);
    const criteria = isObject(config.searchBuilderConfig) && Array.isArray(config.searchBuilderConfig.criteria)
        ? config.searchBuilderConfig.criteria.length : 0;
    const search = typeof config.searchText === 'string' ? config.searchText : '';
    const parts = [count(columns.length, 'column')];
    if (criteria) parts.push(count(criteria, 'filter'));
    if (search) parts.push('search');
    const inputs = [];
    if (names.length) inputs.push({ label: 'Columns', value: listText(names, 5) });
    const settings = [];
    if (criteria) settings.push({ label: 'Filters', value: count(criteria, 'condition') });
    if (search) settings.push({ label: 'Search', value: `"${search}"` });
    changed(settings, 'Regular expression', config.searchRegex, false, () => 'on');
    changed(settings, 'Smart search', config.searchSmart, true, () => 'off');
    changed(settings, 'Ignore case', config.searchCaseInsensitive, true, () => 'off');
    keyed(inputs, { Columns: ['columns'] });
    keyed(settings, { Filters: ['searchBuilderConfig'], Search: ['searchText'], 'Regular expression': ['searchRegex'], 'Smart search': ['searchSmart'], 'Ignore case': ['searchCaseInsensitive'] });
    return { short: parts.join(' · '), inputs, settings, size: [{ label: 'Rows', value: 'Known when the panel is open.' }] };
}
