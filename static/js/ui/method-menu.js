/**
 * The method menu (axis-aggregate-picker-080, aggregation-hover-082.md 3.2 and 3.3): a compact button holding the symbol of
 * the method in force (or, for a family without symbols, its name and a caret), that opens a menu of every method of its
 * family as symbol and name. Used by the axis rows of the Cell and Gene plots, the Cell-Gene Plot's Color, Size and Height,
 * the Count Plot's measure and the tables' add-column rows; it knows no axis, only the list it is given.
 *
 * `methods()` is asked whenever the menu opens or the button is drawn, so grading that changes (a layer's kind becomes
 * known) shows at once: {options: [{value, name, symbol: {text, over}, disabled?, title?, definition?}], chosen}. Callers
 * build it with `menuOptions` (utils/definitions.js): the list comes from the family, they supply only the grading. The menu
 * marks the chosen entry with a check, lists a disabled one greyed with its reason beneath, and takes the arrow keys of a
 * pop-over menu. Choosing an entry calls `onPick(value)`.
 *
 * What a method means shows on hover and focus, never in the row: a flyout (`az-method-tip`, role tooltip) beside the entry
 * with its name, short line, formula and notes. It opens 300 ms after the pointer rests on an entry, at once for a focused
 * entry or a focused closed button, and on a long press (500 ms) on touch, which does not choose the entry. Escape closes
 * the flyout first, then the menu. Each entry and the button have `aria-describedby` pointing at a hidden element that holds
 * the full text. The timers are a parameter so a Node test drives them without real time.
 *
 * Optionally a setting that goes with the method (the Cell-Gene Plot's "Expressed above"): `fields()` lists number boxes
 * (or `{kind: 'line', text, link, action}`: a sentence with a link, for a value that is set elsewhere) drawn under the
 * entries, `onField(key, text)` hears a change, and `suffix()` is text after the symbol on the button (">1"), so a value in
 * force never hides behind a closed pop-over. A caller that gives none gets what it had.
 *
 * Also optional: an entry may carry `heading` (drawn above it when it differs from the entry before: a one-row section's
 * "Combine the gene rows" and "Score each cell"), and `pressed()` marks the button as set away from its default (accent
 * fill, `aria-pressed`). `look: 'named'` shows the chosen name with a caret, as a form select does, for a family with no
 * symbols (Scale, the Count Plot's values, binning), and exposes the chosen id as `data-value`.
 */
import { createPopover } from './popover.js';
import { symbolSpan } from '../utils/aggregation-symbols.js';

/**
 * A sentence under the entries with a link in it, for a value that is set elsewhere (aggregation-hover-082.md 7.2): no box.
 * `{kind: 'line', text, link: {text, run}, actions: [{id, text, run}]}`: `link.text` is a part of `text` and is drawn as the
 * link; each action is a small secondary button after the sentence.
 */
function lineRow(f) {
    const row = document.createElement('div');
    row.className = 'az-pop-help axis-agg-line';
    row.dataset.field = f.key || 'line';
    const link = f.link && f.text.includes(f.link.text) ? f.link : null;
    const [before, after] = link ? f.text.split(link.text) : [f.text, ''];
    const text = document.createElement('span');
    text.className = 'axis-agg-line__text';
    text.append(before);
    if (link) {
        const a = document.createElement('button');
        a.type = 'button';
        a.className = 'btn btn-sm btn-link axis-agg-link';
        a.textContent = link.text;
        if (link.title) a.title = link.title;
        a.addEventListener('click', () => { if (link.run) link.run(); });
        text.append(a, after);
    }
    row.append(text);
    for (const act of f.actions || []) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-sm btn-link axis-agg-action';
        b.dataset.action = act.id;
        b.textContent = act.text;
        b.addEventListener('click', () => { if (act.run) act.run(); });
        row.append(' ', b);
    }
    return row;
}

/** A number box under the entries: its label, the box, a change or Enter hands the text on. */
function fieldRow(f, onField) {
    const row = document.createElement('div');
    row.className = 'az-pop-field axis-agg-field';
    const name = document.createElement('span');
    name.className = 'az-pop-field__label';
    name.textContent = f.label;
    const input = document.createElement('input');
    input.type = 'number';
    input.step = 'any';
    input.min = '0';
    input.className = 'form-control form-control-sm az-pop-num';
    input.dataset.field = f.key;
    input.value = f.value;
    input.placeholder = f.placeholder || '';
    input.title = f.title || '';
    input.setAttribute('aria-label', f.label);
    // the pop-over is a menu: the arrow keys inside a box belong to the box, and Escape first ends an edit
    input.dataset.azOwnEscape = '';
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); if (onField) onField(f.key, input.value); }
        else if (e.key === 'Escape') {
            // a box that was opened by an action goes back to its line (nothing sent); any other ends the edit, and the next Escape closes the menu
            if (f.cancel) { e.preventDefault(); e.stopPropagation(); f.cancel(); } else { input.value = f.value; input.blur(); }
        }
        else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) e.stopPropagation();
    });
    input.addEventListener('change', () => { if (onField) onField(f.key, input.value); });
    // leaving an empty box that an action opened returns to the line
    if (f.cancel) input.addEventListener('blur', () => { if (input.value === '' && input.isConnected) f.cancel(); });
    row.append(name, input);
    if (f.focus) setTimeout(() => { if (input.isConnected) input.focus(); }, 0);
    return row;
}

/** The delays of the flyout: a pointer must rest 300 ms, a touch must stay 500 ms. */
const TIP_DELAYS = Object.freeze({ hover: 300, press: 500 });

const defaultTimers = () => ({ set: (fn, ms) => globalThis.setTimeout(fn, ms), clear: (id) => globalThis.clearTimeout(id) });

let tipSerial = 0;

/**
 * @param {Object} options
 * @param {string|(() => string)} options.label - what is chosen: "Aggregation" (a function when a set's name is in it)
 * @param {string} [options.axis] - copied to `data-axis` (a test hook)
 * @param {() => ({options: Array<Object>, chosen: string}|null)} options.methods
 * @param {(value: string) => void} options.onPick
 * @param {() => Array<Object>} [options.fields] - number boxes `{key, label, value, placeholder?, title?}` or lines `{kind: 'line', text, link?}`
 * @param {(key: string, text: string) => void} [options.onField]
 * @param {() => string} [options.suffix]
 * @param {() => boolean} [options.pressed]
 * @param {() => string} [options.note] - a sentence added to the button's title and name (what the rest of a difference is)
 * @param {'symbol'|'named'} [options.look]
 * @param {{set: Function, clear: Function}} [options.timers] - injectable, for tests
 * @param {Element|(() => Element)} [options.parent] - an element of the pop-over this menu is in: the menu opens beside it and the pop-over stays open
 * @returns {{button: HTMLButtonElement, update: () => void, repaintFields: () => void, destroy: () => void, flyout: () => (HTMLElement|null),
 *   isOpen: () => boolean, open: () => void}}
 */
export function createMethodMenu({ label, axis = '', methods, onPick, fields = null, onField = null, suffix = null, pressed = null, note = null,
    look = 'symbol', timers = defaultTimers(), parent = null }) {
    // a label may be a function: a set's name in it can change while the button stays
    const nameOf = () => (typeof label === 'function' ? label() : label);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = look === 'named' ? 'btn btn-sm btn-outline-secondary axis-agg-btn axis-agg-btn--named'
        : 'btn btn-sm btn-outline-secondary axis-agg-btn';
    button.dataset.axis = axis;
    const serial = ++tipSerial;

    // ------------------------------------------------------------------ the flyout
    let tip = null;                 // the flyout element while shown
    let tipFor = null;              // the element it describes
    let timer = null;
    let press = null;               // {timer, fired} of a touch
    let heldTitle = null;           // [element, title]: native titles are set aside while the flyout shows, so there is one tooltip
    const hidden = new Map();       // entry value -> the hidden description element
    let closedAt = 0;               // when the menu last closed: the focus it gives back to its button shows no flyout
    let byKeys = false;             // the focus moved by the arrow keys: only then does a focused entry open its flyout
    let fieldsHost = null;          // where the settings under the entries are drawn; repainted in place, the menu stays open
    let buttonDesc = null;          // the closed button's hidden description, in the document body (a sibling would change the row)

    const textOf = (o) => (o.definition ? [o.definition.short, o.definition.formula && `${o.definition.formula}.`, o.definition.notes].filter(Boolean).join(' ') : '');
    const stopTimer = () => { if (timer !== null) { timers.clear(timer); timer = null; } };

    function hideTip() {
        stopTimer();
        if (tip) { tip.remove(); tip = null; }
        if (heldTitle) { heldTitle[0].setAttribute('title', heldTitle[1]); heldTitle = null; }
        tipFor = null;
    }

    function place(target, beside) {
        const view = { w: document.documentElement.clientWidth, h: document.documentElement.clientHeight };
        const r = (beside || target).getBoundingClientRect();
        const t = tip.getBoundingClientRect();
        const t0 = target.getBoundingClientRect();
        let left;
        let top;
        if (beside) {
            left = r.right + 6;
            if (left + t.width > view.w - 4) left = Math.max(4, r.left - t.width - 6);
            top = t0.top;
        } else {
            left = r.left;
            top = r.bottom + 4;
        }
        tip.style.left = `${Math.max(4, Math.min(left, view.w - t.width - 4))}px`;
        tip.style.top = `${Math.max(4, Math.min(top, view.h - t.height - 4))}px`;
    }

    function showTip(target, o, beside) {
        if (!o || !o.definition) return;
        if (tipFor === target && tip) return;
        hideTip();
        tip = document.createElement('div');
        tip.className = 'az-method-tip';
        tip.setAttribute('role', 'tooltip');
        tip.id = `az-method-tip-${serial}`;
        const name = document.createElement('div');
        name.className = 'az-method-tip__name';
        name.textContent = o.name;
        const short = document.createElement('div');
        short.className = 'az-method-tip__short';
        short.textContent = o.definition.short;
        const formula = document.createElement('code');
        formula.className = 'az-method-tip__formula';
        formula.textContent = o.definition.formula;
        const notes = document.createElement('div');
        notes.className = 'az-method-tip__notes';
        notes.textContent = o.definition.notes;
        tip.append(name, short);
        if (o.definition.formula) tip.append(formula);
        if (o.definition.notes) tip.append(notes);
        if (o.title && !o.disabled) {
            const warn = document.createElement('div');
            warn.className = 'az-method-tip__warn';
            warn.textContent = o.title;
            tip.append(warn);
        }
        document.body.appendChild(tip);
        tipFor = target;
        const title = target.getAttribute('title');
        if (title) { heldTitle = [target, title]; target.removeAttribute('title'); }
        place(target, beside);
    }

    const later = (target, o, beside) => {
        stopTimer();
        timer = timers.set(() => { timer = null; if (target === button && popover.isOpen()) return; showTip(target, o, beside); }, TIP_DELAYS.hover);
    };

    // Escape closes the flyout first, then the menu (the pop-over's own listener is registered after this one, on the same node)
    function onEscape(e) {
        if (e.key !== 'Escape' || !tip) return;
        e.stopImmediatePropagation();
        e.preventDefault();
        hideTip();
    }

    // ------------------------------------------------------------------ the menu
    function paintFields() {
        if (!fieldsHost) return;
        fieldsHost.replaceChildren(...(fields ? fields() : []).map((f) => (f.kind === 'line' ? lineRow(f) : fieldRow(f, onField))));
    }
    const popover = createPopover({
        anchor: button, name: 'aggregation', title: nameOf(), menu: true, parent,
        render: (body) => {
            const held = methods();
            if (!held) return undefined;
            hidden.clear();
            let heading = null;
            for (const o of held.options) {
                if (o.heading && o.heading !== heading) {
                    heading = o.heading;
                    const title = document.createElement('div');
                    title.className = 'az-pop-section__title axis-agg-heading';
                    title.setAttribute('role', 'presentation');
                    title.textContent = heading;
                    body.append(title);
                }
                const item = document.createElement('button');
                item.type = 'button';
                item.className = 'axis-agg-item';
                item.setAttribute('role', 'menuitem');
                item.setAttribute('aria-checked', String(o.value === held.chosen));
                item.dataset.agg = o.value;
                item.disabled = !!o.disabled;
                item.title = o.title || '';
                const name = document.createElement('span');
                name.className = 'axis-agg-name';
                name.textContent = o.name;
                item.append(...(o.symbol ? [symbolSpan(o.symbol)] : []), name);
                if (o.disabled && o.title) {
                    const why = document.createElement('span');
                    why.className = 'axis-agg-why';
                    why.textContent = o.title;
                    item.append(why);
                }
                if (o.definition) {
                    const id = `az-method-desc-${serial}-${hidden.size}`;
                    const desc = document.createElement('span');
                    desc.className = 'visually-hidden';
                    desc.id = id;
                    desc.textContent = `${o.disabled && o.title ? `${o.title} ` : ''}${textOf(o)}`;
                    hidden.set(o.value, desc);
                    body.append(desc);
                    item.setAttribute('aria-describedby', id);
                    item.addEventListener('focus', () => { if (byKeys) showTip(item, o, body); });
                    item.addEventListener('blur', () => { if (tipFor === item) hideTip(); });
                    item.addEventListener('mouseenter', () => later(item, o, body));
                    item.addEventListener('mouseleave', () => { stopTimer(); if (tipFor === item) hideTip(); });
                    // touch: a long press shows the flyout and does not choose
                    item.addEventListener('pointerdown', (e) => {
                        if (e.pointerType !== 'touch') return;
                        press = { fired: false, timer: timers.set(() => { press.fired = true; showTip(item, o, body); }, TIP_DELAYS.press) };
                    });
                    const endPress = () => { if (press && press.timer !== null) { timers.clear(press.timer); press.timer = null; } };
                    item.addEventListener('pointerup', endPress);
                    item.addEventListener('pointercancel', endPress);
                }
                item.addEventListener('click', (e) => {
                    if (press && press.fired) { press = null; e.preventDefault(); e.stopPropagation(); return; }
                    press = null;
                    hideTip();
                    onPick(o.value);
                });
                body.append(item);
            }
            fieldsHost = document.createElement('div');
            fieldsHost.className = 'axis-agg-fields';
            body.append(fieldsHost);
            paintFields();
            byKeys = false;
            const onArrow = (e) => { if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) byKeys = true; };
            // typing a letter moves to the next entry that starts with it, as in a select
            const onType = (e) => {
                if (e.key.length !== 1 || e.ctrlKey || e.metaKey || e.altKey || e.target.closest('input, textarea')) return;
                const items = [...body.querySelectorAll('[role=menuitem].axis-agg-item')].filter((i) => !i.disabled);
                const at = items.indexOf(document.activeElement);
                const key = e.key.toLowerCase();
                const next = [...items.slice(at + 1), ...items.slice(0, at + 1)].find((i) => i.querySelector('.axis-agg-name').textContent.trim().toLowerCase().startsWith(key));
                if (!next) return;
                e.preventDefault();
                byKeys = true;
                next.focus();
            };
            body.addEventListener('keydown', onArrow, true);
            body.addEventListener('keydown', onType);
            document.addEventListener('keydown', onEscape, true);
            return () => { closedAt = Date.now(); document.removeEventListener('keydown', onEscape, true); body.removeEventListener('keydown', onArrow, true); body.removeEventListener('keydown', onType); hideTip(); fieldsHost = null; };
        }
    });

    function update() {
        const held = methods();
        const chosen = held && held.options.find((o) => o.value === held.chosen);
        const extra = suffix ? suffix() : '';
        if (look === 'named') {
            // the width is that of the widest entry, as a select's is, so choosing never moves the controls beside it: every name is
            // laid in the same grid cell, all but the chosen one invisible
            const named = document.createElement('span');
            named.className = 'axis-agg-named';
            const shown = document.createElement('span');
            shown.className = 'axis-agg-named__label';
            shown.textContent = chosen ? chosen.name : nameOf();
            named.append(shown);
            for (const o of held ? held.options : []) {
                const size = document.createElement('span');
                size.className = 'axis-agg-named__size';
                size.setAttribute('aria-hidden', 'true');
                size.textContent = o.name;
                named.append(size);
            }
            button.replaceChildren(named);
            button.dataset.value = chosen ? chosen.value : '';
        } else {
            button.replaceChildren(...(chosen ? [symbolSpan(chosen.symbol, 'axis-agg-sym axis-agg-sym--button')] : []));
        }
        if (chosen && extra) {
            const tail = document.createElement('span');
            tail.className = 'axis-agg-suffix';
            tail.textContent = extra;
            button.append(tail);
        }
        const said = note ? note() : '';
        const text = `${chosen ? `${nameOf()}: ${chosen.name}${extra ? ` ${extra}` : ''}` : nameOf()}${said ? `. ${said}` : ''}`;
        if (pressed) {
            const on = !!pressed();
            button.classList.toggle('active', on);
            button.setAttribute('aria-pressed', String(on));
        }
        button.title = text;
        button.setAttribute('aria-label', text);
        button.dataset.value = chosen ? chosen.value : '';
        // the closed button's own flyout: the chosen method's definition, on hover and focus
        if (chosen && chosen.definition) {
            const id = `az-method-btn-${serial}`;
            if (!buttonDesc) {
                buttonDesc = document.createElement('span');
                buttonDesc.className = 'visually-hidden';
                buttonDesc.id = id;
                document.body.appendChild(buttonDesc);
            }
            buttonDesc.textContent = textOf(chosen);
            button.setAttribute('aria-describedby', id);
        }
        button._chosen = chosen || null;
    }
    button.addEventListener('focus', () => { if (!popover.isOpen() && button._chosen && Date.now() - closedAt > 150) showTip(button, button._chosen, null); });
    button.addEventListener('blur', () => { if (tipFor === button) hideTip(); });
    button.addEventListener('mouseenter', () => { if (!popover.isOpen() && button._chosen) later(button, button._chosen, null); });
    button.addEventListener('mouseleave', () => { stopTimer(); if (tipFor === button) hideTip(); });
    button.addEventListener('click', () => { if (tipFor === button) hideTip(); });
    button.addEventListener('keydown', (e) => { if (e.key === 'Escape' && tip && tipFor === button) { e.stopPropagation(); hideTip(); } });
    update();
    return { button, update, repaintFields: paintFields, flyout: () => tip, isOpen: () => popover.isOpen(), open: () => popover.open(), destroy() { hideTip(); popover.destroy(); button.remove(); if (buttonDesc) buttonDesc.remove(); } };
}
