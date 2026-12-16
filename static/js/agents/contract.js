/**
 * What the server says to the page: `contract.json`, written from the server's own modules by `python -m annzarro.server.agent.contract`
 * (design 0.10.0, one source, section 6). The page reads its routes' bodies, enumerations, limits, header names, id patterns and the commands
 * it prints from here and types none of them again.
 *
 * `refusal` is the page's copy of the server's validator (`annzarro/server/agent/shape.py`): the same property vocabulary, held to it by
 * vectors (`annzarro/tests/data/agent_shape_vectors.json`, read by both sides).
 */
import CONTRACT from './contract.json' with { type: 'json' };

// export-unused-ok: the whole contract, for the tests that hold the page to it (agents-contract.test.mjs)
export const contract = CONTRACT;
export const { api, headers, patterns, enums, limits, commands, routes, documents } = CONTRACT;

/** A pattern of the contract as a RegExp (the server reads the same text with `re.search`). */
export const pattern = (name) => new RegExp(patterns[name]);

/** A limit given in seconds, in milliseconds. */
export const ms = (name) => limits[name] * 1000;

/**
 * Words keyed by an enumeration of the contract: `words` must name every member and none else, so a member the contract gains, or loses, is
 * a failure here and not a missing sentence on a user's screen. Returns `words`, frozen.
 */
export function wordsFor(members, words) {
    const have = Object.keys(words);
    const missing = members.filter((m) => !have.includes(m));
    const extra = have.filter((k) => !members.includes(k));
    if (missing.length || extra.length) {
        throw new Error(`words must name each of ${members.join(', ')}: missing ${missing.join(', ') || 'none'}, extra ${extra.join(', ') || 'none'}`);
    }
    return Object.freeze({ ...words });
}

const KINDS = {
    string: (v) => typeof v === 'string',
    boolean: (v) => typeof v === 'boolean',
    integer: (v) => Number.isInteger(v),
    number: (v) => typeof v === 'number',
    array: (v) => Array.isArray(v),
    object: (v) => v !== null && typeof v === 'object' && !Array.isArray(v),
    null: (v) => v === null,
};

/** Whether `value` is inside everything the property `spec` declares (the server's `fits`). A spec with no `type` takes any value. */
// export-unused-ok: the property check, held to the server's by the vectors (agents-contract.test.mjs)
export function fits(spec, value) {
    const kinds = spec.type === undefined ? [] : [].concat(spec.type);
    if (kinds.length && !kinds.some((k) => KINDS[k](value))) return false;
    if ('enum' in spec && !spec.enum.some((e) => e === value)) return false;
    if (typeof value === 'string') {
        // Python counts characters, not UTF-16 units
        const length = [...value].length;
        return length >= (spec.minLength ?? 0) && length <= (spec.maxLength ?? Infinity) && (!('pattern' in spec) || new RegExp(spec.pattern).test(value));
    }
    if (typeof value === 'number') {
        return (!('exclusiveMinimum' in spec) || value > spec.exclusiveMinimum) && (!('minimum' in spec) || value >= spec.minimum)
            && (!('maximum' in spec) || value <= spec.maximum);
    }
    if (Array.isArray(value)) {
        return value.length >= (spec.minItems ?? 0) && value.length <= (spec.maxItems ?? Infinity) && (!('items' in spec) || value.every((v) => fits(spec.items, v)));
    }
    return true;
}

/**
 * `null` when `body` is acceptable to the route's published shape, else the key it fails ('' when the body is not an object or holds a key a
 * closed shape does not know): the server's `Shape.refusal`.
 */
export function refusal(shape, body) {
    if (!KINDS.object(body)) return '';
    const known = Object.keys(shape.properties);
    if (!shape.additionalProperties && Object.keys(body).some((k) => !known.includes(k))) return '';
    for (const key of known) {
        if (!(key in body)) {
            if (shape.required.includes(key)) return key;
        } else if (!fits(shape.properties[key], body[key])) return key;
    }
    return null;
}

/** The published body of a route, by the server's endpoint name (`view_put`, `grant_level`, ...); a route with several bodies names the form. */
export function bodyOf(endpoint, form = null) {
    const route = routes[endpoint];
    const body = route && (form ? route.forms && route.forms[form] : route.body);
    if (!body) throw new Error(`the contract has no body for ${endpoint}${form ? `/${form}` : ''}`);
    return body;
}
