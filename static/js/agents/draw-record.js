/**
 * What the lane uploads for one plot (the PUT body of `renders/<id>/panels/<panel>`), made from a record of `annzarroHeadless.run`:
 * the facts the page reports about the plot and, when it was drawn, its images. Pure: tested in Node.
 */

/** The browser that drew, as the recipe names it ("Chrome/131.0.6778.86"); '' when it cannot be told. */
export function browserName(userAgent = globalThis.navigator ? globalThis.navigator.userAgent : '') {
    const found = /(Edg|Chrome|Firefox|Version)\/([\d.]+)/.exec(userAgent || '');
    if (!found) return '';
    const name = found[1] === 'Edg' ? 'Edge' : found[1] === 'Version' ? 'Safari' : found[1];
    return `${name}/${found[2]}`;
}

/**
 * @param {object} record - one entry of run()'s `panels`
 * @param {object} [env] - {browser, version}
 */
export function uploadBody(record, { browser = browserName(), version = '' } = {}) {
    const body = {
        ok: !!record.ok, state: record.state || '', message: record.message || '', reason: record.reason || '', seconds: record.seconds || 0,
        coverage: record.coverage || null, notices: record.notices || null, drawn: record.drawn || null, subset: record.subset || null, why: record.why ? String(record.why) : '',
        browser, annzarro: version,
    };
    if (record.scaled) body.scaled = true;      // a check's layout.png taller than the upload allows was scaled down as a whole
    if (record.cut) body.cut = Number(record.cut) || 0;      // how many plots of a check's layout.png go on below their tile
    if (record.unplaced) body.unplaced = Number(record.unplaced) || 0;      // a check whose set had no tree to read: how many plots stand in the fallback arrangement
    if (record.ok && record.images) body.images = { ...record.images };
    return body;
}
