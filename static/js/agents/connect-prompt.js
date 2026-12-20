/**
 * The Connect text: what the user pastes to their agent (design amendment 2, "The prompt", with amendment 4's `--local` rows).
 *
 * A pure module: facts the page and the server know go in, at most two questions are asked of the user, and one text comes out.
 * Nothing here reads the page or the network, so `node --test` runs every case of the design's table.
 *
 * Safety of the text. The text is read by an agent and parts of it go into a shell command, so every value is checked or cleaned
 * before it is placed: the code, the instance, the fingerprint and the prefix must have their exact shape (a value that does not is
 * refused, never repaired); the proxy the user types is held to a short alphabet and refuses credentials; text from the data
 * (the dataset name) or from the administrator (the site note) is cleaned to one short line.
 */

import { commands, limits, pattern } from './contract.js';

const ANSWER_WHERE = Object.freeze({
    here: 'here',
    sameUser: 'server_same_user',
    otherUser: 'server_other_user',
    elsewhere: 'elsewhere',
});
export const ANSWER_REACH = Object.freeze({ yes: 'yes', proxy: 'proxy', unsure: 'unsure' });

const CODE_SHAPE = /^[A-Z2-9]{4}(?:-[A-Z2-9]{4}){3}$/;
export const INSTANCE_SHAPE = pattern('instance'); // export-unused-ok: held to the contract by agents-contract-connect.test.mjs
export const PIN_SHAPE = pattern('sha256'); // export-unused-ok: held to the contract by agents-contract-connect.test.mjs

/** A lifetime of the contract, in words ("10 minutes"). */
export const minutes = (seconds) => {
    const whole = Math.floor(seconds / 60);     // the contract's lifetimes are whole minutes; one that is not never prints as "1.5 minutes"
    return `${whole} minute${whole === 1 ? '' : 's'}`;
};
const LOCAL_COMMAND = `${commands.connect} --local`;
const PREFIX_SHAPE = /^(?:\/[A-Za-z0-9._~-]+)*$/;
const MACHINE_SHAPE = /^[A-Za-z0-9._-]{1,100}$/;
const PROXY_SHAPE = /^(socks5h?|socks4a?|https?):\/\/(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9._-]+)(:[0-9]{1,5})?$/;

const PROXY_CREDENTIALS_MESSAGE = 'Give your agent proxy credentials separately.';
const PROXY_SHAPE_MESSAGE = 'Use the form socks5h://127.0.0.1:1080 (scheme, address and port, nothing else).';
/** Without sign-in only: with sign-in AnnZarro takes pairing over plain HTTP, as it takes the sign-in itself (operator, 2026-12-13). */
const refusedPlainHttp = (facts) => !!(facts.plainHttpBeyondLoopback && !facts.login);

const PLAIN_HTTP_SENTENCE = (address) => `This AnnZarro is reached over plain HTTP at ${address}. An agent's token would cross the network `
    + 'unprotected, so agents cannot connect this way. Run the agent on the computer AnnZarro runs on (`' + LOCAL_COMMAND + '`, '
    + 'with this page opened through an SSH tunnel), or ask for HTTPS.';

/** A network address AnnZarro would refuse agents under (the name is not one it accepts and no address for agents is set): no code, no prompt (contract 3c). */
const HOST_UNKNOWN_SENTENCE = (host) => `Agents cannot connect to this AnnZarro under the name ${host}. An administrator has to set "Address agents should use" first.`;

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
 * (single quotes; double quotes on Windows). A path that cannot be quoted safely, or none, is the plain command name.
 */
export function shellWord(path, platform) {
    const plain = 'annzarro';
    if (typeof path !== 'string' || !path || path.length > 1000 || /[\p{C}\u2028\u2029`]/u.test(path)) return plain;
    if (platform === 'win32') {
        if (/^[A-Za-z0-9_\\/.:-]+$/.test(path)) return path;
        return /["%$!^&|<>]/.test(path) ? plain : `"${path}"`;
    }
    return /^[A-Za-z0-9_/.-]+$/.test(path) ? path : `'${path.replace(/'/g, "'\\''")}'`;
}

/**
 * The proxy the user typed, checked. Credentials are refused with the design's sentence; anything outside the plain
 * `scheme://address:port` form is refused too, because the value is placed in a shell command.
 * @returns {{ok: true, value: string} | {ok: false, message: string}} an empty field is ok with value ''
 */
export function validateProxy(input) {
    const text = String(input ?? '').trim();
    if (!text) return { ok: true, value: '' };
    if (/@/.test(text) || /^[a-z0-9+.-]+:\/\/[^/]*:[^/]*@/i.test(text)) return { ok: false, message: PROXY_CREDENTIALS_MESSAGE };
    const found = PROXY_SHAPE.exec(text);
    if (!found) return { ok: false, message: PROXY_SHAPE_MESSAGE };
    if (found[3] && Number(found[3].slice(1)) > 65535) return { ok: false, message: PROXY_SHAPE_MESSAGE }; // contract-value-ok: the third capture group of the proxy pattern (the port), not limits.undosMax
    return { ok: true, value: text };
}

/**
 * Which question the Connect section asks before the code is made, or none (amendment 2 "The two questions"; nothing in the app).
 * @param {object} facts
 * @returns {'where'|'reach'|null}
 */
export function questionFor(facts) {
    if (facts.desktop) return null;
    if (refusedPlainHttp(facts) || facts.hostUnknown) return null;
    return facts.loopbackBrowser ? 'where' : 'reach';
}

/** The choices of the "where" question, as [answer, label]. "As me" means `--local` where there is a run file to prove it with. */
export function whereChoices(facts) {
    return [
        [facts.localConnect ? ANSWER_WHERE.sameUser : ANSWER_WHERE.here, 'On this computer, as me'],
        [ANSWER_WHERE.otherUser, 'On this computer, as another user'],
        [ANSWER_WHERE.elsewhere, 'On another computer or in the cloud'],
    ];
}

/** An answer (perhaps kept from an earlier visit) as the choice that stands for it now. */
export function whereAnswer(facts, where) {
    return where === ANSWER_WHERE.here || where === ANSWER_WHERE.sameUser ? whereChoices(facts)[0][0] : where;
}

/** Whether `answers` settle the question `facts` raise (a proxy answer without a valid proxy field still counts: the text then says "ask me"). */
export function isAnswered(facts, answers) {
    const q = questionFor(facts);
    if (q === 'where') {
        const where = answers && answers.where;
        // `--local` needs the run file: a server that does not offer it cannot be answered "same account"
        return Object.values(ANSWER_WHERE).includes(where) && !(where === ANSWER_WHERE.sameUser && !facts.localConnect);
    }
    if (q === 'reach') return Object.values(ANSWER_REACH).includes(answers && answers.reach);
    return true;
}

/** The case the facts and answers fall in: a key of the design's table, or 'needs_answer'. */
function caseOf(facts, answers = {}) {
    if (facts.desktop) return 'desktop';
    if (refusedPlainHttp(facts)) return 'plain_http';
    if (facts.hostUnknown) return 'host_unknown';
    if (!isAnswered(facts, answers)) return 'needs_answer';
    if (facts.loopbackBrowser) {
        return { here: 'loopback_here', server_same_user: 'loopback_server_same_user', server_other_user: 'loopback_server_other_user', elsewhere: 'loopback_elsewhere' }[answers.where];
    }
    return { yes: 'network_reach', proxy: 'network_proxy', unsure: 'network_unsure' }[answers.reach];
}

function checked(value, shape, what) {
    if (typeof value !== 'string' || !shape.test(value)) throw new Error(`Connect text: ${what} has an unexpected form`);
    return value;
}

/** The port the server listens on, as the commands place it: a whole port number, or the text is refused (never `127.0.0.1:0`). */
function serverPortOf(facts) {
    if (!Number.isInteger(facts.serverPort) || facts.serverPort < 1 || facts.serverPort > 65535) throw new Error('Connect text: the port has an unexpected form');
    return facts.serverPort;
}

/**
 * The scheme of the address the server itself answers on, as the loopback rows write it (contract 3e item 1). The scheme comes from the server's
 * `reach.https`, never from the browser's own address; a server that terminates TLS needs the pinned fingerprint, because no certificate
 * names 127.0.0.1, so `https` without a well-formed one is refused like any other malformed value.
 */
function serverSchemeOf(facts) {
    if (facts.https !== true) return 'http'; // enum-scan-ok: the scheme of an address, not the way of an agent
    checked(facts.certSha256, PIN_SHAPE, 'the certificate fingerprint');
    return 'https'; // enum-scan-ok: the scheme of an address, not the way of an agent
}

const tunnelHint = (facts) => !!(facts.inJob || (facts.browserPort && facts.serverPort && String(facts.browserPort) !== String(facts.serverPort)));

/** Mirrors `annzarro/agent/bridge/mcp_stdio.py PROVE_ON_LOOPBACK` (Q8): false while a code cannot be sent to plain loopback. */
// export-unused-ok: the Node tests hold the rule's current value
export const PROVE_ON_LOOPBACK = false;

/**
 * The notice of a plain-loopback case while no code goes there: what works instead, for the user (nothing to give the agent).
 * `--local` is named only where there is a run file for it.
 */
function loopbackNoCode(which, facts, machine, note) {
    const local = facts.localConnect;
    const https = 'Reach AnnZarro over HTTPS.';
    const body = {
        loopback_here: local
            ? 'An agent on this computer cannot use the tunnel yet. Run the agent on the machine where AnnZarro runs (`' + LOCAL_COMMAND + '`), or reach AnnZarro over HTTPS.'
            : `An agent cannot connect over this address yet. ${https}`,
        loopback_server_other_user: local
            ? 'An agent under another account cannot connect over this address yet. Run it under your account, or reach AnnZarro over HTTPS. Under your account, choose “On this computer, as me”.'
            : `An agent under another account cannot connect over this address yet. ${https}`,
        loopback_elsewhere: `An agent on another computer cannot connect over this address yet${machine ? `: AnnZarro runs on ${machine}` : ''}. `
            + (local ? `Run the agent ${machine ? 'there' : 'on the computer where AnnZarro runs'} (\`${LOCAL_COMMAND}\`), or reach AnnZarro over HTTPS.` : https),
    }[which];
    return note ? `${body}\n\nNote from this site: ${note}` : body;
}

/**
 * @param {object} p
 * @param {object} p.facts - desktop (with cli and platform: the program the app ships), loopbackBrowser, plainHttpBeyondLoopback, browserAddress (origin + prefix), browserHostname,
 *   browserPort, serverPort, prefix, instance (32 hex), certSha256|null, machine|null, inJob, publicUrl|null, reachNote|null
 * @param {object} p.answers - {where?, reach?, proxy?}
 * @param {string} p.dataset - the open dataset's name (data: cleaned here)
 * @param {string} [p.code] - the pairing code; not needed where the case makes none
 * @param {string} p.docsUrl
 * @param {boolean} [p.proveOnLoopback] - the bridge's rule (Q8): false makes no code for the plain-loopback cases (default: `PROVE_ON_LOOPBACK`)
 * @returns {{kind: 'prompt', text: string, case: string, needsCode: boolean} | {kind: 'refused', text: string, case: string, needsCode: false}
 *   | {kind: 'needs_answer', case: string, needsCode: false}}
 */
export function composePrompt({ facts, answers = {}, dataset, code, docsUrl, proveOnLoopback = PROVE_ON_LOOPBACK }) {
    const which = caseOf(facts, answers);
    if (which === 'needs_answer') return { kind: 'needs_answer', case: which, needsCode: false };
    if (which === 'host_unknown') return { kind: 'refused', case: which, needsCode: false, text: HOST_UNKNOWN_SENTENCE(oneLine(facts.browserHostname || 'this address', 100)) };
    if (which === 'plain_http') return { kind: 'refused', case: which, needsCode: false, text: PLAIN_HTTP_SENTENCE(oneLine(facts.browserHostname || 'this address', 100)) };

    const name = oneLine(dataset || 'my data', 100);
    const intro = `Connect to my AnnZarro to help me with “${name}”.`;
    const machine = facts.machine && MACHINE_SHAPE.test(facts.machine) ? facts.machine : null;
    const note = facts.reachNote ? oneLine(facts.reachNote, 300) : ''; // contract-value-ok: a character count for text the agent sends, not limits.unlockKeyS seconds
    const closing = [
        'I will be asked in AnnZarro to allow you. If the check fails, tell me what it said; do not work around it.',
        `Read ${checked(docsUrl, /^https:\/\/[A-Za-z0-9./_-]+$/, 'the docs address')} first.`,
    ];
    const tail = [...(note ? ['', `Note from this site: ${note}`] : []), ...closing];

    // while no code goes to plain loopback, a browser on AnnZarro's own computer with no tunnel between: the agent runs there too, so `--local` is the way
    if (which === 'loopback_server_same_user' || (!proveOnLoopback && which === 'loopback_here' && !tunnelHint(facts) && facts.localConnect)) {
        return { kind: 'prompt', case: which, needsCode: false, text: [
            intro, '',
            `Run \`${LOCAL_COMMAND} --instance ${checked(facts.instance, INSTANCE_SHAPE, 'the instance id')} --name <you>\` on ${machine || 'the computer where AnnZarro runs'}. It needs no code: it proves that you run under my account.`,
            ...closing,
        ].join('\n') };
    }

    // While the bridge proves no server on plain loopback (Q8 (b)), a loopback case whose address would be plain HTTP makes no code and
    // prints no command it would refuse (M2-CONTRACT 3h item 8, 3k item 2). Over HTTPS the certificate proves the server: a code case.
    // The flag is the bridge's `mcp_stdio.PROVE_ON_LOOPBACK`.
    const overTls = which === 'loopback_here' ? /^https:/i.test(facts.browserAddress || '') : facts.https === true;
    if (!proveOnLoopback && !overTls && (which === 'loopback_here' || which === 'loopback_server_other_user' || which === 'loopback_elsewhere')) {
        return { kind: 'refused', case: which, needsCode: false, text: loopbackNoCode(which, facts, machine, note) };
    }

    // the desktop app: `--local`'s row with the app's words; no address (it changes at each start) and no code (M3-CONTRACT 10.4)
    if (which === 'desktop') {
        return { kind: 'prompt', case: which, needsCode: false, text: [
            intro, '',
            `Run \`${shellWord(facts.cli, facts.platform)} agent connect --app --instance ${checked(facts.instance, INSTANCE_SHAPE, 'the instance id')} --name <you>\` on this computer. It needs no code: it proves that you run under my account.`,
            ...tail,
        ].join('\n') };
    }

    const codeText = checked(code, CODE_SHAPE, 'the pairing code');
    const instance = checked(facts.instance, INSTANCE_SHAPE, 'the instance id');
    const prefix = checked(facts.prefix || '', PREFIX_SHAPE, 'the path prefix');
    const pin = facts.certSha256 ? checked(facts.certSha256, PIN_SHAPE, 'the certificate fingerprint') : null;
    const browserUrl = checked(facts.browserAddress, /^https?:\/\/[A-Za-z0-9.\-:[\]]+(?:\/[A-Za-z0-9._~-]+)*$/, 'the browser address');

    let url = browserUrl;
    let paragraph;
    let proxyFlag = '';
    const typed = validateProxy(answers.proxy);
    switch (which) {
    case 'loopback_here':
        paragraph = tunnelHint(facts)
            ? 'This address is local to my computer, where you run too. It is an SSH tunnel that I keep open; if it closes, the connection ends until I reopen it.'
            : 'This address is local to my computer, where you run too.';
        break;
    case 'loopback_server_other_user':
        url = `${serverSchemeOf(facts)}://127.0.0.1:${serverPortOf(facts)}${prefix}`;
        paragraph = `You run on the machine where AnnZarro runs${machine ? ` (${machine})` : ''}, under another account than mine. Use its own address there, not the one in my browser.`;
        break;
    case 'loopback_elsewhere': {
        const scheme = serverSchemeOf(facts);
        paragraph = `This address works only on my computer; AnnZarro runs on ${machine || 'another machine'}. You need a tunnel of your own, for example `
            + `\`ssh -N -L <port>:127.0.0.1:${serverPortOf(facts)} <user>@${machine || '<machine>'}\` with a free port of yours as \`<port>\`, then use \`${scheme}://127.0.0.1:<port>${prefix}\`. `
            + 'If you are a cloud service and cannot open a tunnel, say so: you can instead write a panel set file for me to open.';
        break;
    }
    case 'network_reach':
    case 'network_proxy':
    case 'network_unsure':
        if (facts.publicUrl) url = checked(facts.publicUrl, /^https?:\/\/[A-Za-z0-9.\-:[\]]+(?:\/[A-Za-z0-9._~-]+)*$/, 'the public address');
        if (which === 'network_reach') {
            paragraph = isPrivateHost(facts.browserHostname) ? 'This address is on a private network; you must be on it.' : '';
        } else if (which === 'network_proxy') {
            if (typed.ok && typed.value) {
                proxyFlag = ` --proxy ${typed.value}`;
                paragraph = `I reach this through a proxy. Use ${typed.value}`;
            } else {
                paragraph = 'I reach this through a proxy. Ask me for the proxy address.';
            }
        } else {
            paragraph = 'I do not know whether you can reach this address. Run the check first.';
        }
        break;
    default:
        throw new Error(`Connect text: no case ${which}`);
    }

    // a certificate fingerprint belongs to an https address: the bridge refuses it with http:// (sign-in over plain HTTP from the network)
    const shownPin = which.startsWith('network_') && url.startsWith('http://') ? null : pin;
    const certFlag = shownPin ? ` --cert-sha256 ${shownPin}` : '';
    const connect = `${commands.connect} ${url} --instance ${instance}`;
    const lines = [
        intro, '',
        `Address: ${url}`,
        `Instance: ${instance}`,
        `One-time pairing code: ${codeText} (valid ${minutes(limits.pairingCodeS)}, works once)`,
        ...(shownPin ? [`Certificate SHA-256: ${shownPin}`] : []),
        ...(paragraph ? ['', paragraph] : []),
        '',
        'To connect:',
        `1. Run \`${connect} --code-file${proxyFlag}${certFlag}\`. It makes a private file and prints its path.`,
        '2. Write the pairing code into that file with your file-writing tool. Never put the code into a shell command: other users of your computer can read command lines.',
        '3. Run the same command again.',
        '',
        // printf is a builtin of the shell, but a shell started with the whole line shows it: the fallback says so. CODE_SHAPE has nothing a shell reads
        `If you have no file-writing tool: \`printf '%s\\n' ${codeText} | ${connect} --code-stdin${proxyFlag}${certFlag}\`. Other users of your computer can then read the code while the command runs.`,
        `Check first, if in doubt:  ${commands.check} ${url} --instance ${instance}${proxyFlag}${certFlag}`,
        // A client that is not the bridge proves the server by its certificate, with the computer's own authorities: no plain HTTP,
        // no loopback address (no certificate names it), no pinned fingerprint (it cannot compare one)
        ...(url.startsWith('https://') && !pin && !isLoopbackHost(/^https:\/\/(\[[^\]]*\]|[^/:]*)/.exec(url)[1])
            ? [`Without the annzarro package: add ${url}${commands.mcp} as an MCP server and call its tool ${commands.pairTool} with the code. Your MCP client must verify the server's certificate; never turn that off.`] : []),
        ...tail,
    ];
    if (which === 'network_unsure') {
        // "the text leads with the check": the check line comes before the connect steps
        const [check] = lines.splice(lines.findIndex((l) => l.startsWith('Check first')), 1);
        const at = lines.indexOf('To connect:');
        lines.splice(at, 1, check.replace('Check first, if in doubt:  ', 'Check first:  '), 'Then connect:');
    }
    return { kind: 'prompt', case: which, needsCode: true, text: lines.join('\n') };
}
