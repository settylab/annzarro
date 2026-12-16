/**
 * Check 9 of the one-source design (`words-follow-shape`): the memory that makes a key's sentence follow its shape.
 *
 * static/js/panels/panel-schema.words.json holds, per key of panel-schema.json, a hash of its shape (kind, values, bounds,
 * attributes: everything but its words) and a hash of its words (sentence, label, default note). Regenerating the schema
 * updates the snapshot by one rule: a key whose words changed records both hashes; a key whose shape changed and whose
 * words did not keeps its OLD shape hash, so the check keeps failing until the sentence is changed, or
 * `node scripts/gen-panel-schema.mjs --confirm <key>...` says the sentence is still true. `--confirm-attribute a,b` does so for the
 * entries that differ ONLY by those attributes (a new attribute added to many keys), and lists them; any other drift needs its key.
 *
 * A key's shape includes the names of its children and whether it has `items`, so a removed, renamed or restructured key makes
 * its PARENT drift. A panel type is an entry of its own (`cell-plot`: its attributes and its key names; words: label, summary).
 *
 * In scope: the keys of every panel type and its look options, the keys of the document envelope and view, the common keys and
 * the data-reference keys. Out of scope (no per-key sentence): `limits`, `slots`, `vocabulary`, `sources`, `reservedTypes`,
 * `builtInSlots`, `tileIds` and the document `limits`.
 */
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';

/** The spec fields that are words (`why` is the sentence of a key that does nothing to a plot). `section` only places a look option
 *  in the panel's controls; it is not what the key accepts. */
const WORDS = ['doc', 'label', 'defaultNote', 'why'];
const NOT_SHAPE = new Set([...WORDS, 'section', 'items']);

const canon = (v) => (Array.isArray(v) ? `[${v.map(canon).join(',')}]`
    : v && typeof v === 'object' ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canon(v[k])}`).join(',')}}`
        : JSON.stringify(v === undefined ? null : v));
const hash = (v) => createHash('sha256').update(canon(v)).digest('hex').slice(0, 12);

/** The spec of every key the schema holds, by dotted path (`cell-plot.colorMin`, `document.view.subset.n`, `list[]` for items). */
export function specsOf(schema) {
    const out = {};
    const add = (path, spec) => {
        if (path in out) throw new Error(`panel-words: two keys are called ${path}`);
        out[path] = spec;
        for (const [k, s] of Object.entries(spec.keys && !Array.isArray(spec.keys) ? spec.keys : {})) add(`${path}.${k}`, s);
        if (spec.items) add(`${path}[]`, spec.items);
    };
    for (const [t, p] of Object.entries(schema.panelTypes)) {
        const { keys, look, summary, ...attributes } = p;
        const options = Object.fromEntries((look ? look.options : []).map((o) => [o.key, o]));
        for (const k of Object.keys(options)) if (k in keys) throw new Error(`panel-words: two keys are called ${t}.${k}`);
        add(t, { ...attributes, doc: summary, lookKind: look ? look.kind : null, keys: { ...keys, ...options } });
    }
    out.panelTypes = { names: Object.keys(schema.panelTypes).sort() };
    add('document.envelope', schema.document.envelope);
    add('document.view', schema.document.view);
    add('common', { keys: schema.commonKeys });
    add('dataRef', { keys: schema.dataRef.keys });
    return out;
}

/** The hash of a spec's shape; `leaveOut` names attributes to ignore (for `--confirm-attribute`). */
function shapeHash(spec, leaveOut = []) {
    const shape = Object.fromEntries(Object.entries(spec).filter(([k]) => !NOT_SHAPE.has(k) && !leaveOut.includes(k)));
    if (spec.keys && !Array.isArray(spec.keys) && !leaveOut.includes('keys')) shape.keys = Object.keys(spec.keys).sort();
    shape.hasItems = Boolean(spec.items);
    return hash(shape);
}
const wordsHash = (spec) => hash(WORDS.map((w) => spec[w] ?? ''));
const EMPTY_WORDS = wordsHash({});

/** `{path: {shape, words}}` of a schema as it is now. */
export function currentOf(schema) {
    const out = {};
    for (const [path, spec] of Object.entries(specsOf(schema))) out[path] = { shape: shapeHash(spec), words: wordsHash(spec) };
    return out;
}

/** The snapshot after a regeneration: see the header for the rule. */
export function updated(previous, current) {
    const out = {};
    for (const [path, now] of Object.entries(current)) {
        const had = previous[path];
        out[path] = !had || had.words !== now.words ? { ...now } : { shape: had.shape, words: had.words };
    }
    return out;
}

/** `--confirm`: the sentence of each of `paths` (one path or a list) is still true under its new shape. */
export function confirmed(snapshot, current, paths) {
    const out = { ...snapshot };
    for (const path of [].concat(paths)) {
        if (!current[path]) throw new Error(`panel-words: no key ${path} in panel-schema.json`);
        if (!snapshot[path]) throw new Error(`panel-words: ${path} is not in the snapshot yet: run \`node scripts/gen-panel-schema.mjs\` first`);
        out[path] = { shape: current[path].shape, words: snapshot[path].words };
    }
    return out;
}

/** `--confirm-attribute a,b`: an entry whose current shape, with exactly those attributes left out, hashes to its snapshot shape
 *  gains only those attributes: the migration of a new attribute onto many keys. Every other drift stays. */
export function confirmedAttributes(snapshot, schema, attributes) {
    const out = { ...snapshot };
    const done = [];
    for (const [path, spec] of Object.entries(specsOf(schema))) {
        const had = snapshot[path];
        if (had && had.words === wordsHash(spec) && had.shape !== shapeHash(spec) && had.shape === shapeHash(spec, attributes)) {
            out[path] = { shape: shapeHash(spec), words: had.words };
            done.push(path);
        }
    }
    return { snapshot: out, confirmed: done };
}

/** What the check says: the keys whose snapshot is not current (`stale`), and those whose shape changed under unchanged words (`drift`). */
export function problems(snapshot, current) {
    const stale = [...new Set([...Object.keys(snapshot), ...Object.keys(current)])].filter((p) => !snapshot[p] || !current[p] || snapshot[p].words !== current[p].words);
    const drift = Object.keys(current).filter((p) => snapshot[p] && !stale.includes(p) && snapshot[p].shape !== current[p].shape);
    return { stale, drift };
}

export const driftText = (path, current) => `${path} changed shape and its sentence did not. Read the sentence; change it, or confirm it: \`node scripts/gen-panel-schema.mjs --confirm ${path}\``
    + (current && path.includes('.') && current[path] && current[path].words === EMPTY_WORDS ? ' (the key has no sentence: add one)' : '');

const text = (o) => `{\n${Object.keys(o).sort().map((k) => ` ${JSON.stringify(k)}: ${JSON.stringify(o[k])}`).join(',\n')}\n}\n`;
export const readSnapshot = (file) => { try { return JSON.parse(readFileSync(file, 'utf8')); } catch (e) { if (e.code === 'ENOENT') return {}; throw e; } };
export const writeSnapshot = (file, o) => writeFileSync(file, text(o));
