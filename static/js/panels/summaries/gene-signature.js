/** Gene Signature: its genes and how they are scored. */
import { keyed, changed, count } from './common.js';

export function summarizeSignature(config) {
    const up = Array.isArray(config.genes) ? config.genes.length : 0;
    const down = Array.isArray(config.down) ? config.down.length : 0;
    const short = down ? `${up} up · ${down} down` : count(up, 'gene');
    const inputs = [{ label: 'Genes', value: down ? `${count(up, 'gene')} up, ${down} down` : count(up, 'gene') }];
    const settings = [];
    changed(settings, 'Score method', config.method, 'zscore_mean');
    changed(settings, 'Layer', config.input, 'X');
    changed(settings, 'Clip', config.clip, 10);
    changed(settings, 'Expressed above', config.detect_above, 0);
    keyed(inputs, { Genes: ['genes', 'down'] });
    keyed(settings, { 'Score method': ['method'], Layer: ['input'], Clip: ['clip'], 'Expressed above': ['detect_above'] });
    return { short, inputs, settings, size: [{ label: 'Genes saved', value: String(up + down) }] };
}
