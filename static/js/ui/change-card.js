/**
 * The two additions to the cards that say what a view is and what opening it does (design 0.10.0): the set's words and "What will change".
 * Both are built with `textContent` and nothing else: a description is somebody else's text, and the names in a diff are a dataset's.
 *
 *   descriptionBlock(value)          the set's `description` as a paragraph of text; an empty fragment when there is none
 *   noticeText(value)                the description as one line of a notice
 *   changesFor(before, after)        "What will change", from utils/view-diff.js; an empty fragment when there is nothing open to compare
 *
 * Used by the Open link… card, the Load card of a file or pasted set, and the panel list of a saved set's card (ui/set-panels.js).
 */
import { diffViews, changeText, STATUS_WORDS } from '../utils/view-diff.js';
import { cleanDescription } from '../utils/set-description.js';

const text = (tag, className, content) => {
    const el = document.createElement(tag);
    if (className) el.className = className;
    el.textContent = content;
    return el;
};

/** The longest part of a description a notice shows; the cards show all of it. */
// export-unused-ok: the Node test holds the limit
export const NOTICE_CHARS = 300;

/**
 * The description as one line of a notice: line breaks become spaces, and a text longer than `limit` characters ends in "…".
 * @param {*} value
 * @param {number} [limit]
 * @returns {string} '' when there is no description
 */
export function noticeText(value, limit = NOTICE_CHARS) {
    const points = Array.from(cleanDescription(value).replace(/\s+/g, ' '));
    return points.length > limit ? `${points.slice(0, limit - 1).join('').trimEnd()}…` : points.join('');
}

/** @param {*} value - a set's `description` @returns {DocumentFragment} */
export function descriptionBlock(value) {
    const out = document.createDocumentFragment();
    const description = cleanDescription(value);
    if (!description) return out;
    const p = text('p', 'set-description small', description);
    p.dataset.setDescription = 'true';
    out.appendChild(p);
    return out;
}

/** How many unchanged panels are named before "and N more". */
const NAMED = 5;

function panelItem(panel) {
    const li = document.createElement('li');
    li.className = 'change-card__panel';
    li.dataset.status = panel.status;
    li.dataset.panelId = panel.id;
    li.append(text('span', 'change-card__status', STATUS_WORDS[panel.status]), ' ', text('span', 'change-card__name', panel.title));
    if (panel.changes.length) {
        const list = document.createElement('ul');
        list.className = 'change-card__changes';
        panel.changes.forEach(c => list.appendChild(text('li', '', changeText(c))));
        li.appendChild(list);
    }
    return li;
}

/**
 * The block for a diff: the dataset on a line of its own, then focus and cells shown, then each panel that is New, Changed or Closed by this
 * (the ones that change carry a mark of their own, so the status is never told by colour alone), then the unchanged ones in one line.
 * @param {Object} diff - utils/view-diff.js `diffViews`
 * @returns {HTMLElement}
 */
function changesBlock(diff) {
    const box = document.createElement('section');
    box.className = 'change-card';
    box.setAttribute('aria-label', 'What will change');
    box.append(text('h6', 'change-card__title', 'What will change'));
    if (diff.same) {
        box.append(text('p', 'change-card__none small', diff.counts.unchanged ? 'Nothing on screen changes.' : 'Nothing is open now to compare with.'));
        return box;
    }
    if (diff.dataset) {
        box.append(text('p', 'change-card__dataset', `Dataset: ${diff.dataset.old} → ${diff.dataset.new}`));
    }
    if (diff.view.length) {
        const list = document.createElement('ul');
        list.className = 'change-card__view';
        diff.view.forEach(c => list.appendChild(text('li', '', changeText(c))));
        box.appendChild(list);
    }
    const moving = diff.panels.filter(p => p.status !== 'unchanged');
    if (moving.length) {
        const list = document.createElement('ul');
        list.className = 'change-card__panels';
        moving.forEach(p => list.appendChild(panelItem(p)));
        box.appendChild(list);
    }
    const same = diff.panels.filter(p => p.status === 'unchanged');
    if (same.length) {
        const named = same.slice(0, NAMED).map(p => p.title).join(', ');
        const rest = same.length > NAMED ? ` and ${same.length - NAMED} more` : '';
        box.append(text('p', 'change-card__same small', `${STATUS_WORDS.unchanged}: ${named}${rest}`));
    }
    if (diff.counts.arrivesClosed) {
        box.append(text('p', 'change-card__closed small', `${diff.counts.arrivesClosed} more arrive${diff.counts.arrivesClosed === 1 ? 's' : ''} closed, in the list of closed panels.`));
    }
    return box;
}

/**
 * "What will change" for opening `after` where `before` is open. Nothing is drawn when nothing is open (`before` null). `before.dormant` is
 * what the user's kept filter holds for other datasets, as a list or as a function that gives it (a promise or a list): the card is drawn
 * at once and drawn again, with the "Kept for other datasets" row, when the answer is in (review M1-fim1 M2).
 * @param {?{dataset?: string, view?: Object, panels?: Array, dormant?: Array|Function}} before - what is on screen
 * @param {{dataset?: string, view?: ?Object, panels?: Array}} after - what would open
 * @returns {DocumentFragment}
 */
export function changesFor(before, after) {
    const out = document.createDocumentFragment();
    if (!before) return out;
    const later = typeof before.dormant === 'function' ? before.dormant : null;
    const draw = (dormant) => changesBlock(diffViews({ ...before, dormant }, after));
    const block = draw(Array.isArray(before.dormant) ? before.dormant : undefined);
    out.appendChild(block);
    if (later) {
        Promise.resolve().then(later).then((list) => {
            if (Array.isArray(list) && list.length && block.isConnected) block.replaceWith(draw(list));
        }).catch(() => { /* the row is an addition: without it the card still says what changes */ });
    }
    return out;
}
