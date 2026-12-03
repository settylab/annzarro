/**
 * The values of `source` at `indices`, as a typed array when they are numbers.
 *
 * The regular plot cuts a table-filtered or masked series with this. A typed source gives the same typed kind. A plain source
 * (the loaders hand the page JSON arrays) gives a Float64Array when every value taken is a number (NaN is one), which Plotly takes
 * as it is (no copy into a calc array) and which lives outside the JS heap; a plain array that holds anything else (null for a
 * gap, strings, booleans) stays a plain array, with its values as they were, so no value changes meaning (null is not 0).
 * @param {ArrayLike<*>} source
 * @param {ArrayLike<number>} indices
 */
export function takeAt(source, indices) {
  const n = indices.length;
  if (ArrayBuffer.isView(source) && !(source instanceof DataView) && !(source instanceof BigInt64Array) && !(source instanceof BigUint64Array)) {
    const out = new source.constructor(n);
    for (let i = 0; i < n; i++) out[i] = source[indices[i]];
    return out;
  }
  const out = new Array(n);
  let numbers = true;
  for (let i = 0; i < n; i++) {
    const v = source[indices[i]];
    out[i] = v;
    if (numbers && typeof v !== 'number') numbers = false;
  }
  return numbers ? Float64Array.from(out) : out;
}

/** Whether `v` is a list of values: a plain array or a typed one (a trace's x and y are either). */
export function isList(v) {
  return Array.isArray(v) || (ArrayBuffer.isView(v) && !(v instanceof DataView));
}
