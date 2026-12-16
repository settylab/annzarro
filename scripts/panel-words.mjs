/**
 * Check 9 of the one-source design (`words-follow-shape`): the memory that makes a key's sentence follow its shape.
 *
 * static/js/panels/panel-schema.words.json holds, per key of panel-schema.json, a hash of its shape (kind, values, bounds,
 * attributes: everything but its words) and a hash of its words (sentence, label, default note). Regenerating the schema
 * updates the snapshot by one rule: a key whose words changed records both hashes; a key whose shape changed and whose
 * words did not keeps its OLD shape hash, so the check keeps failing until the sentence is changed, or
 * `node scripts/gen-panel-schema.mjs --confirm <key>` says the sentence is still true.
 */
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';

/** The spec fields that are words. `section` only places a look option in the panel's controls; it is not what the key accepts. */
const WORDS = ['doc', 'label', 'defaultNote'];
const NOT_SHAPE = new Set([...WORDS, 'section', 'keys', 'items']);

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
        for (const [k, s] of Object.entries(p.keys)) add(`${t}.${k}`, s);
        for (const o of p.look ? p.look.options : []) add(`${t}.${o.key}`, o);
    }
    for (const part of ['envelope', 'view']) for (const [k, s] of Object.entries(schema.document[part].keys)) add(`document.${part}.${k}`, s);
    for (const [k, s] of Object.entries(schema.commonKeys)) add(`common.${k}`, s);
    for (const [k, s] of Object.entries(schema.dataRef.keys)) add(`dataRef.${k}`, s);
    return out;
}

/** `{path: {shape, words}}` of a schema as it is now. */
export function currentOf(schema) {
    const out = {};
    for (const [path, spec] of Object.entries(specsOf(schema))) {
        const shape = Object.fromEntries(Object.entries(spec).filter(([k]) => !NOT_SHAPE.has(k)));
        out[path] = { shape: hash(shape), words: hash(WORDS.map((w) => spec[w] ?? '')) };
    }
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

/** `--confirm`: the sentence of `path` is still true under its new shape. */
export function confirmed(snapshot, current, path) {
    if (!current[path]) throw new Error(`panel-words: no key ${path} in panel-schema.json`);
    return { ...snapshot, [path]: { ...(snapshot[path] || current[path]), shape: current[path].shape, words: snapshot[path] ? snapshot[path].words : current[path].words } };
}

/** What the check says: the keys whose snapshot is not current (`stale`), and those whose shape changed under unchanged words (`drift`). */
export function problems(snapshot, current) {
    const stale = [...new Set([...Object.keys(snapshot), ...Object.keys(current)])].filter((p) => !snapshot[p] || !current[p] || snapshot[p].words !== current[p].words);
    const drift = Object.keys(current).filter((p) => snapshot[p] && !stale.includes(p) && snapshot[p].shape !== current[p].shape);
    return { stale, drift };
}

export const driftText = (path) => `${path} changed shape and its sentence did not. Read the sentence; change it, or confirm it: \`node scripts/gen-panel-schema.mjs --confirm ${path}\``;

const text = (o) => `{\n${Object.keys(o).sort().map((k) => ` ${JSON.stringify(k)}: ${JSON.stringify(o[k])}`).join(',\n')}\n}\n`;
export const readSnapshot = (file) => { try { return JSON.parse(readFileSync(file, 'utf8')); } catch (e) { if (e.code === 'ENOENT') return {}; throw e; } };
export const writeSnapshot = (file, o) => writeFileSync(file, text(o));
