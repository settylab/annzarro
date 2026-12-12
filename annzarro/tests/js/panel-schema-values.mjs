/**
 * Values generated from a spec of the descriptor vocabulary, deterministically (a seeded generator): a valid one, and
 * one outside what the spec allows. Used by the property tests that hold the descriptors to the normalisers.
 */

/** mulberry32: a small seeded generator, so a failure names the same value on every run. */
export function rng(seed) {
    let a = seed >>> 0;
    return () => {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

const pick = (r, list) => list[Math.floor(r() * list.length)];

/** A value the spec allows. `ctx.ref` names what a data reference or a factor is made of. */
export function validValue(spec, r, ctx = {}) {
    switch (spec.kind) {
    case 'string': return `v${Math.floor(r() * 1000)}`;
    case 'boolean': return r() < 0.5;
    case 'enum': return pick(r, spec.values);
    case 'number': {
        const lo = typeof spec.min === 'number' ? spec.min : 0;
        const hi = typeof spec.max === 'number' ? spec.max : lo + 10;
        const x = lo + r() * (hi - lo);
        return spec.integer ? Math.max(Math.ceil(lo), Math.min(Math.floor(hi), Math.round(x))) : Math.round(x * 100) / 100;
    }
    case 'list': return [validValue(spec.items, r, ctx)];
    case 'object': {
        const out = {};
        for (const [k, s] of Object.entries(spec.keys || {})) if (!s.transient && r() < 0.6) out[k] = validValue(s, r, ctx);
        return out;
    }
    case 'dataRef': return { type: spec.slots[0], key: 'k1', ...(spec.slots[0] === 'obsm' ? { column: '0' } : {}) };
    case 'panelRef': return `${Array.isArray(spec.panelType) ? spec.panelType[0] : spec.panelType}-a`;
    case 'factor': return { source: { type: 'obs', key: 'k1' } };
    default: throw new Error(`unknown kind ${spec.kind}`);
    }
}

/** A value outside the spec, or undefined when the spec accepts anything of its shape (a free object). */
export function invalidValue(spec) {
    switch (spec.kind) {
    case 'enum': return 'zz_not_allowed';
    case 'number': return typeof spec.max === 'number' ? spec.max + 1000 : typeof spec.min === 'number' ? spec.min - 1000 : 'zz_not_a_number';
    case 'boolean': return 'zz_not_a_boolean';
    case 'string': return 12345;
    case 'list': return 'zz_not_a_list';
    default: return undefined;
    }
}
