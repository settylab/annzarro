/** Cell Count Plot: its inputs ({source, binning}), its measure and its view. */
import { keyed, changed, isObject, sourceName } from './common.js';

/** An input is `{ source: {type, key}, binning? }`; an older one may be the source itself. */
const inputName = (input, ctx) => (isObject(input) && isObject(input.source) ? sourceName(input.source, ctx) : sourceName(input, ctx));

export function summarizeCount(config, ctx) {
    const mode = typeof config.mode === 'string' ? config.mode[0].toUpperCase() + config.mode.slice(1) : '';
    const x = inputName(config.x, ctx);
    const y = inputName(config.y, ctx);
    const split = inputName(config.split, ctx);
    const short = [mode, [x, y].filter(Boolean).join(' by ') + (split ? ` split by ${split}` : '')].filter(Boolean).join(' · ');
    const inputs = [];
    for (const [label, name] of [['X', x], ['Y', y], ['Split by', split], ['Color by', inputName(config.color, ctx)]]) {
        if (name) inputs.push({ label, value: name });
    }
    if (isObject(config.measure) && config.measure.stat) {
        const of = isObject(config.measure.source) ? sourceName(config.measure.source, ctx) : '';
        inputs.push({ label: 'Measure', value: of ? `${config.measure.stat} of ${of}` : String(config.measure.stat) });
    }
    const settings = [];
    changed(settings, 'View', config.mode, 'bar', v => String(v));
    keyed(inputs, { X: ['x'], Y: ['y'], 'Split by': ['split'], 'Color by': ['color'], Measure: ['measure'] });
    keyed(settings, { View: ['mode'] });
    return { short, inputs, settings, size: [{ label: 'Counts', value: 'Known when the panel is open.' }] };
}
