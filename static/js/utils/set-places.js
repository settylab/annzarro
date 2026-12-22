/**
 * Where a panel set lives and who sees it: the words of the Load and Save dialogs, as data.
 *
 * Four places hold panel sets: the DATASET file (everyone who opens it), the SERVER (one folder for all its users; the
 * desktop app's own server is "this computer", only you), this BROWSER (the autosave history, never sent anywhere) and a FILE
 * (a download, an upload, a pasted link). Every heading, audience line, empty state, tooltip, button label and notice that
 * names a place comes from `placeTexts`, so the Load dialog, the Save dialog, the welcome list and the cards cannot say two
 * different things about the same place (design-091-panel-set-places.md).
 *
 * Pure: no DOM, no fetch. The facts come from what the page already knows: `electron_mode` (desktop), `auth/me.auth_enabled`
 * (login) and `restricted`, and `site.storage.persistent_convenience` (persistent).
 */

import { wordsFor, hw } from './host-words.js';

/**
 * @param {{desktop?: boolean, login?: boolean, restricted?: boolean, persistent?: boolean, datasetLabel?: string}} [facts]
 * @returns {Object} the texts; see the keys below
 */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function placeTexts({ desktop = false, login = false, restricted = false, persistent = true, datasetLabel = '' } = {}) {
    const w = wordsFor(desktop);
    const here = w.here;
    const who = desktop ? 'only you'
        : login ? (restricted ? 'all users of this site who can open its dataset' : 'all users of this site')
            : 'anyone who can open this site';
    const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
    const serverHeading = w.Here;
    return {
        desktop, login, restricted, persistent, datasetLabel,
        /** "this server" / "this computer" */
        here,
        /** who sees what is kept there, lower case: "all users of this site" */
        who,
        dataset: {
            key: 'dataset', icon: 'fa-database',
            heading: 'In this dataset', label: datasetLabel,
            audience: 'Everyone who opens this dataset',
            tooltip: 'Stored in the dataset file: everyone who opens this dataset sees these, on any AnnZarro.'
        },
        server: {
            key: 'server', icon: desktop ? 'fa-desktop' : 'fa-server',
            heading: serverHeading, audience: cap(who),
            tooltip: desktop ? 'Kept on this computer. Only you see these.'
                : `${w.keptOn} ${who} can load these.`
        },
        browser: {
            key: 'browser', icon: 'fa-window-maximize',
            heading: persistent ? w.browserOnly : 'In this tab only',
            audience: persistent ? 'Not shared; kept by this browser on this computer' : 'Not shared; gone when this tab closes',
            tooltip: persistent ? `Kept by this browser on this computer. ${w.neverSent}`
                : `Kept by this tab. ${w.neverSentTab}`
        },
        file: {
            key: 'file', icon: 'fa-file-arrow-up',
            heading: 'From a file or a link', audience: 'Opens here; nothing is stored until you save it',
            tooltip: 'Opens here; nothing is stored until you save it.'
        }
    };
}

/** "Yours" replaces the owner's name on the user's own sets of a server with login. */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export const YOURS = 'Yours';

/**
 * The count a section header carries: "(12)", or "(3 of 12)" while a search is active.
 * @returns {string} with the parentheses, '' when `total` is not a number
 */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function countText(total, shown = null, searching = false) {
    if (!Number.isFinite(total)) return '';
    return searching && Number.isFinite(shown) ? `(${shown} of ${total})` : `(${total})`;
}

/**
 * The line in place of the cards of an empty section.
 * @param {'dataset'|'server'|'browser'} place
 * @param {{datasetOpen?: boolean, canSaveHere?: boolean, searching?: boolean}} [state]
 * @returns {string}
 */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function emptyText(place, { datasetOpen = true, canSaveHere = false, searching = false } = {}) {
    if (searching) return 'No match here.';
    if (place === 'dataset') {
        if (!datasetOpen) return 'Open a dataset to see the panel sets stored in it.';
        return canSaveHere ? 'No panel sets are stored in this dataset. Save panel set can store one here.'
            : 'No panel sets are stored in this dataset.';
    }
    if (place === 'server') return 'No panel sets are saved here yet. Save panel set stores one here.';
    return 'No earlier session is kept in this browser.';
}

/** The one line under the search box when no section matches. */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function noMatchText(term) {
    return `No panel set matches "${term}".`;
}

// ---- Save panel set ---------------------------------------------------------------------------------------------------

/**
 * The three destinations of the Save dialog, in order, with the sentence that says who sees the set.
 * @param {Object} texts - `placeTexts(...)`
 * @param {string} [datasetName] - the open dataset's name, for the dataset sentence
 * @returns {Array<{key: string, label: string, sentence: string, primary: string}>}
 */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function saveDestinations(texts, datasetName = '') {
    const name = datasetName || 'the dataset';
    const server = texts.desktop
        ? { sentence: 'Kept on this computer. Only you see it.', primary: 'Save on this computer' }
        : {
            sentence: texts.login ? 'All users of this site can load it. Only you or an admin can change it.'
                : 'Anyone who can open this site can load, change or delete it.',
            primary: `Save on ${wordsFor(false).here}`
        };
    return [
        { key: 'server', label: texts.server.heading, ...server },
        {
            key: 'dataset', label: 'In this dataset',
            sentence: `Everyone who opens ${name} sees it, here and wherever the file goes. This writes into the dataset file.`,
            primary: 'Save in dataset'
        },
        {
            key: 'file', label: 'A file on this computer',
            sentence: 'A personal copy in your Downloads folder. Nobody else sees it unless you send it.',
            primary: 'Download file'
        }
    ];
}

/** The heading of the chip row for a destination ("A file" has none), as in "On this server:". */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function chipsHeading(texts, destination) {
    if (destination === 'server') return `${texts.server.heading}:`;
    if (destination === 'dataset') return 'In this dataset:';
    return '';
}

/** The sentence of the disabled "In this dataset" row, by why it cannot be used; null for a reason that leaves it usable. */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function datasetRowReason(reason, message = '') {
    if (!reason || reason === 'in_use') return null;           // selectable: the lock line and the disabled button say the rest
    if (reason === 'policy_off') return `Saving into datasets is turned off${hw.offSuffix}.`;
    if (reason === 'style_only') return 'No panels are open, so there is nothing to store in the dataset.';
    return message || 'This dataset cannot be saved into.';
}

/** The line at the foot of the Save dialog about the autosave; '' when autosave is off. */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function autosaveLine(autosaveOn) {
    return autosaveOn ? 'Your current view is also kept automatically in this browser (Last session).' : '';
}

/**
 * The notice after a save or a download, naming place and audience once.
 * @param {'server'|'dataset'|'file'} destination
 * @param {string} name - the set's name (the file name for 'file')
 * @param {Object} texts
 * @param {string} [datasetName]
 */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function savedNoticeFor(destination, name, texts, datasetName = '') {
    if (destination === 'dataset') return `Saved "${name}" in ${datasetName || 'the dataset'}. Everyone who opens the dataset sees it.`;
    if (destination === 'file') return `Downloaded "${name}". It is a personal copy.`;
    return texts.desktop ? `Saved "${name}" on this computer. Only you see it.`
        : `Saved "${name}" on ${wordsFor(false).here}. ${texts.login ? 'All users of this site can load it.' : 'Anyone who can open this site can load it.'}`;
}

// ---- cards ---------------------------------------------------------------------------------------------------------------

/** Tooltips and labels of the card actions that store or remove something, by mode (design section 9). */
// export-unused-ok: consumed by the Load and Save dialogs and the cards (P2 to P4)
export function cardTexts(texts) {
    const upper = texts.who.charAt(0).toUpperCase() + texts.who.slice(1);
    return {
        copyLabel: `Copy to ${texts.here}`,
        copyTooltip: texts.desktop
            ? 'Copy to this computer: save a copy here. The set in the dataset stays.'
            : `Copy to ${wordsFor(false).here}: save a copy here, where ${texts.who} can load it. The set in the dataset stays.`,
        downloadTooltip: 'Download: a personal copy as a file.',
        deleteServer: texts.desktop ? 'Delete from this computer.' : `Delete from ${wordsFor(false).here}, for ${texts.who}.`,
        deleteDataset: 'Delete from the dataset file, for everyone who opens it.',
        forget: 'Forget: remove it from this browser.',
        saveUpload: texts.desktop ? 'Save on this computer: keep it here.'
            : `Save on ${wordsFor(false).here}: keep it here, where ${texts.who} can load it.`,
        /** the line on an uploaded or pasted card */
        notStored: texts.desktop
            ? 'Not stored yet. Load opens it; Save on this computer keeps it.'
            : `Not stored yet. Load opens it; Save on ${wordsFor(false).here} keeps it for ${texts.who}.`,
        upper
    };
}
