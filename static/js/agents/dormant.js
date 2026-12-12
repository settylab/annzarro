/**
 * How many parts of the user's kept filter (utils/subset-carry.js) the open dataset lacks: the one number about the filter the page tells an
 * agent (`dormant` in `PUT view`). The parts themselves (their columns and values) never leave the page. A count that cannot be made throws,
 * so nothing is uploaded rather than a wrong zero.
 */
import { DataManager } from '../data-manager.js';
import { findDormant } from '../subset-levels.js';
import { loadSubsetIntent } from '../utils/subset-carry.js';
import { userKey } from '../utils/dataset-recents.js';

/**
 * @param {object} env
 * @param {() => Promise<object|null>} env.me - `auth/me`
 * @param {() => ({path: string}|undefined)} env.openDataset
 */
export function createDormantCounter({ me, openDataset, storage = globalThis.sessionStorage, origin = globalThis.location.origin }) {
    let user = null;                  // who is signed in does not change under a page: asked once, not at every poll
    return async function countDormant() {
        if (user === null) {
            const who = await me();
            if (!who) throw new Error('auth/me gave no answer');       // not guessed as `local`: nothing is uploaded
            user = userKey(who);
        }
        const intent = loadSubsetIntent(storage, origin, user);
        if (!intent.where || !intent.where.length) return 0;
        const open = openDataset();
        if (!open) throw new Error('no dataset is open');
        const structure = await DataManager.getDatasetStructure(open.path);
        const info = (structure.obs && structure.obs.columns_info) || {};
        const columns = ((structure.obs && structure.obs.columns) || []).filter((name) => name !== '_index')
            .map((name) => ({ name, type: (info[name] && info[name].type) || '', nCategories: info[name] && typeof info[name].n_categories === 'number' ? info[name].n_categories : null }));
        return (await findDormant(intent.where, columns)).length;
    };
}
