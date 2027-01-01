/**
 * What a panel set may be called, as far as the dialog says before it saves.
 *
 * The server stores a set under a name cleaned to letters, digits, "_", "-" and spaces
 * (annzarro/server/session_store.py sanitize_name), and the dialog rewrites spaces and other
 * characters the same way. Markup characters are refused outright, not cleaned away: a name
 * that was meant as `a<b` or `x=1` would silently become `ab` or `x1`, and a set listed under
 * one name and stored under another cannot be loaded by the name it is listed under.
 * Pure, so it runs under `node --test`.
 */

const REFUSED = ['<', '>', '='];

/**
 * @param {*} name - what was typed
 * @returns {string} what to tell the person, or '' when the name is fine
 */
export function refusedNameText(name) {
    const text = String(name ?? '');
    const found = REFUSED.filter(c => text.includes(c));
    if (!found.length) return '';
    return `A panel set name cannot contain ${REFUSED.map(c => `"${c}"`).join(', ')}. ` +
        `Remove ${found.map(c => `"${c}"`).join(' and ')} and save again.`;
}

/**
 * Whether a listed entry is an autosave: a last session kept in this browser, or the autosave itself. Those are
 * loaded from the Load dialog and never written over by Save (the browser rewrites them on its own).
 * @param {Object} session - an entry of SessionManager.listSessions
 * @returns {boolean}
 */
function isAutosaved(session) {
    return !!session && (session.isLastSession === true || session.isAutosave === true);
}

/**
 * The listed sets a Save may overwrite: the saved sets, never an autosave, and only those this user may change.
 * @param {Object[]} sessions - SessionManager.listSessions()
 * @returns {Object[]}
 */
export function overwriteTargets(sessions) {
    return (sessions || []).filter(s => !isAutosaved(s) && s.can_modify !== false);
}

/**
 * What a dialog asks when the server found a set of that name; saving with `taken.version` replaces that very set.
 * @param {{name: string, owner?: string|null}} taken - from the server's refusal
 * @param {string} [me] - the signed-in user, '' without login
 * @returns {string}
 */
export function overwriteQuestion(taken, me = '') {
    const whose = taken.owner && taken.owner !== me ? ` and belongs to ${taken.owner}` : '';
    return `A panel set named "${taken.name}" already exists${whose}. Overwrite replaces it`;
}
