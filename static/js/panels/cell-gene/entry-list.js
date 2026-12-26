/**
 * The entry list of a Cell-Gene Plot (UX 3.2), moved out of controls.js and cell-gene.js to make room: `createSectionList` draws the
 * entries as cards, `sectionsModelOf` is what it draws from, and `entryOps` the panel's edits behind its buttons.
 */
import { createCardRedraw, createEntityCard } from '../../ui/entity-card.js';
import { inlineRename } from '../../ui/inline-rename.js';
import { planEntries, isGeneEntry, resolveGeneEntry, addGene, canAddGene, singleGenesOf, chipsToSection } from './entries.js';
import { ENTRY_WORDS } from './entry-words.js';
import { cellsKind } from './box-config.js';
import { cellReading } from './cell-reading.js';
import { cellScoreOf } from '../../utils/box-cells.js';
import { oneRowNote } from './cell-score.js';
import { channelLabelOf } from '../../utils/cell-gene-model.js';
import { sectionTitle, sectionLine, rowReading, withGroupingThreshold, addSection, removeSection, moveSection, setSectionRows } from './sections.js';

const SECTION_OPS = Object.freeze([
    { op: 'open', label: 'Open source' },
    { op: 'up', label: 'Move up' },
    { op: 'down', label: 'Move down' },
    { op: 'remove', label: 'Remove' }          // last, where a destructive entry belongs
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
 * @param {Object} opts.on - rows(i, rows), title(i, text), op(i, op), move(from, to), split(i), half(i, form), makeSignature(name), defaultName()
 */
export function createSectionList({ D, model, on }) {
    const { el } = D;
    const list = el('ul', { class: 'cgene-sections az-cards', role: 'list', aria: { label: ENTRY_WORDS.list } });
    // under the list (not a list item): turns the single genes into one signature, in two steps (the button, then its name)
    const make = el('div', { class: 'cgene-make', hidden: true });
    let editing = false;
    const element = el('div', { class: 'cgene-entries' }, list, make);
    let drawnKey = null;
    let renaming = null;          // {index, draft}: the title being renamed, kept across the list's redraws
    const cards = [];             // the entity cards on the page now: their menus are destroyed when the list is drawn again
    const redraw = createCardRedraw({ cards: () => cards, draw: repaint, menus: () => model().sections.map((s) => [s.of(), s.rows]) });

    /**
     * Genes / One row, a two-segment toggle (the radio pattern): one tab stop, the arrow keys move to the other segment and select it,
     * a click on the unchecked one selects it, a click on the checked one does nothing.
     */
    function rowsToggle(i, rows, name, rule) {
        const T = ENTRY_WORDS.toggle;
        const choose = (value) => { if (value !== rows) on.rows(i, value); };
        const seg = (value, text, tip) => el('button', { type: 'button', role: 'radio', class: 'az-seg__btn', title: tip, data: { rows: value },
            aria: { checked: value === rows ? 'true' : 'false' }, tabindex: value === rows ? '0' : '-1',
            on: { click: () => choose(value),
                keydown: (e) => {
                    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key) || e.altKey) return;
                    e.preventDefault();
                    choose(value === 'genes' ? 'set' : 'genes');
                } } }, text);
        return el('div', { role: 'radiogroup', class: 'az-seg cgene-section__rows', aria: { label: T.group(name) } },
            seg('genes', T.genes, T.genesTip), seg('set', T.set, rule ? `${T.setTip} ${rule}` : T.setTip));
    }

    /** A split section's two lines, Genes and One row, each with its × (removing one merges the section back into the other). */
    function halves(s, i) {
        const H = ENTRY_WORDS.split;
        const half = (form, text) => el('div', { class: 'cgene-half', data: { rows: form } },
            el('span', { class: 'cgene-half__form', text: form === 'genes' ? H.genes : H.set }), el('span', { class: 'cgene-half__text', text, title: text || undefined }),
            el('button', { type: 'button', class: 'btn btn-sm btn-link az-card__x cgene-half__x', aria: { label: H.removeName(form, s.title) }, title: H.removeName(form, s.title),
                on: { click: () => on.half(i, form) } }, '\u00d7'));
        return el('div', { role: 'group', class: 'cgene-halves', aria: { label: H.group(s.title) } }, half('genes', s.preview), half('set', s.rule || ''));
    }

    /** Split, after the toggle: the section shown both ways at once. */
    function splitButton(i, name) {
        const H = ENTRY_WORDS.split;
        return el('button', { type: 'button', class: 'btn btn-sm btn-outline-secondary cgene-section__split', title: H.tip, aria: { label: H.name(name) },
            on: { click: () => on.split(i) } }, H.button);
    }

    /** A single gene: a compact chip, `[n] CD3E [×] [⋯]`: its head focuses the gene, × removes it, ⋯ moves it (the single-pointer way of Alt+arrows). */
    function chip(s, i, n) {
        const C = ENTRY_WORDS.chip;
        const remove = el('button', { type: 'button', class: 'btn btn-sm btn-link az-card__x cgene-chip__x', aria: { label: C.remove(s.gene) }, title: C.remove(s.gene),
            on: { click: () => on.op(i, 'remove') } }, '\u00d7');
        const made = createEntityCard({ el, index: i, kind: 'gene', className: 'cgene-chip', dragType: 'text/x-cgene-section', title: s.gene, missing: s.missing,
            description: ENTRY_WORDS.describe.chip(i, n), headLabel: C.focus(s.gene), headTitle: s.missing ? C.missing(s.gene) : C.tip(s.gene), controls: [remove], horizontalKeys: true,
            onOpen: () => on.op(i, 'open'), onMove: (from, to) => on.move(from, to),
            menu: { label: C.more(s.gene), onOp: (op) => on.op(i, op),
                items: [{ op: 'up', label: 'Move up', disabled: i === 0 }, { op: 'down', label: 'Move down', disabled: i === n - 1 }, { op: 'remove', label: 'Remove' }] }, onMenuClose: redraw.menuClosed });
        cards.push(made);
        return made.element;
    }

    /** A section is an entity card (ui/entity-card.js), as a Cell Grouping's factor is: Genes / One row is its one control. */
    function row(s, i, n) {
        if (s.gene !== undefined) return chip(s, i, n);
        const made = createEntityCard({ el, index: i, kind: s.rows, className: 'cgene-section', dragType: 'text/x-cgene-section',
            title: s.title, summary: s.summary, preview: s.preview, note: s.note, quietNote: s.quietNote,
            headLabel: `Open ${s.title}`, headTitle: s.rule || undefined, description: ENTRY_WORDS.describe.section(i, n, s.summary || s.title, s.rows === 'both'),
            controls: s.rows === 'both' ? [] : [rowsToggle(i, s.rows, s.title, s.rule), splitButton(i, s.title)],
            rename: { label: 'Section title', onSave: (text) => on.title(i, text),
                active: renaming && renaming.index === i ? renaming.draft : null,
                onDraft: (text) => { renaming = text === null ? null : { index: i, draft: text }; } },
            onOpen: () => on.op(i, 'open'), onMove: (from, to) => on.move(from, to),
            menu: { label: `More for ${s.title}`, onOp: (op) => on.op(i, op),
                items: SECTION_OPS.map(({ op, label }) => ({ op, label, disabled: (op === 'up' && i === 0) || (op === 'down' && i === n - 1) })) }, onMenuClose: redraw.menuClosed });
        if (s.word) {
            const summary = made.element.querySelector('.az-card__summary');      // the kind's word is a part a narrow card drops
            summary.textContent = '';
            summary.append(el('span', { class: 'cgene-kind', text: `${s.word} ` }), s.summary.slice(s.word.length + 1));
        }
        if (s.way) {
            // the note's way out: one undoable edit (Genes / One row), shown only when the section would then draw
            const note = made.element.querySelector('.az-card__note');
            if (note) note.append(' ', el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-section__way', data: { rows: s.way.rows },
                on: { click: () => on.rows(i, s.way.rows) } }, s.way.label));
        }
        if (s.rows === 'both') made.element.append(halves(s, i));
        cards.push(made);
        return made.element;
    }

    /** "Make a signature from these N genes": absent with no single gene, disabled with one, the inline name step on a click. */
    function paintMake(m) {
        if (editing) return;
        const n = m.sections.filter((s) => s.gene !== undefined).length;
        make.hidden = n === 0;
        D.clear(make);
        if (!n) return;
        const M = ENTRY_WORDS.make;
        const text = M.button(n);
        const button = el('button', { type: 'button', class: 'btn btn-sm btn-link cgene-make__button', disabled: n < 2, title: n < 2 ? M.needTwo : M.tip(n),
            aria: { label: n < 2 ? `${text}. ${M.needTwo}` : text }, on: { click: () => startName(button) } }, text);
        make.appendChild(button);
    }

    function startName(button) {
        const M = ENTRY_WORDS.make;
        editing = true;
        const back = (focusButton) => { editing = false; paintMake(model()); if (focusButton) { const b = make.querySelector('button'); if (b) b.focus(); } };
        const editor = inlineRename({ el, value: on.defaultName(),
            classes: { input: 'form-control form-control-sm cgene-make__input', ok: 'btn btn-sm btn-outline-success', cancel: 'btn btn-sm btn-outline-secondary' },
            labels: { field: M.field, ok: M.ok, cancel: M.cancel, hint: M.hint },
            onSave: (text) => { const name = text.trim(); editing = false; if (name) on.makeSignature(name); else back(true); },
            onCancel: () => back(true) });
        const box = el('div', { class: 'cgene-make__name' }, editor.input, editor.ok, editor.cancel);
        button.replaceWith(box);
        editor.attach(box);
        editor.input.focus();
        editor.input.select();
    }

    /** Draw the list again, keeping the focus on the same control of the same section. */
    function repaint() {
        const m = model();
        drawnKey = keyOf(m);
        const active = document.activeElement;
        const at = active && list.contains(active) ? active.closest('.az-card') : null;
        const cls = at ? ['az-card__head', 'az-card__more', 'cgene-chip__x'].map((c) => `.${c}`).find((c) => active.matches(c)) || (active.closest('.cgene-section__rows') ? '.cgene-section__rows [aria-checked="true"]' : null) : null;
        const focus = at ? { index: at.dataset.index, cls } : null;
        for (const old of cards.splice(0)) old.destroy();
        D.clear(list);
        paintMake(m);
        m.sections.forEach((s, i) => list.appendChild(row(s, i, m.sections.length)));
        if (!focus || !focus.cls) return;
        const target = list.querySelector(`.az-card[data-index="${focus.index}"] ${focus.cls}`);
        if (target) target.focus();
    }

    const keyOf = (m) => JSON.stringify(m, (k, v) => (typeof v === 'function' ? undefined : v));

    /** Paint when what the list shows changed (never per frame). */
    function paint() {
        const key = keyOf(model());
        if (key !== drawnKey) redraw.paint();
    }

    /** The ⋯ menus are pop-overs: they close themselves on a click elsewhere and on Escape. */
    function closeMenus() {}

    /** Focus the checked segment of a section's toggle (after a merge: the toggle is back). */
    function focusToggle(i) {
        const seg = list.querySelector(`.az-card[data-index="${i}"] .cgene-section__rows [aria-checked="true"]`);
        if (seg) seg.focus();
    }

    /** Focus a section's head (after a move, Alt+Up keeps it under the cursor). */
    function focus(i) {
        const head = list.querySelector(`.az-card[data-index="${i}"] .az-card__head`);
        if (head) head.focus();
    }

    return { element, paint, closeMenus, focus, focusToggle, destroy: redraw.destroy };
}

const KIND_WORD = Object.freeze({ signature: 'signature', table: 'gene table' });

/**
 * The line a one-row section carries: over cells what each cell's score is (the statistic control is hidden there, so it
 * says nothing), else the rule of each channel, Box, Violin and Swarm calling Color "Value".
 */
function ruleOf(config, section, r, { baseThreshold, sizeDrawn }) {
    if (cellsKind(config)) return cellReading({ method: cellScoreOf(config), layer: (config.color && config.color.layer) || 'X', recipe: r.recipe, total: r.total });
    const grouped = withGroupingThreshold(config, baseThreshold());
    return rowReading({ color: grouped.color, size: config.mode === 'dots' && sizeDrawn() ? grouped.size : null }, r.down || 0, channelLabelOf(config.mode, 'color', 'Color'));
}

/**
 * The sections' rows the list draws: title, source, count and, for a one-row section, the rule in force as its tooltip.
 * @param {{config: Object, resolveSource: Function, oneRowFits: Function, baseThreshold: Function, sizeDrawn: Function, hasGene: Function}} p - the panel's
 */
export function sectionsModelOf({ config, resolveSource, oneRowFits, baseThreshold, sizeDrawn, hasGene }) {
    return {
        sections: config.sections.map((section) => {
            if (isGeneEntry(section)) return { of: () => section, gene: section.gene, missing: !hasGene(section.gene) };
            const r = resolveSource(section.source);
            const title = sectionTitle(section, () => r.title);
            return {
                of: () => section, title, rows: section.rows, word: r.kind && title === r.title ? KIND_WORD[r.kind] || r.kind : '',
                // `signature · 8 genes`, or `signature Source · 8 genes` when the title is the user's own; the first genes after it
                // a source that cannot be read yet has no count to give (the note says what is waited for)
                summary: r.kind ? [`${KIND_WORD[r.kind] || r.kind}${title !== r.title ? ` ${r.title}` : ''}`, r.recipe && sectionLine(r)].filter(Boolean).join(' · ') : r.empty,
                preview: r.genes && r.genes.length ? `${r.genes.slice(0, 6).join(', ')}${r.genes.length > 6 ? ', \u2026' : ''}` : '',
                note: r.kind && r.empty ? r.empty : oneRowNote(config, section, r, title),
                quietNote: !!r.blank,
                // a section over the genes a section draws, whose channels need no gene one by one: one row is a way out
                way: r.over && section.rows !== 'set' && oneRowFits(r) ? { rows: 'set', label: 'Show as one row' } : null,
                rule: section.rows === 'genes' ? null : ruleOf(config, section, r, { baseThreshold, sizeDrawn })
            };
        })
    };
}

/**
 * The panel's edits behind the list's buttons, each one undo step through the panel's `commit`.
 * @param {{config: () => Object, commit: Function, titleOf: (id: string) => string, openSource: (source: string) => void, focus: (i: number) => void,
 *   focusGene: (gene: string) => void, focusAdd: () => void, focusedGene: () => ?string, focusToggle: (i: number) => void,
 *   makeSignaturePanel: (title: string, genes: string[]) => ?{getId: () => string}}} p - `focus(i)` the entry's head, `focusAdd` the Add genes ▾
 * button, `focusedGene` the gene of focused gene
 */
export function entryOps({ config, commit, titleOf, openSource, focus, focusGene, focusAdd, focusedGene, focusToggle, makeSignaturePanel }) {
    const name = (i) => (isGeneEntry(config().sections[i]) ? config().sections[i].gene : sectionTitle(config().sections[i], titleOf));
    function move(from, to) {
        const label = name(from);
        commit(moveSection(config(), from, to), `move ${label}`, { said: `${label} moved to position ${to + 1} of ${config().sections.length}` });
        focus(to);
    }
    return {
        name, move,
        /** Split: one entry shown as its genes and as one row; the head keeps the focus (the toggle is gone). */
        split(i) {
            const label = name(i);
            commit(setSectionRows(config(), i, 'both'), `split ${label}`, { said: `${label} is split: its genes, and one row.` });
            focus(i);
        },
        /** × on a half: that half goes and the other is a normal section again, with its toggle focused. */
        half(i, form) {
            const label = name(i);
            const left = form === 'genes' ? 'set' : 'genes';
            commit(setSectionRows(config(), i, left), `${label} as ${left === 'set' ? 'one row' : 'genes'}`, { said: `${label} is one section again, shown as ${left === 'set' ? 'one row' : 'its genes'}.` });
            focusToggle(i);
        },
        /** Make a signature from these N genes: a Gene Signature panel beside the plot, the single genes replaced by one section, one undo step. */
        makeSignature(label) {
            const genes = singleGenesOf(config());
            const first = config().sections.findIndex(isGeneEntry);
            const panel = genes.length > 1 ? makeSignaturePanel(label, genes) : null;
            if (!panel) return;
            commit(chipsToSection(config(), panel.getId()), `make signature ${label} from ${genes.length} genes`, { said: ENTRY_WORDS.make.said(label, genes.length) });
            focus(first);
        },
        canAdd: (gene) => canAddGene(config(), gene),
        /** Add genes ▾ ▸ the focused gene: one undo step, said as "Added CD3E as row 4." */
        addFocused(gene = focusedGene()) {
            const next = addGene(config(), gene);
            if (next !== config()) commit(next, `add gene ${gene}`, { said: `Added ${gene}.` });
        },
        addFrom: (id) => commit(addSection(config(), id), `add genes of ${titleOf(id)}`),
        op(i, op) {
            const label = name(i);
            const n = config().sections.length;
            if (op === 'remove') {
                commit(removeSection(config(), i), `remove ${label}`, { said: `Removed ${label}.` });
                // the focus goes to the entry now at that position, else the one before, else Add genes ▾
                if (n > 1) focus(Math.min(i, n - 2)); else focusAdd();
            } else if (op === 'open' && isGeneEntry(config().sections[i])) focusGene(config().sections[i].gene);
            else if (op === 'open') openSource(config().sections[i].source);
            else if (op === 'up' && i > 0) move(i, i - 1);
            else if (op === 'down' && i < n - 1) move(i, i + 1);
        }
    };
}

/**
 * The entries the plan is made from: each configured entry resolved. A section by its source (`resolveSource`), a single gene by itself
 * (no title, no source: `single`); a `rows: 'both'` section is its genes then its one row (planEntries), each `of` its own index.
 */
export function planEntriesOf({ sections, resolveSource, oneRowFits, hasGene }) {
    return planEntries(sections).map(({ entry: section, of }) => {
        if (isGeneEntry(section)) return { ...resolveGeneEntry(section.gene, hasGene), section, of, single: true, through: false, title: '' };
        const r = resolveSource(section.source);
        const through = section.rows === 'set' && r.over && oneRowFits(r);
        return { section, of, genes: through ? r.allGenes : r.genes, through, down: r.down || 0, title: sectionTitle(section, () => r.title), empty: r.empty, scoreRecipe: r.scoreRecipe };
    });
}
