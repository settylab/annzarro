/**
 * The codes people copy between AnnZarro and an agent (contract 0.10.0, 5.2): `AZA1-…` is the request code an agent prints, `AZS1-…`
 * AnnZarro's own key, `AZC1-…` the connect string of the prompt. The same rule as `annzarro/agent/fingerprint.py`: characters of the
 * pairing alphabet, then two check characters, the remainder by 1021 of the number the characters make in base 32.
 *
 * The check finds copying mistakes and proves nothing about who made a code. Pure functions, run by `node --test`.
 */
const ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const PRIME = 1021;
const REQUEST = 'AZA1';
const CONNECT = 'AZC1';
const REQUEST_LETTERS = 40; // contract-value-ok: the characters of a key's fingerprint (wire.FINGERPRINT_LENGTH), not limits.nameChars
const CONNECT_LETTERS = 60;
const CHECK = 2;

/** The two characters that follow `letters` (upper case, no separators, no prefix). */
// export-unused-ok: held to the contract's table by agents-request-code.test.mjs
export function checkCharacters(letters) {
    let rest = 0;
    for (const letter of letters) rest = (rest * ALPHABET.length + ALPHABET.indexOf(letter)) % PRIME;
    return ALPHABET[Math.floor(rest / ALPHABET.length)] + ALPHABET[rest % ALPHABET.length];
}

const written = (prefix, body) => [prefix, ...body.match(/.{1,4}/g)].join('-');

/** How many different codes with `prefix` stand whole and right in `text`. */
function different(text, prefix, letters) {
    const every = new RegExp(`${[...prefix].join('[\\s-]*')}((?:[\\s-]*[${ALPHABET}]){${letters + CHECK}})(?![A-Z0-9])`, 'gi');
    const bodies = [...text.matchAll(every)].map((m) => m[1].replace(/[\s-]/g, '').toUpperCase());
    return new Set(bodies.filter((b) => checkCharacters(b.slice(0, letters)) === b.slice(letters))).size;
}

/** The first code with `prefix` in `text`, as it is written: `{code}`, or `{wrong: true}` where one was begun and is not right, or null. */
function find(text, prefix, letters) {
    const at = new RegExp(`${[...prefix].join('[\\s-]*')}((?:[\\s-]*[${ALPHABET}]){${letters + CHECK}})(?![A-Z0-9])`, 'i').exec(text);
    const body = at ? at[1].replace(/[\s-]/g, '').toUpperCase() : '';
    if (body && checkCharacters(body.slice(0, letters)) === body.slice(letters)) return { code: written(prefix, body) };
    return new RegExp([...prefix].join('[\\s-]*'), 'i').test(text) ? { wrong: true } : null;
}

/**
 * What the user pasted, read as a request code. The agent prints it in a sentence ("Request code: AZA1-…. Give the user this line …"), so
 * the code is found inside a longer text, whatever its case, hyphens and line breaks.
 * Two different codes are two agents: which one the user means is theirs to say.
 * @returns {{code: string} | {error: 'copied_wrongly' | 'not_a_request_code' | 'several_codes'}}
 */
export function readRequestCode(text) {
    if (different(String(text ?? ''), REQUEST, REQUEST_LETTERS) > 1) return { error: 'several_codes' };
    const found = find(String(text ?? ''), REQUEST, REQUEST_LETTERS);
    if (!found) return { error: 'not_a_request_code' };
    return found.code ? found : { error: 'copied_wrongly' };
}

/** Whether `text` is one whole connect string, as the server writes it: it is placed in a command. */
export function isConnectString(text) {
    const found = typeof text === 'string' ? find(text, CONNECT, CONNECT_LETTERS) : null;
    return !!found && found.code === text;
}
