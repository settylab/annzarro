/**
 * Shared by the panel schema tests: the descriptors loaded quietly, the committed schema, the 180 documents of the docs
 * (68 panel sets incl. the 5 agents-page stories, 112 views) and one walker that names every key a configuration holds and the schema does not declare.
 */
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const STATIC = join(ROOT, 'static', 'js');

/** Import a module of the page; its failed settings fetch (no server here) is not the test's news. */
export async function quiet(relative) {
    const { error, log } = console;
    console.error = () => {};
    console.log = () => {};
    try { return await import(new URL(`file://${join(STATIC, relative)}`).href); } finally { console.error = error; console.log = log; }
}

export const readSchema = () => JSON.parse(readFileSync(join(STATIC, 'panels', 'panel-schema.json'), 'utf8'));

export async function descriptors() {
    const types = JSON.parse(readFileSync(join(STATIC, 'panels', 'panel-types.json'), 'utf8')).filter((t) => !t.reserved).map((t) => t.type);
    const out = {};
    for (const t of types) out[t] = (await quiet(`panels/schema/${t}.js`)).descriptor;
    return out;
}

/** Every panel set (`docs/_static/panelsets/*\/*.json`) and view (`docs/_tools/views/*.json`) of the docs: [{file, doc}]. */
export function corpus() {
    const out = [];
    const sets = join(ROOT, 'docs', '_static', 'panelsets');
    for (const dir of readdirSync(sets)) {
        for (const f of readdirSync(join(sets, dir)).filter((n) => n.endsWith('.json'))) out.push(...expand(`panelsets/${dir}/${f}`, JSON.parse(readFileSync(join(sets, dir, f), 'utf8'))));
    }
    const views = join(ROOT, 'docs', '_tools', 'views');
    for (const f of readdirSync(views).filter((n) => n.endsWith('.json'))) out.push(...expand(`views/${f}`, JSON.parse(readFileSync(join(views, f), 'utf8'))));
    return out;
}

/**
 * A file is a document, or a list of share links by name (`links-figs13.json`: `{dataset, fragment}` each, the view
 * compressed inside the fragment): a list holds no document to walk here (annzarro/tests/agent decodes them).
 */
function expand(file, doc) {
    if (doc.view || doc.layout) return [{ file, doc }];
    return [{ file, doc: null }];
}

/** The number of JSON files the corpus reads (the 68 sets and 112 views; a collection counts once). */
export function corpusFiles() {
    return new Set(corpus().map((d) => d.file.split('#')[0])).size;
}

/** The panel type of a tile id (`cell-plot-a` is `cell-plot`): the prefix before the last dash segment. */
export const typeOfId = (id) => String(id).split('-').slice(0, -1).join('-');

/** The first segment of every dotted path: the top-level keys the Plot Options registry writes. */
export function lookTops(entry) {
    return new Set(((entry.look && entry.look.options) || []).flatMap((o) => [o.key, o.unlinkedKey].filter(Boolean)).map((k) => k.split('.')[0]));
}

/**
 * The keys of `value` that the spec's `keys` do not declare, as paths; recurses into declared objects and lists that are
 * not `open`. A spec of another kind declares nothing to check.
 */
export function undeclared(spec, value, path = '') {
    const found = [];
    const walk = (s, v, p) => {
        if (!s || v === null || typeof v !== 'object') return;
        if (s.kind === 'list' && Array.isArray(v)) { v.forEach((item, i) => walk(s.items, item, `${p}/${i}`)); return; }
        if (s.kind !== 'object' || Array.isArray(v) || !s.keys || s.open) return;
        for (const [k, child] of Object.entries(v)) {
            if (!(k in s.keys)) found.push(`${p}/${k}`);
            else walk(s.keys[k], child, `${p}/${k}`);
        }
    };
    walk(spec, value, path);
    return found;
}

/** Undeclared top-level keys of one panel's configuration against the schema entry of its type, plus those inside declared objects. */
export function undeclaredInConfig(schema, type, config) {
    const entry = schema.panelTypes[type];
    if (!entry) return [`(no panel type ${type})`];
    const tops = lookTops(entry);
    const found = [];
    for (const [k, v] of Object.entries(config)) {
        if (k in entry.keys) found.push(...undeclared(entry.keys[k], v, `/${k}`));
        else if (!(k in schema.commonKeys) && !tops.has(k)) found.push(`/${k}`);
    }
    return found;
}

/** The documents' panel configurations: [{file, id, type, config}] from `view.layout.panelConfigs`. */
export function panelsOf(docs) {
    const out = [];
    for (const { file, doc } of docs) {
        if (!doc) continue;
        const view = doc.view || doc;
        const configs = (view.layout && view.layout.panelConfigs) || {};
        for (const [id, config] of Object.entries(configs)) out.push({ file, id, type: typeOfId(id), config });
    }
    return out;
}
