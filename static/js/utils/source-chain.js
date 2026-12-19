/**
 * The sources one Update reaches: what a source reads, itself, and what reads any of them, so that one press leaves no plot of the
 * chain on earlier numbers. This module is a leaf: it imports nothing.
 *
 * @param {string} id
 * @param {Map<string, Map<string, *>>} reads - source -> the sources it reads (utils/group-sources.js `holds`)
 * @returns {string[]} each once, a source after everything it reads
 */
export function chainOf(id, reads) {
    const found = new Set();
    const above = (one) => { for (const up of (reads.get(one) || new Map()).keys()) if (!found.has(up)) { found.add(up); above(up); } };
    above(id);
    found.add(id);
    // a source that reads one of them is one of them; its own other inputs are too
    for (let before = 0; before !== found.size;) {
        before = found.size;
        for (const [one, ups] of reads) if (!found.has(one) && [...ups.keys()].some((up) => found.has(up))) { above(one); found.add(one); }
    }
    const order = new Set();
    const place = (one, path = new Set()) => {
        if (order.has(one) || path.has(one)) return;
        path.add(one);
        for (const up of (reads.get(one) || new Map()).keys()) place(up, path);
        order.add(one);
    };
    for (const one of found) place(one);
    return [...order];
}
