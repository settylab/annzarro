/** Cell Plot and Gene Plot: the axes, the color, and the settings that differ from the defaults. */
import { axesText, changed, count, hiddenText, isObject, listText, sourceName } from './common.js';

export function summarizePlot(config, ctx) {
    const { x, y, z, color } = config;
    const axes = axesText(x, y, z, ctx);
    const colorName = sourceName(color, ctx);
    const short = [axes, colorName && `color ${colorName}`].filter(Boolean).join(' · ');

    const inputs = [];
    for (const [label, s] of [['X', x], ['Y', y], ['Z', z], ['Color by', color]]) {
        const name = sourceName(s, ctx);
        if (name) inputs.push({ label, value: label === 'Color by' && hiddenText(s) ? `${name} (${hiddenText(s)})` : name });
    }
    const hover = Array.isArray(config.hoverInfo) ? config.hoverInfo.filter(h => isObject(h) && h.key !== '_index') : [];
    if (hover.length) inputs.push({ label: 'Hover columns', value: listText(hover.map(h => sourceName(h, ctx)).filter(Boolean)) });
    if (typeof config.tableFilter === 'string' && config.tableFilter && config.tableFilter !== 'none') {
        inputs.push({ label: 'Table filter', value: ctx.titleOf(config.tableFilter) || config.tableFilter });
    }

    const settings = [];
    changed(settings, 'Color map', config.colorScale, 'Portland');
    changed(settings, 'Color map reversed', config.colorReversed, false, () => 'yes');
    if (config.colorMin != null || config.colorMax != null) {
        settings.push({ label: 'Color range', value: `${config.colorMin ?? 'auto'} to ${config.colorMax ?? 'auto'}` });
    }
    if (config.autoPointSize === false) settings.push({ label: 'Point size', value: String(config.pointSize) });
    if (config.autoPointOpacity === false) settings.push({ label: 'Point opacity', value: String(config.pointOpacity) });
    changed(settings, 'Drawing mode', config.drawMode, 'auto', () => 'normal plot');
    changed(settings, 'Flip X', config.flipX, false, () => 'yes');
    changed(settings, 'Flip Y', config.flipY, false, () => 'yes');
    if (config.z) changed(settings, 'Flip Z', config.flipZ, false, () => 'yes');
    changed(settings, 'Grid', config.showGrid, true, () => 'off');
    // against what a new plot of these axes has (panel-ui-make.js): on when x and y are one embedding, else off
    const embedding = isObject(x) && isObject(y) && x.type === 'obsm' && y.type === 'obsm' && x.key === y.key;
    changed(settings, 'Equal aspect', config.equalAspect, embedding, () => (config.equalAspect ? 'on' : 'off'));
    changed(settings, 'Lock color range', config.lockColorRange, false, () => 'yes');
    changed(settings, 'Hide values not in the subset', config.hideNonSubset, false, () => 'yes');
    changed(settings, 'Category palette', config.categoryPalette, 'uns');
    const shown = config.subsettedCells || config.subsettedGenes;
    if (Array.isArray(shown)) settings.push({ label: 'Subset', value: count(shown.length, 'entry', 'entries') });

    return { short, inputs, settings, size: [{ label: 'Points', value: 'Known when the panel is open.' }] };
}
