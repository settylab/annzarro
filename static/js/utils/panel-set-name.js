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
