/**
 * The two additions to the cards that say what a view is and what opening it does (design 0.10.0): the set's words and "What will change".
 * Both are built with `textContent` and nothing else: a description is somebody else's text, and the names in a diff are a dataset's.
 *
 *   descriptionBlock(value)          the set's `description` as a paragraph of text; an empty fragment when there is none
 *   noticeText(value)                the description as one line of a notice
 *   changesFor(before, after)        "What will change", from utils/view-diff.js; an empty fragment when there is nothing open to compare
 *
 * Used by the Open link… card, the Load card of a file or pasted set, the panel list of a saved set's card (ui/set-panels.js), and the card of a
 * proposal (agents/proposal-card.js).
 */
import { diffViews, changeText, STATUS_WORDS } from '../utils/view-diff.js';
import { cleanDescription } from '../utils/set-description.js';
import { panelTypeInfo } from './panel-entry.js';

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

/** One change; one too long to read at a glance (chosen) scrolls in a box of its own. */
function lineItem(line) {
    const li = text('li', line.length > 400 ? 'long-line' : '', line);
    if (line.length > 400) li.tabIndex = 0;
    return li;
}

/** The groups of the list, in order: the word over each, and the panels under it. A panel that only goes to come again as it is has one line. */
const GROUPS = [
    [STATUS_WORDS.new, (p) => p.status === 'new' && !p.replaces],
    [STATUS_WORDS.changed, (p) => p.status === 'changed'],
    ['Closed by this, and opened again with the same settings', (p) => p.status === 'new' && !!p.replaces],
    [STATUS_WORDS.closed, (p) => p.status === 'closed' && !p.replacedBy],
];

/** One panel: its type's icon and its title. The word over the group is for the eye; to a screen reader each line says state, type and title. */
function panelItem(panel, word) {
    const li = document.createElement('li');
    const { icon, label } = panelTypeInfo(panel.type);
    const glyph = text('i', `change-card__icon ${icon}`, '');
    glyph.setAttribute('aria-hidden', 'true');
    glyph.title = label;
    li.className = 'change-card__panel';
    li.dataset.status = panel.status;
    li.dataset.panelId = panel.id;
    li.append(text('span', 'visually-hidden', `${word}, ${label}: `), glyph, ' ', text('span', 'change-card__name', panel.closed ? `${panel.title} (closed)` : panel.title));
    if (panel.changes.length) {
        const list = document.createElement('ul');
        list.className = 'change-card__changes';
        panel.changes.forEach(c => list.appendChild(lineItem(changeText(c))));
        li.appendChild(list);
    }
    return li;
}

/**
 * The block for a diff: the dataset on a line of its own, then focus and cells shown, then the panels that are New, Changed or Closed by this, each
 * word once over its panels, then the unchanged ones in one line.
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
        diff.view.forEach(c => list.appendChild(lineItem(changeText(c))));
        box.appendChild(list);
    }
    for (const [word, holds] of GROUPS) {
        const panels = diff.panels.filter(holds);
        if (!panels.length) continue;
        const head = text('p', 'change-card__status', word);
        head.setAttribute('aria-hidden', 'true');
        const list = document.createElement('ul');
        list.className = 'change-card__panels';
        panels.forEach(p => list.appendChild(panelItem(p, word)));
        box.append(head, list);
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

/** The two late answers (`dormant`, `fill`), each null or undefined when there is none or it failed. */
function answers(later, filling) {
    const settle = (get) => (get ? Promise.resolve().then(get).catch(() => null) : Promise.resolve(null));
    return Promise.all([settle(later), settle(filling)])
        .then(([list, fill]) => ({ kept: Array.isArray(list) && list.length ? list : undefined, fill }));
}

/**
 * The diff the block of `changesFor` is finally drawn from (the answers awaited), for a caller that marks what it draws (the
 * outlines of a proposal's preview). null when nothing is open.
 * @returns {Promise<?Object>}
 */
export async function settledDiff(before, after) {
    if (!before) return null;
    const { kept, fill } = await answers(typeof before.dormant === 'function' ? before.dormant : null, typeof before.fill === 'function' ? before.fill : null);
    return diffViews({ ...before, dormant: Array.isArray(before.dormant) ? before.dormant : kept, fill: typeof fill === 'function' ? fill : null }, after);
}

/**
 * "What will change" for opening `after` where `before` is open. Nothing is drawn when nothing is open (`before` null). `before.dormant` is
 * what the user's kept filter holds for other datasets, as a list or as a function that gives it (a promise or a list); `before.fill` is a function
 * that answers with the page's own fill of the open dataset (the card never fetches): the card is drawn at once and drawn again, once, when the answers are in
 * (review M1-fim1 M2; design 0100-view-diff 11.1).
 * @param {?{dataset?: string, view?: Object, panels?: Array, dormant?: Array|Function}} before - what is on screen
 * @param {{dataset?: string, view?: ?Object, panels?: Array}} after - what would open
 * @returns {DocumentFragment}
 */
export function changesFor(before, after) {
    const out = document.createDocumentFragment();
    if (!before) return out;
    const later = typeof before.dormant === 'function' ? before.dormant : null;
    // `before.fill` (a function the page gives only when the incoming view is for the open dataset) answers, later, with the function that says what the
    // dataset fills in; until then the card says "chosen when it opens" (design 0100-view-diff 11.1)
    const filling = typeof before.fill === 'function' ? before.fill : null;
    const draw = (dormant, fill) => changesBlock(diffViews({ ...before, dormant, fill }, after));
    const block = draw(Array.isArray(before.dormant) ? before.dormant : undefined, null);
    out.appendChild(block);
    if (later || filling) {
        // both answers are awaited together: the card is replaced once; one that fails leaves the other (the first drawing stays true)
        answers(later, filling).then(({ kept, fill }) => {
            if ((kept || typeof fill === 'function') && block.parentNode) block.replaceWith(draw(kept, typeof fill === 'function' ? fill : null));
        });
    }
    return out;
}
