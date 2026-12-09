/**
 * What a panel set's Load buttons do, as data (no DOM, no fetch), so the Node
 * suite tests the rules the Load dialog and the welcome list both draw.
 *
 * One primary button, "Load", restores the set exactly as a share link would:
 * it switches to the set's dataset and opens every panel that was open when
 * the set was saved, in its layout. Two small icon buttons are its ablations:
 * `current` (keep the open dataset, open the panels there) and `add` (keep
 * dataset and open panels, only add the set's panels to the closed list).
 *
 * When the set's dataset is not on this server, "switch dataset" has nothing
 * to switch to: the primary becomes "Load on the current dataset" (or, with
 * no dataset open, "Choose dataset..."), and a `choose` icon loads the set
 * onto any store the user picks.
 */

export const MODES = ['full', 'current', 'add', 'choose'];

/** The icons (Font Awesome) each mode wears, here so the help popover shows the same. */
export const MODE_ICONS = {
    full: 'fa-arrow-right-to-bracket',
    current: 'fa-thumbtack',
    add: 'fa-folder-plus',
    choose: 'fa-database',
    copy: 'fa-copy',
    download: 'fa-download'
};

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

const KIND_NAMES = { cell: 'cell plots', gene: 'gene plots' };
const kindList = (style) => (style && style.kinds || []).map(k => KIND_NAMES[k] || k).join(' and ');

/** What a set that is only a style says on its badge. */
function styleOnlyTitle(status) {
    const kinds = kindList(status.style);
    return `Style only: this set holds a default style${kinds ? ` for new ${kinds}` : ''}, and no panel or dataset. ` +
           'Loading it makes that the session default, so plots on Default take it.';
}

/**
 * The badge of a set that brings a default style along with its panels, or null for one that does not.
 * @returns {{text: string, title: string}|null}
 */
export function describeStyle(status) {
    if (!status || !status.style || status.styleOnly) return null;
    const kinds = kindList(status.style);
    return { text: 'Style',
        title: `Brings a style for ${kinds || 'plots'} on Default. It applies only when the set is loaded with its panels open ` +
               '(not with Add panels closed).' };
}

/**
 * The status badge of a card: where the set's dataset is.
 * @param {{named?: string|null, found?: boolean|null, foundPath?: string|null,
 *          repointed?: Object|null, refused?: Object|null, failed?: Object|null}|null} status
 * @returns {{state: 'ok'|'missing'|'unnamed'|'pending', text: string, title: string}}
 */
export function describeStatus(status) {
    if (!status) return { state: 'pending', text: '', title: 'Checking whether the dataset is here...' };
    // a style is not bound to a dataset: nothing to find, nothing to warn about
    if (status.styleOnly) return { state: 'style', text: 'Style only', title: styleOnlyTitle(status) };
    const named = status.named || null;
    if (!named) {
        return { state: 'unnamed', text: '',
            title: 'This set names no dataset: it loads onto the open one.' };
    }
    if (status.found) {
        const moved = status.repointed && status.foundPath
            ? ` ${named} is not on this server by that name; ${status.foundPath} has the same ` +
              'cells and genes, and Load opens it.'
            : '';
        return { state: 'ok', text: '✓ available here',
            title: `The set's dataset, ${named}, is on this server.${moved}` };
    }
    let why;
    if (status.refused) {
        why = `${named} is outside the data directory this server shares, so it cannot be opened here.`;
    } else if (status.failed) {
        why = `${named} could not be read: ${status.failed.error || 'unknown error'}.`;
    } else {
        why = `${named} is not on this server, and no store in its data directory has the same cells and genes.`;
    }
    return { state: 'missing', text: 'not found here',
        title: `${why} Load uses the open dataset instead, or choose another.` };
}

/**
 * The buttons of a card, given what is known about its set.
 * @param {{found?: boolean|null, hasCurrent?: boolean, currentName?: string,
 *          open?: number|null, total?: number|null}} status
 *   found: true (its dataset is here), false (not), null (not known yet, or
 *   the set names none); hasCurrent: a dataset is open; open/total: the
 *   panels open at save / all its panels.
 * @returns {{primary: {mode: string, label: string, title: string},
 *            actions: Array<{mode: string, icon: string, label: string, title: string,
 *                            visible: boolean, enabled: boolean}>}}
 */
export function loadChoices(status = {}) {
    const { found = null, hasCurrent = false, currentName = '', open = null, total = null } = status;
    if (status.inDataset && !status.styleOnly) return datasetChoices({ open, total });
    if (status.styleOnly) {
        // no panels, so no open or closed, and no dataset: one button
        const hidden = (mode, icon, label) => ({ mode, icon, label, visible: false, enabled: false, title: label });
        return {
            primary: { mode: 'full', label: 'Apply style',
                title: 'Apply style: make this the session default style, so plots on Default take it. ' +
                       'It opens no panel and changes no dataset.' },
            actions: [hidden('current', MODE_ICONS.current, 'Load on the current dataset'),
                      hidden('add', MODE_ICONS.add, 'Add panels closed'),
                      hidden('choose', MODE_ICONS.choose, 'Choose dataset\u2026')]
        };
    }
    const missing = found === false;
    // "switch to the set's dataset" is possible: it is here, or the set
    // names none and the open one is used
    const canSwitch = !missing && (found === true || hasCurrent);
    const none = open === 0;
    const cur = currentName ? `the open dataset (${currentName})` : 'the open dataset';
    const panels = open === null ? 'its panels' : plural(open, 'panel');
    const keepNote = 'Panels it replaces stay in the closed list.';

    let primary;
    if (canSwitch) {
        primary = none
            ? { mode: 'full', label: 'Load (no panels were open)',
                title: 'Load: no panel was open when this set was saved, so switch to its dataset and ' +
                       `list its ${plural(total || 0, 'panel')} closed.` }
            : { mode: 'full', label: 'Load',
                title: `Load: switch to the set's dataset and open ${panels} in the saved layout, as a ` +
                       `share link would. ${keepNote}` };
    } else if (hasCurrent) {
        primary = { mode: 'current', label: 'Load on the current dataset',
            title: `Load on the current dataset: the set's dataset is not here, so open ` +
                   `${none ? 'the set (no panel was open, so its panels are listed closed)' : panels} ` +
                   `on ${cur}. ${keepNote}` };
    } else {
        primary = { mode: 'choose', label: 'Choose dataset\u2026',
            title: 'Choose dataset: no dataset is open and the set\'s own is not here. ' +
                   'Pick one on this server and the set loads onto it.' };
    }

    const actions = [
        { mode: 'current', icon: MODE_ICONS.current, label: 'Load on the current dataset',
          visible: primary.mode !== 'current', enabled: hasCurrent,
          title: hasCurrent
            ? `Load on the current dataset: keep ${cur} and open ${panels} in the saved layout there. ${keepNote}`
            : 'Load on the current dataset is not available: no dataset is open.' },
        { mode: 'add', icon: MODE_ICONS.add, label: 'Add panels closed',
          visible: true, enabled: true,
          title: 'Add panels closed: keep the dataset and the open panels; add the set\'s ' +
                 `${total === null ? 'panels' : plural(total, 'panel')} to the closed list.` },
        { mode: 'choose', icon: MODE_ICONS.choose, label: 'Choose dataset\u2026',
          visible: missing && primary.mode !== 'choose', enabled: true,
          title: 'Choose dataset: pick any dataset on this server and load the set onto it, ' +
                 'opening its panels.' }
    ];
    return { primary, actions };
}

/**
 * The buttons of a card in the "In this dataset" section: the set lives in the open dataset, so there is no other dataset to
 * switch to or to choose. "Load" opens its panels there in the saved layout; "Add panels closed" is unchanged; the third
 * icon copies the set to the user's own panel sets on this server.
 */
function datasetChoices({ open, total }) {
    const panels = open === null ? 'its panels' : plural(open, 'panel');
    const hidden = (mode, label) => ({ mode, icon: MODE_ICONS[mode], label, visible: false, enabled: false, title: label });
    return {
        primary: { mode: 'current', label: 'Load',
            title: `Load: open ${panels} in the saved layout on this dataset. Panels it replaces stay in the closed list.` },
        actions: [
            hidden('current', 'Load on the current dataset'),
            { mode: 'add', icon: MODE_ICONS.add, label: 'Add panels closed', visible: true, enabled: true,
              title: 'Add panels closed: keep the dataset and the open panels; add the set\'s ' +
                     `${total === null ? 'panels' : plural(total, 'panel')} to the closed list.` },
            { mode: 'copy', icon: MODE_ICONS.copy, label: 'Copy to my panel sets', visible: true, enabled: true,
              title: 'Copy to my panel sets: save a copy on this server, so it is listed with your saved panel sets.' },
            hidden('choose', 'Choose dataset\u2026')
        ]
    };
}

/**
 * The options SessionManager.loadSession applies for a button's mode.
 * `choose` also needs the dataset the user picks (`onDataset`).
 * @param {string} mode
 * @returns {{add: boolean, keepDataset: boolean, choose: boolean}}
 */
export function modeOptions(mode) {
    switch (mode) {
        case 'current': return { add: false, keepDataset: true, choose: false };
        case 'add': return { add: true, keepDataset: true, choose: false };
        case 'copy': return { add: false, keepDataset: true, choose: false, copy: true };
        case 'choose': return { add: false, keepDataset: false, choose: true };
        case 'full':
        default: return { add: false, keepDataset: false, choose: false };
    }
}
