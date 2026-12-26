/**
 * Descriptor of the Gene Set Analysis panel (type 'gene-set'): its saved configuration is `configOf` of
 * panels/gene-set-utilities/state.js (the keys of its CONFIG_KEYS), read back by `normalizeConfig`. It never holds the
 * genes or a result. Hand-written; read by the schema generator. The species is not a panel field: it is `constants.taxonomyId`.
 */
import { string, boolean, enumOf, list, object, panelRef } from './vocabulary.js';
import { ID_TYPES } from '../gene-set-utilities/state.js';

// The section ids are the ids of the adapters in gene-set-utilities/services/*.js (no exported constant lists them), in
// the order the registry makes them, plus `links`, which the panel makes itself.
const SECTION_DEFAULTS = [
    ['links', true, 'The Links list: the resources for the focused gene.'],
    ['mygene-card', true, 'A gene card from MyGene.info for the focused gene.'],
    ['string-enrichment', true, 'Functional enrichment of the genes from STRING.'],
    ['gprofiler-gost', true, 'Functional enrichment of the genes from g:Profiler (g:GOSt).'],
    ['string-network', true, 'The STRING interaction network of the genes.'],
    ['mygene-mapping', true, 'How each gene name maps to identifiers through MyGene.info.'],
    ['string-partners', false, 'The STRING interaction partners of the focused gene.'],
    ['hpa', false, 'The Human Protein Atlas entry of the focused gene.'],
    ['enrichr', false, 'Enrichment of the genes in an Enrichr library.'],
    ['reactome', false, 'Reactome pathway analysis of the genes.']
];
const SECTION_IDS = SECTION_DEFAULTS.map(([id]) => id);

const section = (doc, visible) => object(doc, {
    visible: boolean('Whether the section is shown.', { default: visible }),
    params: object('The section’s own options by name (for example background, threshold, correction, requiredScore, library, sources). A value at its default is left out; an invalid one is replaced by the default. The names and allowed values are the adapter’s `params` in gene-set-utilities/services.', {}, { open: true })
}, { default: { visible, params: {} } });

// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const descriptor = {
    type: 'gene-set',
    label: 'Gene Set Analysis',
    summary: 'Sends the genes passing a Gene Table’s filter (or a Gene Signature’s genes) to external services (STRING, g:Profiler, MyGene.info, Enrichr, Reactome, Human Protein Atlas) for enrichment, networks and gene cards, after the user consents per selection.',
    look: null,
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'genes',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    // empty lists are aspects that carry a reference or no rule (design-0100-plot-spec.md section 4)
    aspects: { genes: ['geneset.counts'], run: [] },
    defaultTitle: 'Gene Set Analysis',
    notCaptured: [{ what: 'the snapshot of a run (the genes sent and the result)', why: 'a configuration never holds the genes or a result' }],
    keys: {
        id: string('The panel id (gene-set-<n>). Kept when a panel is reopened.', { plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'Panel id' }),
        title: string('The panel title.', { default: 'Gene Set Analysis', plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'Title' }),
        controlsVisible: boolean('Whether the panel’s controls strip is shown. Written only when the user hid or showed it.', { default: true, plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'Controls visible' }),
        tableFilter: panelRef('The source whose genes are analyzed: the id of a Gene Table (the rows passing its filter) or of a Gene Signature (its genes), or "none" for no source. Remapped with the source’s id like a plot’s.', ['gene-table', 'gene-signature'], { default: 'none', via: 'filter', label: 'Input table' }),
        idColumn: string('The var column whose values are sent to the services and linked: a column name, "_index" for the var index, or "auto" to find one (gene_id, gene_ids, gene_name, symbol, ...).', { default: 'auto', plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'ID column' }),
        idType: enumOf('How the values of the ID column are read: auto looks at the values.', ID_TYPES, { default: 'auto', plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'ID type' }),
        autoUpdate: boolean('Refresh the sections when the source changes (after the first Run).', { default: false, owner: 'user', label: 'Auto update' }),
        consent: object('The services the user agreed to for one selection; applies to that selection only. Never write it: consent is the user’s to give.', {
            selection: string('The hash of the gene ids the consent was given for.'),
            hosts: list('The services agreed to, by domain (at most 16).', string('A domain name such as string-db.org.'), { maxItems: 16 })
        }, { transient: true, nullable: true, owner: 'user' }),
        sections: object('The sections by id: whether each is shown and its options. Ids this build does not know are kept.',
            Object.fromEntries(SECTION_DEFAULTS.map(([id, visible, doc]) => [id, section(doc, visible)])), { open: true, plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'Sections' }),
        sectionOrder: list('Section ids in the order shown; ids missing from the list are appended in their default order. `links` is the Links section.', enumOf('A section id.', SECTION_IDS), { default: SECTION_IDS, plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'Section order' }),
        links: object('The Links section.', {
            columns: list('The var columns whose values the Links list offers (at most 12); null: the species’ default columns.', string('A var column name.'), { maxItems: 12, nullable: true, default: null }),
            listOpen: boolean('Whether the list of resources is open.', { default: false })
        }, { default: { columns: null, listOpen: false }, plots: 'none', why: 'no panel reads a Gene Set, and its run is not captured (design-0100-plot-spec.md: not_captured)', label: 'Links' })
    },
    normalizer: { name: 'normalizeConfig', file: 'static/js/panels/gene-set-utilities/state.js' }
};
