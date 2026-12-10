/**
 * The entry list of a Cell-Gene Plot (UX 3.2), moved out of controls.js and cell-gene.js to make room: `createSectionList` draws the
 * entries as cards, `sectionsModelOf` is what it draws from, and `entryOps` the panel's edits behind its buttons.
 */
import { createEntityCard } from '../../ui/entity-card.js';
import { sectionTitle, sectionLine, rowReading, withGroupingThreshold, addSection, duplicateSection, removeSection, moveSection } from './sections.js';

const SECTION_OPS = Object.freeze([
    { op: 'duplicate', label: 'Duplicate' },
    { op: 'remove', label: 'Remove' },
    { op: 'open', label: 'Open source' },
    { op: 'up', label: 'Move up' },
    { op: 'down', label: 'Move down' }
]);

/**
 * The section list of UX 3.2: one row per section with its title (edited in place), its source when the title is its
 * own, its gene count, Genes / One row, for a one-row section its one gene-step button, and ⋯. Reordered by ⋯, by Alt+Up
 * and Alt+Down on the focused row, and by drag (UX 7). A one-row section has no setting: its tooltip says the rule each
 * channel shows it by.
 * @param {Object} opts
 * @param {Object} opts.D
 * @param {() => {sections: Object[]}} opts.model - each section: {title, source (shown when it differs), line, note, rows,
 *   step: {step, pressed, name, label, reading, entries}|null}: the one-row section's gene step, whether it is off the
 *   default, the button's accessible name and tooltip, and the menu's entries (symbol, name, heading, reason)
 * @param {Object} opts.on - rows(i, rows), title(i, text), op(i, op), move(from, to), genes(i, step)
 */
export function createSectionList({ D, model, on }) {
    const { el } = D;
    const list = el('ul', { class: 'cgene-sections az-cards', role: 'list', aria: { label: 'Gene sections' } });
    let drawnKey = null;
    let renaming = null;          // {index, draft}: the title being renamed, kept across the list's redraws
    const cards = [];             // the entity cards on the page now: their menus are destroyed when the list is drawn again

    function rowsSelect(i, rows) {
        const select = el('select', { class: 'form-select form-select-sm cgene-section__rows az-card__select', aria: { label: 'Show as' },
            on: { change: () => on.rows(i, select.value) } },
            el('option', { value: 'genes', text: 'Genes' }), el('option', { value: 'set', text: 'One row' }));
        select.value = rows;
        return select;
    }

    /** A section is an entity card (ui/entity-card.js), as a Cell Grouping's factor is: Genes / One row is its one control. */
    function row(s, i, n) {
        const made = createEntityCard({ el, index: i, kind: s.rows, className: 'cgene-section', dragType: 'text/x-cgene-section',
            title: s.title, summary: s.summary, preview: s.preview, note: s.note,
            headLabel: `Open ${s.title}`, headTitle: s.rule || undefined,
            controls: [rowsSelect(i, s.rows)],
            rename: { label: 'Section title', onSave: (text) => on.title(i, text),
                active: renaming && renaming.index === i ? renaming.draft : null,
                onDraft: (text) => { renaming = text === null ? null : { index: i, draft: text }; } },
            onOpen: () => on.op(i, 'open'), onMove: (from, to) => on.move(from, to),
            menu: { label: `More for ${s.title}`, onOp: (op) => on.op(i, op),
                items: SECTION_OPS.map(({ op, label }) => ({ op, label, disabled: (op === 'up' && i === 0) || (op === 'down' && i === n - 1) })) } });
        if (s.way) {
            // the note's way out: one undoable edit (Genes / One row), shown only when the section would then draw
            const note = made.element.querySelector('.az-card__note');
            if (note) note.append(' ', el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-section__way', data: { rows: s.way.rows },
                on: { click: () => on.rows(i, s.way.rows) } }, s.way.label));
        }
        cards.push(made);
        return made.element;
    }

    /** Draw the list again, keeping the focus on the same control of the same section. */
    function repaint() {
        const m = model();
        const active = document.activeElement;
        const at = active && list.contains(active) ? active.closest('.cgene-section') : null;
        const cls = at ? ['az-card__head', 'az-card__more', 'cgene-section__rows'].find((c) => active.classList.contains(c)) : null;
        const focus = at ? { index: at.dataset.index, cls } : null;
        for (const old of cards.splice(0)) old.destroy();
        D.clear(list);
        m.sections.forEach((s, i) => list.appendChild(row(s, i, m.sections.length)));
        if (!focus || !focus.cls) return;
        const target = list.querySelector(`.cgene-section[data-index="${focus.index}"] .${focus.cls}`);
        if (target) target.focus();
    }

    /** Paint when what the list shows changed (never per frame). */
    function paint() {
        const key = JSON.stringify(model(), (k, v) => (typeof v === 'function' ? undefined : v));
        if (key === drawnKey) return;
        repaint();
        drawnKey = key;
    }

    /** The ⋯ menus are pop-overs: they close themselves on a click elsewhere and on Escape. */
    function closeMenus() {}

    /** Focus a section's head (after a move, Alt+Up keeps it under the cursor). */
    function focus(i) {
        const head = list.querySelector(`.cgene-section[data-index="${i}"] .az-card__head`);
        if (head) head.focus();
    }

    return { element: list, paint, closeMenus, focus, destroy() { for (const old of cards.splice(0)) old.destroy(); } };
}

const KIND_WORD = Object.freeze({ signature: 'signature', table: 'gene table' });

/**
 * The sections' rows the list draws: title, source, count and, for a one-row section, the rule in force as its tooltip.
 * @param {{config: Object, resolveSource: Function, oneRowFits: Function, baseThreshold: Function, sizeDrawn: Function}} p - the panel's
 */
export function sectionsModelOf({ config, resolveSource, oneRowFits, baseThreshold, sizeDrawn }) {
    return {
        sections: config.sections.map((section) => {
            const r = resolveSource(section.source);
            const title = sectionTitle(section, () => r.title);
            return {
                title, rows: section.rows,
                // `signature · 8 genes`, or `signature Source · 8 genes` when the title is the user's own; the first genes after it
                summary: r.kind ? `${KIND_WORD[r.kind] || r.kind}${title !== r.title ? ` ${r.title}` : ''} · ${sectionLine(r)}` : r.empty,
                preview: r.genes && r.genes.length ? `${r.genes.slice(0, 6).join(', ')}${r.genes.length > 6 ? ', \u2026' : ''}` : '',
                note: r.kind && r.empty ? r.empty : null,
                // a section over the genes a section draws, whose channels need no gene one by one: one row is a way out
                way: r.over && section.rows !== 'set' && oneRowFits(r) ? { rows: 'set', label: 'Show as one row' } : null,
                rule: section.rows === 'set' ? rowReading({ color: withGroupingThreshold(config, baseThreshold()).color, size: config.mode === 'dots' && sizeDrawn() ? withGroupingThreshold(config, baseThreshold()).size : null }, r.down || 0) : null
            };
        })
    };
}

/**
 * The panel's edits behind the list's buttons, each one undo step through the panel's `commit`.
 * @param {{config: () => Object, commit: Function, titleOf: (id: string) => string, openSource: (source: string) => void, focus: (i: number) => void}} p
 */
export function entryOps({ config, commit, titleOf, openSource, focus }) {
    const name = (i) => sectionTitle(config().sections[i], titleOf);
    function move(from, to) {
        const label = name(from);
        commit(moveSection(config(), from, to), `move ${label}`, { said: `${label} moved to position ${to + 1} of ${config().sections.length}` });
        focus(to);
    }
    return {
        name, move,
        addFrom: (id) => commit(addSection(config(), id), `add genes of ${titleOf(id)}`),
        op(i, op) {
            const label = name(i);
            const n = config().sections.length;
            if (op === 'duplicate') commit(duplicateSection(config(), i, label), `duplicate ${label}`);
            else if (op === 'remove') commit(removeSection(config(), i), `remove ${label}`, { said: `Removed ${label}.` });
            else if (op === 'open') openSource(config().sections[i].source);
            else if (op === 'up' && i > 0) move(i, i - 1);
            else if (op === 'down' && i < n - 1) move(i, i + 1);
        }
    };
}
