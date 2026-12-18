#!/usr/bin/env node
/**
 * Generate static/js/panels/panel-schema.json: what an author (a person or an agent) can write in a panel set.
 *
 *   node scripts/gen-panel-schema.mjs            write the files
 *   node scripts/gen-panel-schema.mjs --check    exit 1 when a committed file differs (the Node drift test does the same)
 *   node scripts/gen-panel-schema.mjs --confirm <key>...   keys changed shape and their sentences are still true: record the new shapes (check 9)
 *   node scripts/gen-panel-schema.mjs --confirm-attribute <a,b,...>   the same for the entries that differ only by those attributes (lists them)
 *
 * It writes a second file beside it, static/js/panels/page-facts.json: how the page computes and what it reports (the methods of the
 * menus with the server's lists of them, the rules of panels/schema/rules.js with the page's own words for each method, and the inspect
 * record of panels/schema/inspect-record.js). annzarro/agent/facts.py reads it.
 *
 * Three sources, so that nothing is typed twice:
 *   - the look options of the plot kinds, from `fieldsOf(kind)` (panels/plot-utilities/options-schema.js);
 *   - the allowed values, from the constants the normalisers test against (the descriptors import them);
 *   - the structure, from one descriptor per panel type (panels/schema/<type>.js, the nine-kind vocabulary) and the
 *     document grammar (panels/schema/document.js). The Cell Plot, the Gene Plot and the two tables build their
 *     `_settings` defaults from the same descriptors.
 * The limits are those of static/js/limits-defaults.json (generated from annzarro/core/cost_limits.py).
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import * as words from './panel-words.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const STATIC = join(ROOT, 'static', 'js');
export const SCHEMA_PATH = join(STATIC, 'panels', 'panel-schema.json');
export const WORDS_PATH = join(STATIC, 'panels', 'panel-schema.words.json');
export const FACTS_PATH = join(STATIC, 'panels', 'page-facts.json');
const here = (p) => pathToFileURL(join(STATIC, p)).href;

/** The page's modules log a failed settings fetch when imported outside a browser; the build says nothing about it. */
async function quietImport(url) {
    const { error, log } = console;
    console.error = () => {};
    console.log = () => {};
    try { return await import(url); } finally { console.error = error; console.log = log; }
}

/** The word an `allTick` number field stores for All (utils/legend-length.js); loaded with the registry in `load()`. */
let ALL_WORD = null;

const SCHEMA_VERSION = 1;
const FACTS_VERSION = 1;
/** The spec keys that are written apart (everything else a spec carries is copied: min, max, values, slots, panelType, ...). */
const APART = new Set(['kind', 'doc', 'default', 'defaultNote', 'items', 'keys']);

/** A spec as plain JSON: defaults evaluated, functions gone. */
function serialiseSpec(spec) {
    const out = { kind: spec.kind, doc: spec.doc };
    for (const [k, v] of Object.entries(spec)) {
        if (APART.has(k) || v === undefined || typeof v === 'function') continue;
        out[k] = Array.isArray(v) ? [...v] : v;
    }
    if ('default' in spec) {
        const d = typeof spec.default === 'function' ? spec.default() : spec.default;
        if (d !== undefined) out.default = JSON.parse(JSON.stringify(d));
        if (spec.defaultNote) out.defaultNote = spec.defaultNote;
    }
    if (spec.items) out.items = serialiseSpec(spec.items);
    if (spec.keys) out.keys = Object.fromEntries(Object.entries(spec.keys).map(([k, v]) => [k, serialiseSpec(v)]));
    return out;
}

const choiceValues = (choices) => choices.map((c) => (Array.isArray(c) ? c[0] : c));

/** A Plot Options field as a spec (`key` is its dotted path in the configuration). */
function fieldToOption(field, kind, defaultOf, helpOf) {
    const option = { key: field.path, section: field.section, label: field.label };
    const help = helpOf(field, kind);
    if (help) option.doc = help;
    switch (field.type) {
    case 'number': case 'range': option.kind = 'number'; break;
    case 'check': option.kind = 'boolean'; break;
    case 'select': {
        option.kind = 'enum';
        const values = choiceValues(field.choices || []);
        if (values.includes(null)) option.nullable = true;
        option.values = values.filter((v) => v !== null);
        break;
    }
    case 'color': option.kind = 'string'; option.format = 'color'; option.nullable = true; break;
    case 'text': option.kind = 'string'; if (field.maxlength) option.maxLength = field.maxlength; break;
    case 'margins': option.kind = 'object'; option.keys = ['t', 'r', 'b', 'l', 'pad']; if (field.unlinkedPath) option.unlinkedKey = field.unlinkedPath; break;
    default: throw new Error(`gen-panel-schema: field ${field.id} of ${kind} has the unknown type ${field.type}`);
    }
    for (const k of ['min', 'max']) if (typeof field[k] === 'number') option[k] = field[k];
    // a number with an All tick also takes the word the tick stores (options-schema.js `clean`); check and the view form read `orValues`
    if (field.allTick) option.orValues = [ALL_WORD];
    const raw = field.dflt;
    let dflt = defaultOf(field, kind, {});
    if (dflt === undefined) dflt = null;
    option.default = dflt;
    if (typeof raw === 'function' || (raw && typeof raw === 'object' && Object.values(raw).some((v) => typeof v === 'function'))) option.defaultDependsOn = 'the plot';
    return option;
}

/** Everything the generator reads, imported once. */
async function load() {
    const types = JSON.parse(readFileSync(join(STATIC, 'panels', 'panel-types.json'), 'utf8')).filter((t) => !t.reserved);
    // the modules that register the plot kinds in the Plot Options registry, and the sources that register providers
    await quietImport(here('panels/plot-utilities/aesthetics-kinds.js'));
    await quietImport(here('panels/cell-gene/options.js'));
    await quietImport(here('panels/cell-count/options.js'));
    for (const f of ['group-stat-source', 'cell-table-source', 'score-source', 'cell-group-source', 'table-stat-source']) await quietImport(here(`utils/${f}.js`));
    const reg = await quietImport(here('utils/source-registry.js'));
    const schema = await quietImport(here('panels/plot-utilities/options-schema.js'));
    ALL_WORD = (await quietImport(here('utils/legend-length.js'))).LEGEND_ALL;
    const vocab = await quietImport(here('panels/schema/vocabulary.js'));
    const doc = await quietImport(here('panels/schema/document.js'));
    const index = await quietImport(here('panels/schema/index.js'));
    const defs = await quietImport(here('utils/definitions.js'));
    const rules = await quietImport(here('panels/schema/rules.js'));
    const record = await quietImport(here('panels/schema/inspect-record.js'));
    return { types, reg, schema, vocab, doc, index, descriptors: index.DESCRIPTORS, defs, rules, record };
}

/** The providers (gene score, cell grouping, ...) as the schema states them: what they read, and which panel types their `key` may name. */
function sourcesOf(reg) {
    const out = {};
    for (const p of reg.allSources().slice().sort((a, b) => a.type.localeCompare(b.type))) {
        out[p.type] = { entity: p.entity, valueType: p.valueType, consumers: [...p.consumers] };
        if (p.names) out[p.type].panelTypes = [...p.names];
        if (p.readsClosed) out[p.type].readsClosed = true;
    }
    return out;
}

/** The panel-schema.json object. */
export async function buildSchema() {
    const { types, reg, schema, vocab, doc, index, descriptors } = await load();
    const limits = JSON.parse(readFileSync(join(STATIC, 'limits-defaults.json'), 'utf8'));
    delete limits._comment;

    const panelTypes = {};
    for (const t of types) {
        const d = descriptors[t.type];
        if (!d) throw new Error(`gen-panel-schema: no descriptor for ${t.type}`);
        const entry = { label: t.label, summary: d.summary, plot: t.plot === true, keys: {} };
        for (const a of vocab.TYPE_ATTRIBUTES) if (d[a] !== undefined) entry[a] = JSON.parse(JSON.stringify(d[a]));
        for (const [k, s] of Object.entries(d.keys)) entry.keys[k] = serialiseSpec(s);
        if (d.look) {
            entry.look = {
                kind: d.look,
                options: schema.fieldsOf(d.look).map((f) => fieldToOption(f, d.look, schema.defaultOf, schema.helpOf))
            };
        }
        // the providers (gene score, cell grouping, ...) each axis role of the panel also takes, from the source registry
        const providers = {};
        for (const role of ['x', 'y', 'z', 'color', 'hover', 'column']) {
            const types2 = reg.sourcesFor(t.type, [role]).map((p) => p.type);
            if (types2.length) providers[role] = types2;
        }
        if (Object.keys(providers).length) entry.providers = providers;
        if (d.normalizer) entry.normalizer = d.normalizer;
        panelTypes[t.type] = entry;
    }

    return {
        _comment: 'Generated by `node scripts/gen-panel-schema.mjs` from the panel descriptors (static/js/panels/schema/), the Plot Options registry and the normalisers\' constants; do not edit.',
        schema: SCHEMA_VERSION,
        vocabulary: [...vocab.KINDS],
        document: {
            envelope: serialiseSpec(doc.documentGrammar.envelope),
            view: serialiseSpec(doc.documentGrammar.view),
            limits: { ...doc.documentGrammar.limits }
        },
        commonKeys: {
            id: { kind: 'string', doc: 'The panel id; equal to its key in `panelConfigs`.' },
            title: { kind: 'string', doc: 'The panel\'s title.' },
            controlsVisible: { kind: 'boolean', doc: 'Whether the panel\'s controls are shown; the hierarchy and `controlState` hold it too.', transient: true },
            isSelectionTile: { kind: 'boolean', doc: 'Written by the app for the chooser tile.', transient: true }
        },
        tileIds: 'A tile id is `<panel type>-<anything unique>`: the type is the prefix before the last dash segment, e.g. `cell-plot-a`.',
        dataRef: { keys: Object.fromEntries(Object.entries(vocab.DATA_REF_KEYS).map(([k, v]) => [k, serialiseSpec(v)])),
            builtInSlots: Object.keys(vocab.SLOTS).filter((k) => vocab.SLOTS[k].plottable) },
        slots: JSON.parse(JSON.stringify(vocab.SLOTS)),
        sources: sourcesOf(reg),
        reservedTypes: [...index.RESERVED_TYPES],
        limits,
        panelTypes
    };
}

export async function render() {
    return `${JSON.stringify(await buildSchema(), null, 2)}\n`;
}

/** The page-facts.json object: the methods of each family, every rule (a menu method with the page's own words), the inspect record. */
export async function buildFacts() {
    const { defs, rules, record } = await load();
    const methods = {};
    for (const [family, ids] of Object.entries(defs.FAMILIES)) {
        const link = defs.FAMILY_LINKS[family];
        if (!link) throw new Error(`gen-panel-schema: family ${family} has no prefix and python in FAMILY_LINKS (utils/definitions.js)`);
        methods[family] = { prefix: link.prefix, python: link.python, ...(link.why ? { why: link.why } : {}), ids: ids() };
    }
    const out = {};
    for (const id of rules.RULE_IDS) {
        const r = rules.RULES[id];
        const words = rules.wordsOf(id);
        out[id] = JSON.parse(JSON.stringify({ version: r.version, ...(r.family ? { family: r.family } : {}), ...(words || {}), ...(r.math ? { math: r.math } : {}),
            params: r.params, outputs: r.outputs, code: r.code, reference: r.reference, pseudocode: r.pseudocode }));
    }
    return {
        _comment: 'Generated by `node scripts/gen-panel-schema.mjs` from panels/schema/rules.js, panels/schema/inspect-record.js and the page\'s method definitions (utils/definitions.js); do not edit.',
        facts: FACTS_VERSION,
        methods,
        rules: out,
        record: JSON.parse(JSON.stringify({ tile: record.INSPECT_RECORD.tile, facts: record.INSPECT_RECORD.facts, view: record.INSPECT_RECORD.view })),
        states: [...record.INSPECT_RECORD.states]
    };
}

export async function renderFacts() {
    return `${JSON.stringify(await buildFacts(), null, 2)}\n`;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
    const files = [[SCHEMA_PATH, await render(), 'panel-schema.json'], [FACTS_PATH, await renderFacts(), 'page-facts.json']];
    const text = files[0][1];
    const confirm = process.argv.findIndex((a) => a === '--confirm' || a === '--confirm-attribute');
    if (confirm > 0) {
        const have = words.readSnapshot(WORDS_PATH), now = words.currentOf(JSON.parse(text)), args = process.argv.slice(confirm + 1).filter((a) => !a.startsWith('--'));
        if (!args.length) { console.error('usage: --confirm <key>... | --confirm-attribute <a,b,...>'); process.exit(2); }
        let next, keys;
        try {
            if (process.argv[confirm] === '--confirm') { keys = args; next = words.confirmed(have, now, keys); }
            else ({ snapshot: next, confirmed: keys } = words.confirmedAttributes(have, JSON.parse(text), args[0].split(',')));
        } catch (e) { console.error(e.message); process.exit(2); }
        words.writeSnapshot(WORDS_PATH, next);
        console.log(`confirmed ${keys.length} key(s) in ${WORDS_PATH}:\n${keys.join('\n')}`);
    } else if (process.argv.includes('--check')) {
        const stale = files.filter(([path, text]) => readFileSync(path, 'utf8') !== text);
        for (const [, , name] of stale) console.error(`${name} is stale: run \`node scripts/gen-panel-schema.mjs\``);
        process.exit(stale.length ? 1 : 0);
    } else {
        for (const [path, text] of files) { writeFileSync(path, text); console.log(`wrote ${path}`); }
        words.writeSnapshot(WORDS_PATH, words.updated(words.readSnapshot(WORDS_PATH), words.currentOf(JSON.parse(text))));
    }
    process.exit(0);
}
