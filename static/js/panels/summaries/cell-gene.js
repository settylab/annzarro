/** Cell-Gene Plot: its cell axis and its sections. */
import { changed, count, isObject, sourceName } from './common.js';

export function summarizeCellGene(config, ctx) {
    const sections = Array.isArray(config.sections) ? config.sections : [];
    const axis = sourceName(config.cellAxis, ctx);
    const mode = typeof config.mode === 'string' ? config.mode[0].toUpperCase() + config.mode.slice(1) : '';
    const distribution = config.mode === 'box' || config.mode === 'violin';
    const held = { gene_groups: 'one per gene, over groups', gene_cells: 'one per gene, over cells', group_genes: 'one per group' }[config.boxes || 'gene_groups'];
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
    if (distribution) changed(settings, 'One box per', config.boxes, 'gene_groups', (v) => ({ gene_cells: 'gene, over cells', group_genes: 'group, over genes' }[v] || v));
    changed(settings, 'Scale', config.scale, undefined);
    changed(settings, 'View', config.view, '2d');
    changed(settings, 'Swap axes', config.swap, false, () => 'yes');
    return { short, inputs, settings, size: [{ label: 'Genes', value: 'Known when the panel is open.' }] };
}
