/**
 * Small pure helpers for text that is not ours, and the text of "Other ways to connect": what the user pastes to a program that speaks MCP itself
 * and has no `annzarro` command (contract 0.10.0, 6.5). It is given on a hosted https site only, where that program checks the site's certificate.
 *
 * Every value placed in the text is checked or cleaned: the code and the address must have their exact form (a value that does not is refused,
 * never repaired); text from the data (the dataset name) or from the administrator (the site note) is cleaned to one short line.
 */

import { commands, limits } from './contract.js';

const CODE_SHAPE = /^[A-Z2-9]{4}(?:-[A-Z2-9]{4}){3}$/;
const ADDRESS_SHAPE = /^https:\/\/[A-Za-z0-9.\-:[\]]+(?:\/[A-Za-z0-9._~-]+)*$/;

/** A lifetime of the contract, in words ("10 minutes"). */
export const minutes = (seconds) => {
    const whole = Math.floor(seconds / 60);     // the contract's lifetimes are whole minutes; one that is not never prints as "1.5 minutes"
    return `${whole} minute${whole === 1 ? '' : 's'}`;
};

/** One short line of text that is not ours: control characters out, runs of space folded, cut to `max`. */
export function oneLine(text, max = 100) {
    const clean = String(text ?? '').replace(/[\p{C}\u2028\u2029]/gu, ' ').replace(/\s+/g, ' ').trim();       // every control, format (bidi, zero-width, tag, soft hyphen) and unassigned character, as the server's label does
    return clean.length > max ? `${clean.slice(0, max - 1)}\u2026` : clean;
}

/** Text that is not ours, kept as lines (a reason, a description): control and direction characters out, at most `max` characters. */
export function cleanBlock(text, max = 300) { // contract-value-ok: a character count for text the agent sends, not limits.unlockKeyS seconds
    const clean = String(text ?? '').replace(/(?!\n)[\p{C}\u2028\u2029]/gu, ' ').trim();
    return clean.length > max ? `${clean.slice(0, max - 1)}\u2026` : clean;
}

/** Whether a host name is this computer's own address (loopback). */
export function isLoopbackHost(hostname) {
    const h = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
    return h === 'localhost' || h.endsWith('.localhost') || h === '::1' || /^127(?:\.\d{1,3}){3}$/.test(h);
}

/** Whether a host looks private: RFC 1918, link-local, a name without a dot, `.local`, `.internal` (a heuristic, as the design says). */
function isPrivateHost(hostname) {
    const h = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
    if (isLoopbackHost(h)) return false;
    const v4 = /^(\d{1,3})\.(\d{1,3})\.\d{1,3}\.\d{1,3}$/.exec(h);
    if (v4) {
        const [a, b] = [Number(v4[1]), Number(v4[2])];
        return a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 169 && b === 254); // contract-value-ok: the first octet of the 10.0.0.0/8 private range
    }
    if (h.includes(':')) return /^f[cd]/.test(h) || h.startsWith('fe80');
    return !h.includes('.') || h.endsWith('.local') || h.endsWith('.internal');
}

/**
 * The program's path as one word of a shell command: as it stands when it needs no quoting, else quoted for the platform's shell
 * (single quotes). On Windows always in double quotes, the one form cmd and Git Bash both take; PowerShell needs `& ` before it. A path that cannot be quoted safely, or none, is the plain command name.
 */
export function shellWord(path, platform) {
    const plain = 'annzarro';
    if (typeof path !== 'string' || !path || path.length > 1000 || /[\p{C}\u2028\u2029`]/u.test(path)) return plain;
    if (platform === 'win32') return /["%$!^&|<>]/.test(path) ? plain : `"${path}"`;
    return /^[A-Za-z0-9_/.-]+$/.test(path) ? path : `'${path.replace(/'/g, "'\\''")}'`;
}

function checked(value, shape, what) {
    if (typeof value !== 'string' || !shape.test(value)) throw new Error(`Connect text: ${what} has an unexpected form`);
    return value;
}

/**
 * @param {{facts: object, dataset: string, code: string, docsUrl: string}} p - `facts`: `facts.js`; `dataset`: the open dataset's name, which is data
 * @returns {string}
 */
export function composePrompt({ facts, dataset, code, docsUrl }) {
    const url = checked(facts.publicUrl || facts.browserAddress, ADDRESS_SHAPE, 'the address');
    return [
        `Connect to my AnnZarro to help me with \u201c${oneLine(dataset || 'my data', 100)}\u201d.`,
        '',
        `Add ${url}${commands.mcp} as an MCP server and call its tool ${commands.pairTool} with the code. Your MCP client must verify the server's certificate; never turn that off.`,
        `One-time pairing code: ${checked(code, CODE_SHAPE, 'the pairing code')} (valid ${minutes(limits.pairingCodeS)}, works once)`,
        ...(isPrivateHost(facts.browserHostname) ? ['This address is on a private network; you must be on it.'] : []),
        ...(facts.reachNote ? ['', `Note from this site: ${oneLine(facts.reachNote, 300)}`] : []), // contract-value-ok: a character count for text the agent sends, not limits.unlockKeyS seconds
        'I will be asked in AnnZarro to allow you. If something fails, tell me what it said; do not work around it.',
        `Read ${checked(docsUrl, /^https:\/\/[A-Za-z0-9./_-]+$/, 'the docs address')} first.`,
    ].join('\n');
}
