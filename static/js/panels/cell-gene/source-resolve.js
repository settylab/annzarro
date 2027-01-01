/**
 * A section source as the Cell-Gene Plot reads it: its genes in the dataset, how many it has and lacks, why it has none, its score recipe
 * per method and layer. Read once per change of the source (`cache`). Split out of panels/cell-gene.js to make room.
 */
import { serverRecipe } from '../../utils/gene-signature.js';
import { titleOfPanel } from '../../utils/group-host.js';
import { WAIT } from '../../utils/wait-words.js';
import { sectionGenes, tooManyGenesText } from './sections.js';

/**
 * @param {string} id - the source's panel id
 * @param {{panelId: string, cache: Map, adapter: {get: Function}, hasGene: Function, perGroup: () => boolean}} o
 */
export function resolveSourceOf(id, { panelId, cache, adapter, hasGene, perGroup }) {
    if (cache.has(id)) return cache.get(id);
    const src = adapter.get(id);
    let out;
    if (!src) {
        out = { key: 'gone', kind: null, title: titleOfPanel(id), genes: [], total: 0, missing: 0, recipe: null,
            empty: 'Its signature or gene table is gone.' };
    } else {
        const gate = src.gate(panelId);
        if (gate) {
            out = { key: `gate|${gate.state}`, kind: src.kind, title: src.title, genes: [], total: 0, missing: 0, recipe: null, why: gate.message,
                empty: gate.message || `Waiting for ${src.title}.` };
        } else {
            const recipe = src.recipe();
            const counted = sectionGenes(recipe, hasGene);
            // a box per group holds every gene of its section: genes_per_section bounds the boxes of a box per gene, not these (A7b)
            const over = perGroup() ? null : tooManyGenesText(src.title, counted.total);
            // nothing chosen yet is a step to take, not a fault: said in a neutral colour
            const blank = !counted.total;
            const none = !blank ? `No gene of ${src.title} is in this dataset.`
                : src.kind === 'signature' ? `${src.title} has no genes yet. Tick genes in it.` : `No gene passes the filter of ${src.title}.`;
            out = { key: JSON.stringify([recipe.genes, recipe.down, recipe.input, recipe.method]), kind: src.kind, title: src.title, recipe,
                total: counted.total, missing: counted.missing, down: counted.down, genes: over ? [] : counted.genes, note: over,
                // over the cap, a section drawn gene by gene shows none; as one row it may read them all (oneRowFits)
                over: !!over, allGenes: counted.genes,
                blank, empty: over || (counted.genes.length ? null : none) };
        }
    }
    // a score parameter (clip, bins, …) changes what a score aggregation reads
    out.optionsKey = out.recipe ? JSON.stringify(out.recipe) : '';
    const scored = new Map();
    out.scoreRecipe = (column, layer, extra = null) => {
        if (!out.recipe) return null;
        const k = `${column}\u0001${layer}\u0001${extra ? JSON.stringify(extra) : ''}`;
        if (!scored.has(k)) {
            const base = { ...out.recipe, method: column, input: layer };
            // "any gene" (aggregation-unify-080.md 10.1a): the up genes only (the down genes when it has no up ones), the channel's threshold
            if (extra && extra.anyGene) {
                const up = out.recipe.genes || [];
                Object.assign(base, { genes: up.length ? [...up] : [...(out.recipe.down || [])], down: [], detect_above: extra.detect_above });
            }
            scored.set(k, serverRecipe(base));
        }
        return scored.get(k);
    };
    cache.set(id, out);
    return out;
}

/**
 * What the plot waits for while a section's table is opening or being built: the loading display's sentence, or null.
 * @param {Array<{source: string}>} sections - the plot's sections
 * @param {(id: string) => {key: string, title: string}} resolveSource - resolveSourceOf, for this plot
 */
export function waitingOnTable(sections, resolveSource) {
    const held = sections.filter((s) => s.source).map((s) => resolveSource(s.source)).find((r) => r.key === 'gate|building');
    return held ? { text: WAIT.source(held.title), title: held.title } : null;
}

/**
 * Why the plot lacks the genes of a section, '' where none does: its table could not be read, was refused, or asks first. `annzarro export` makes no
 * image of such a plot; a table on its way is waited for.
 */
export function tableUnread(sections, resolveSource) {
    const r = sections.filter((s) => s.source).map((s) => resolveSource(s.source)).find((one) => one.key.startsWith('gate|') && one.key !== 'gate|building');
    return r ? `The genes of '${r.title}' could not be read: ${r.why || (r.key === 'gate|cycle' ? 'it reads itself' : 'its table asks before it is built')}` : '';
}
