/** What the user is told of a decision on a proposal that the server did not take. */

/** Whether the server's answer never came: what was asked may or may not have been done. */
export const unanswered = (error) => !error || error.status === undefined;

/** What the user is told of an Accept or a Decline that is not taken; `not` is "Not accepted" or "Not declined". */
export function refusedWords(error, not) {
    if (unanswered(error)) return 'AnnZarro did not answer, so this decision may or may not have arrived. The proposal stays listed if it did not.';
    if (error.data && error.data.next) return error.data.next;
    if (error.code === 'not_pending') return `${not}: the proposal was ${(error.data && error.data.status) || 'closed'}.`; // enum-scan-ok: a word for the user where the server names no status
    if (error.code === 'hash_mismatch') return `${not}: the proposal no longer matches what was shown.`;
    return `${not}: that did not work. Try again.`;
}
