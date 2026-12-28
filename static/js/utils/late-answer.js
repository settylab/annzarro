/**
 * What the page says of a request of the user's that has no answer for a while: at first nothing, then one sentence, until the answer comes.
 * Whether it came about is not known once it was sent; before that it is known that it did not.
 */

const LATE_MS = 2000;       // chosen: an answer takes some tenths of a second as a rule

/** The sentence for a request that was sent; `what` is what would then be so ("this panel set is saved"). */
export const notKnown = (what) => `AnnZarro has not answered, so it is not known whether ${what}.`;

/** The same once it is over without a word of AnnZarro's: the request may have been carried out all the same. */
export const neverKnown = (what) => `${notKnown(what)} The list of saved panel sets shows it.`;

/** Whether nobody has said what became of a request: no answer (`status` 0 or none), or one of a proxy before AnnZarro, whose own refusals say why (`said`). */
export const unanswered = (status, said) => !status || (status >= 500 && !said);

/** `answer`, of a request that was sent; where none comes the error says so (`unanswered`). */
export async function answerOf(answer) {
    try {
        return await answer;
    } catch (error) {
        throw Object.assign(error, { unanswered: true });
    }
}

/** The notice of a save whose dialog was closed first. */
export const closedFirst = (name) => ['Panel set not saved', `"${name}": the dialog was closed before it was sent.`, 'warning', 0];

/** `work`, as it ends; `tell` is called once when it has not ended after a while. */
export async function tellLate(work, tell) {
    const timer = setTimeout(tell, LATE_MS);
    try {
        return await work;
    } finally {
        clearTimeout(timer);
    }
}
