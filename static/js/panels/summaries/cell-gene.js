/** Cell-Gene Plot: its cell axis and its sections. */
import { keyed, changed, count, isObject, sourceName } from './common.js';

export function summarizeCellGene(config, ctx) {
    const sections = Array.isArray(config.sections) ? config.sections : [];
    const axis = sourceName(config.cellAxis, ctx);
    const mode = typeof config.mode === 'string' ? config.mode[0].toUpperCase() + config.mode.slice(1) : '';
    const distribution = ['box', 'violin', 'swarm'].includes(config.mode);
    const held = { gene_groups: 'one per gene, over groups', gene_cells: config.cells === 'groups' ? 'one per gene, over cells, by group' : 'one per gene, over cells', group_genes: 'one per group', group_cells: 'one per group, over cells' }[config.boxes || 'gene_groups'];
    const singles = sections.filter((s) => isObject(s) && typeof s.gene === 'string' && !s.source).length;      // single genes: a row of their own, no source
    const short = [distribution ? `${mode} · ${held}` : mode, count(sections.length - singles, 'section'), singles ? count(singles, 'gene') : '', axis && `by ${axis}`].filter(Boolean).join(' · ');
    const inputs = [];
    if (axis) inputs.push({ label: 'Groups', value: axis });
    sections.forEach((s, i) => {
        if (isObject(s) && typeof s.gene === 'string' && !s.source) { inputs.push({ label: `Gene ${i + 1}`, value: s.gene }); return; }
        const source = isObject(s) ? (ctx.titleOf(s.source && s.source.key ? s.source.key : s.source) || sourceName(s.source, ctx)) : '';
        inputs.push({ label: `Section ${i + 1}`, value: source ? `${source}${s.rows ? ` (${s.rows})` : ''}` : 'not readable' });
    });
    for (const [label, ch] of [['Color', config.color], ['Size', config.size]]) {
        if (isObject(ch) && ch.stat) inputs.push({ label, value: `${ch.stat}${ch.layer ? ` of ${ch.layer}` : ''}` });
    }
    const settings = [];
    if (distribution) changed(settings, 'One box per', config.boxes, 'gene_groups', (v) => ({ gene_cells: 'gene, over cells', group_genes: 'group, over genes', group_cells: 'group, over cells' }[v] || v));
    if (distribution && config.box && config.box.swarm === 'jitter') settings.push({ label: 'Swarm layout', value: 'jitter' });
    changed(settings, 'Score of a section', config.cellScore, 'mean');
    changed(settings, 'Scale', config.scale, undefined);
    changed(settings, 'View', config.view, '2d');
    changed(settings, 'Swap axes', config.swap, false, () => 'yes');
    keyed(inputs, { Groups: ['cellAxis'], 'Gene #': ['sections'], 'Section #': ['sections'], Color: ['color'], Size: ['size'] });
    keyed(settings, { 'One box per': ['boxes'], 'Swarm layout': ['box'], 'Score of a section': ['cellScore'], Scale: ['scale'], View: ['view'], 'Swap axes': ['swap'] });
    return { short, inputs, settings, size: [{ label: 'Genes', value: 'Known when the panel is open.' }] };
}
