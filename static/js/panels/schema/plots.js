/**
 * What a key does to a plot, read from its spec (design-0100-one-source.md 5.2): `data` (it changes what is computed), `look` (only how it
 * is drawn) or `none` (neither: bookkeeping, a name, old links). Most keys are classed by their kind; a plain scalar says it with `plots`.
 * The attributes are in vocabulary.js; the rules they name are in rules.js. Pure: no DOM.
 */

const BY_KIND = new Set(['dataRef', 'panelRef', 'factor']);

/** The spec and every spec inside it (items, keys), with its path below `path`. */
// export-unused-ok: the Node tests read it (check 3)
export function* walkSpecs(spec, path) {
    if (!spec || typeof spec !== 'object') return;
    yield [path, spec];
    if (spec.items) yield* walkSpecs(spec.items, `${path}[]`);
    if (spec.keys) for (const [k, v] of Object.entries(spec.keys)) yield* walkSpecs(v, `${path}.${k}`);
}

/** The rule ids a spec names: its `rule`, one id or a list. */
// export-unused-ok: the Node tests read it (check 3)
export const ruleIdsOf = (spec) => (spec.rule === undefined ? [] : [].concat(spec.rule));

/** Whether something inside the spec (or it) is a data reference, a panel reference, a factor, a method family or a rule: what makes a compound key `data` by itself. */
// export-unused-ok: the Node tests read it (check 3)
export function holdsData(spec) {
    for (const [, s] of walkSpecs(spec, '')) if (BY_KIND.has(s.kind) || s.family || s.rule !== undefined) return true;
    return false;
}

/** The class of a top-level key: 'data', 'look' or 'none'; null where the key has to say it and did not. */
// export-unused-ok: the Node tests read it (check 3)
export function classOf(spec) {
    if (spec.transient || spec.owner === 'user') return 'none';
    if (BY_KIND.has(spec.kind) || spec.family) return 'data';
    return spec.plots || null;
}

/**
 * Why a top-level key is not classed (check 3, `key-plots-classed`), as a sentence that says what to do; null when it is.
 * @param {string} name - `<type>.<key>`
 */
// export-unused-ok: the Node tests read it (check 3)
export function plotsProblem(name, spec) {
    const say = `${name}: say what it does to the plot: \`plots: 'data'\` with \`rule\`, \`'look'\`, or \`'none'\` with \`why\``;
    const cls = classOf(spec);
    if (spec.plots !== undefined && !['data', 'look', 'none'].includes(spec.plots)) return `${name}: plots is '${spec.plots}'; use 'data', 'look' or 'none'`;
    if (BY_KIND.has(spec.kind) && spec.plots && spec.plots !== 'data') return `${name}: a ${spec.kind} is always \`data\`; remove plots '${spec.plots}'`;
    if (cls === null) return say;
    if (cls === 'none' && spec.plots === 'none' && !spec.why) return `${name}: \`plots: 'none'\` needs \`why\`: one sentence that says why no plot changes`;
    if (spec.plots === 'data' && !holdsData(spec)) return `${name}: \`plots: 'data'\` needs \`rule\` (or a data reference, a factor or a method family inside it)`;
    return null;
}
