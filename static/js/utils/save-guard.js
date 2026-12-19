/**
 * What is saved from a panel by hand (Export, Copy, the camera, Download CSV) is made from the present state, or it is not made and the
 * panel's status strip says why (utils/present-state.js). And the one way to say there that an export or a copy failed.
 */
import { setStatusTag, nudgeStatusTag } from './panel-surface.js';
import { hasLoads } from './load-scope.js';
import { panelIdOf } from './host-binding.js';
import { saveRefusal } from './present-state.js';

/**
 * An export or copy that failed: a tag in the panel's status strip that stays until the next export succeeds, not a message that
 * vanishes in seconds.
 * @param {HTMLElement} gd - the plot
 * @param {string} text - the tag
 * @param {string} why - the sentence under it
 * @param {string} [kind] - the tag's kind
 */
export function failInStatus(gd, text, why, kind = 'export') {
    setStatusTag(gd, kind, { text, severity: 'error', title: why, pop: { text: why } });
    nudgeStatusTag(gd, kind);
}

/** The tag of a refusal below: present-notice.js takes it away once the panel shows the present state. */
export const SAVE_TAG = 'save';

/**
 * @param {HTMLElement} gd - the plot
 * @param {'exported'|'copied'|'downloaded'} verb
 * @returns {boolean} whether it is refused; the strip then says why
 */
export function refuseSave(gd, verb) {
    const why = saveRefusal(panelIdOf(gd)) || (hasLoads(gd) ? 'It is still loading. Wait until it is drawn, then save it again.' : '');
    if (why) failInStatus(gd, `Not ${verb}`, why, SAVE_TAG); else setStatusTag(gd, SAVE_TAG, null);
    return !!why;
}
