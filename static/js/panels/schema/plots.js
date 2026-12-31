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

/**
 * The nested keys of a compound key that no one classed (check 3, nested keys). A scalar inside an object, a list or a factor says `plots`
 * ('look', or 'none' with `why`), or names its `rule` with `param` (a method selector, such as the rows of a section or the kind of a value, names its rules without one), or is a method enumeration (`family`), a reference or a factor. Not entered:
 * a key that is `look`, `none`, transient or the user's (its keys are that class), and an object that names a `rule` and a `param` (the whole
 * object is that one parameter of the rule).
 * @param {string} name - `<type>.<key>`
 * @returns {string[]} one sentence per unclassed nested key
 */
// export-unused-ok: the Node tests read it (check 3)
export function nestedProblems(name, spec) {
    if (spec.transient || spec.owner === 'user' || spec.plots === 'look' || spec.plots === 'none' || (spec.rule !== undefined && spec.param !== undefined)) return [];
    const out = [];
    const walk = (s, path) => {
        const kids = [...(s.keys ? Object.entries(s.keys).map(([k, v]) => [`${path}.${k}`, v]) : []), ...(s.items && s.items.keys ? [[`${path}[]`, s.items]] : [])];
        for (const [p, c] of kids) {
            if (c.transient || c.owner === 'user') continue;
            const own = c.keys || (c.items && c.items.keys);
            if (!own && c.plots === 'none' && !c.why) { out.push(`${p}: \`plots: 'none'\` needs \`why\`: one sentence that says why no plot changes`); continue; }
            if (!own && c.plots === 'data' && c.rule === undefined && !BY_KIND.has(c.kind) && !c.family) { out.push(`${p}: \`plots: 'data'\` needs \`rule\` (and \`param\`)`); continue; }
            if (c.plots === 'look' || c.plots === 'none') continue;
            if (own) { if (!(c.rule !== undefined && c.param !== undefined)) walk(c, p); continue; }
            if (BY_KIND.has(c.kind) || c.family || c.plots || c.rule !== undefined) continue;
            out.push(`${p}: a key inside \`${name.split('.')[0]}.${path.split('.')[0]}\` that changes what is computed says what it does: \`plots\` ('look' or 'none' with \`why\`), or \`rule\` with \`param\``);
        }
    };
    walk(spec, name.split('.').slice(1).join('.'));
    return out;
}
