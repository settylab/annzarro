/**
 * The "open for writing" mark of an .h5ad file, as the desktop app says it (design 2.7, "Clear stale flag…"): the sentences, and what
 * a file in each lock state is shown. Pure (no DOM, no fetch), so the Node suite tests what the page says.
 *
 * Server: core/h5ad_write_flag.py and `/api/v1/dataset/write-flag` (the desktop app's own server only).
 */

const COMMAND_SENTENCE = / If that program crashed, the mark is stale: run `[^`]*`\.?$/;

/** The server's sentence for a flagged file without its command sentence (the desktop app has the action instead). */
export function staleNoticeText(serverMessage) {
    const text = String(serverMessage || '');
    return COMMAND_SENTENCE.test(text) ? text.replace(COMMAND_SENTENCE, ' If that program crashed, the mark is stale.') : text;
}

/** "Open in: ..." names, as one phrase: "python3.12 (4211), RStudio (5120)"; '' for none. */
function holdersText(holders) {
    return Array.isArray(holders) && holders.length ? holders.map(h => `${h.name} (${h.pid})`).join(', ') : '';
}

/**
 * What the notice of a flagged file shows next to its sentence, from the file's state (`GET write-flag`).
 * @returns {{kind: 'clear'|'in_use'|'undetectable'|'damaged'|'none', text: string}}
 *   `clear`: the button "Clear stale flag…"; the others say why there is none.
 */
export function flagOffer(state) {
    if (!state || !state.flagged) return { kind: 'none', text: '' };
    if (state.checksum_ok === false) return { kind: 'damaged', text: "The file's header is damaged, so AnnZarro will not change it." };
    if (state.lock === 'in_use') {
        const who = holdersText(state.holders);
        return { kind: 'in_use', text: who ? `A program has this file open: ${who}. Wait for it to finish, or close it.` : 'A program has this file open.' };
    }
    if (state.lock === 'undetectable') {
        return { kind: 'undetectable', text: 'On this storage AnnZarro cannot tell whether a program is still writing this file, so it will not clear the mark here.' };
    }
    if (state.lock === 'free') return { kind: 'clear', text: '' };
    return { kind: 'none', text: '' };
}

/** The confirmation's text (final wording), for a file called `name`. */
export function confirmLines(name) {
    return {
        title: 'Clear the "open for writing" mark?',
        intro: `${name} is marked as open for writing. A program sets this mark while it writes the file and removes it when it finishes. ` +
               'No program has the file open now, so the program that set it most likely crashed. While the mark is there, the file cannot be opened.',
        before: 'Before you clear it:',
        risks: [
            'A program may still be writing the file where this computer cannot see it, for example on another computer that uses the same network drive. ' +
            'Clearing the mark then opens a file that is still changing.',
            'Clearing removes the mark only. Anything the crashed program had not finished writing is still missing, so the file may open and show older or ' +
            'incomplete content, or may still fail to open.'
        ],
        keeps: 'AnnZarro changes 5 bytes in the file\'s header and keeps the old ones, so you can undo this.',
        yes: 'Clear the mark',
        no: 'Cancel'
    };
}

/** The notice after a clear: `{title, message, type}`. */
export function clearedNotice(name, reads, error) {
    return reads
        ? { title: 'Mark cleared', message: `The mark was cleared and ${name} opens again.`, type: 'info' }
        : { title: 'Mark cleared', message: `The mark was cleared, but the file still cannot be read: ${error || 'unknown error'}.`, type: 'error' };
}

/** The notice after an undo. */
export function restoredNotice(name) {
    return { title: 'Mark put back', message: `${name} is marked as open for writing again.`, type: 'info' };
}

/** What a refusal of the clear or the undo says (the server's own sentence, with the holders where they are known). */
export function refusalText(reply) {
    if (!reply) return 'The mark could not be changed.';
    if (reply.reason === 'in_use') {
        const who = holdersText(reply.body && reply.body.holders);
        return who ? `A program has this file open: ${who}. Wait for it to finish, or close it.` : 'A program has this file open.';
    }
    return reply.message || 'The mark could not be changed.';
}
