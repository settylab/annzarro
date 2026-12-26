/** Whether two filters of a table leave the same rows, by what they say: a table writes one back in a form of its own, with more beside each condition. */
export function sameFilter(a, b) {
    const rows = (f) => (f && Array.isArray(f.criteria) ? f.criteria.filter(Boolean) : []);
    const [was, is] = [rows(a), rows(b)], values = (c) => JSON.stringify([c.value ?? [c.value1, c.value2]].flat().filter((v) => v !== undefined && v !== '').map(String));
    if (was.length !== is.length || (was.length > 1 && (a.logic || 'AND') !== (b.logic || 'AND'))) return false;
    return was.every((c, i) => (c.criteria || is[i].criteria ? sameFilter(c, is[i])
        : c.condition === is[i].condition && values(c) === values(is[i]) && (c.data === is[i].data || (!!c.origData && c.origData === is[i].origData))));
}
