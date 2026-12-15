/**
 * The input of a Count Plot row after its source was chosen (controls-model.js re-exports `inputFromSource`).
 */
const SOURCE_FIELDS = ['type', 'key', 'column', 'layer'];
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

/** Whether two stored sources read the same thing. */
export const sameSource = (a, b) => isObject(a) && isObject(b) && SOURCE_FIELDS.every((f) => (a[f] || '') === (b[f] || ''));

/**
 * An input after its source was chosen: the same input when the source is the same; otherwise one of the new source,
 * which keeps only the lock (the levels, renames and binning were of the old source). `lock` is the item chooser's pick:
 * true keeps the gene, false follows the focus; left out, the lock stays as it is.
 * @param {?Object} p - the input now
 * @param {?Object} source - the new source, or null for none
 * @param {boolean} [lock]
 * @returns {?Object}
 */
export function inputFromSource(p, source, lock) {
    if (!source) return null;
    const locked = lock === undefined ? !!(p && p.locked) : !!lock;
    const same = !!p && sameSource(p.source, source);
    if (same && !!p.locked === locked) return p;
    const out = same ? { ...p } : { source };
    if (locked) out.locked = true; else delete out.locked;
    return out;
}
