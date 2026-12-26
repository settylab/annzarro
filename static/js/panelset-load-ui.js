/**
 * The Load buttons of a panel set: one highlighted "Load" and small icon
 * buttons for its ablations (utils/panelset-load.js says what each does).
 * The Load dialog's cards, an uploaded file's card and the welcome list's
 * items all draw them here, so they look and behave the same.
 */
import { hw } from './utils/host-words.js';
import { loadChoices, describeStatus, describeStyle, MODE_ICONS, slotsFor } from './utils/panelset-load.js';
import { currentCardTexts } from './utils/place-facts.js';
import { VOCABULARY } from './utils/vocabulary.js';
import { createPopover } from './ui/popover.js';
import './utils/tooltip-return.js';

const TIP = { trigger: 'hover focus', container: 'body', placement: 'top', customClass: 'load-tip',
    delay: { show: 250, hide: 0 } };

/**
 * A hover tooltip on `el` (Bootstrap's, so it also shows on a disabled
 * button and can be seen in a screenshot). `data-tip` keeps the text.
 */
export function setTip(el, text) {
    el.dataset.tip = text;
    el.setAttribute('aria-label', text);
    el.removeAttribute('title');
    const bs = window.bootstrap;
    if (!bs || !bs.Tooltip) { el.title = text; return; }
    const old = bs.Tooltip.getInstance(el);
    if (old) old.dispose();
    el.setAttribute('data-bs-title', text);
    new bs.Tooltip(el, TIP);
}

/** Remove every Load tooltip still on screen (its button was clicked or left the page). */
export function clearTips() {
    document.querySelectorAll('.tooltip.load-tip').forEach(t => t.remove());
}

/** Drop the tooltips of a card's buttons, pending ones too (a delayed show would draw a
 *  tooltip for a button that is gone or hidden). They come back with `restoreTips`. */
function suspendTips(root) {
    const bs = window.bootstrap;
    if (bs && bs.Tooltip) {
        root.querySelectorAll('[data-tip]').forEach(el => { const t = bs.Tooltip.getInstance(el); if (t) t.dispose(); });
    }
    clearTips();
}

function restoreTips(root) {
    root.querySelectorAll('[data-tip]').forEach(el => setTip(el, el.dataset.tip));
}

/** Withdraw an element's tooltip (before it is removed or clicked). */
export function hideTip(el) {
    const bs = window.bootstrap;
    const tip = bs && bs.Tooltip && bs.Tooltip.getInstance(el);
    if (tip) tip.hide();
}

function iconButton(mode, icon) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `btn btn-sm btn-outline-secondary load-icon-btn session-load-${mode}`;
    b.dataset.mode = mode;
    b.innerHTML = `<i class="fas ${icon}" aria-hidden="true"></i>`;
    return b;
}

/**
 * The status badge element for a card ("available here" / "not found here").
 * @returns {{el: HTMLElement, update: (status: Object|null) => void}}
 */
export function createDatasetBadge() {
    const el = document.createElement('span');
    el.className = 'session-dataset-badge';
    el.hidden = true;
    const update = (status) => {
        const d = describeStatus(status);
        el.hidden = !d.text;
        el.textContent = d.text;
        el.dataset.state = d.state;
        if (d.text) setTip(el, d.title);
    };
    return { el, update };
}

/**
 * The badge of a set that brings a default style with its panels (hidden for any other).
 * @returns {{el: HTMLElement, update: (status: Object|null) => void}}
 */
export function createStyleBadge() {
    const el = document.createElement('span');
    el.className = 'session-style-badge';
    el.dataset.state = 'style';
    el.hidden = true;
    const update = (status) => {
        const d = describeStyle(status);
        el.hidden = !d;
        el.textContent = d ? d.text : '';
        if (d) setTip(el, d.title);
    };
    return { el, update };
}

/**
 * Build the buttons.
 * @param {{compact?: boolean, getCurrent?: () => {hasCurrent: boolean, currentName: string},
 *          onLoad: (mode: string) => Promise<void>|void, pageReady?: () => (Promise|null),
 *          download?: () => Promise<void>|void}} opts
 *   download: when given, a last icon button writes the set as a file (it loads nothing: it needs no dataset or
 *   page, and shows its own failure).
 *   onLoad gets the mode of the button clicked (the primary's current one for "Load").
 *   pageReady: a promise while the page is still starting (SessionManager.whenReady), null once it has; a
 *   click meanwhile shows "Loading…" on the buttons and loads when the page is ready.
 *   getCurrent says whether a dataset is open now: asked whenever the buttons
 *   are shown or used (the welcome list is drawn before the first dataset opens).
 * @returns {{el: HTMLElement, update: (status: Object) => void,
 *            setReady: (promise: Promise) => void, setBusy: (busy: boolean) => void}}
 */
export function createLoadActions({ compact = false, getCurrent = () => ({}), onLoad, pageReady = () => null, download = null,
    kind = 'server', texts = null, remove = null, save = null }) {
    const words = texts || currentCardTexts();
    const slots = slotsFor(kind, words);
    const el = document.createElement('div');
    el.className = 'load-actions' + (compact ? ' load-actions-compact' : '');
    el.dataset.kind = kind;
    const primary = document.createElement('button');
    primary.type = 'button';
    primary.className = 'btn btn-primary btn-sm session-load';
    primary.dataset.mode = 'full';
    primary.textContent = 'Load';
    el.appendChild(primary);
    // Slots 2 to 5, one cell each: an action that does not apply leaves its cell empty, so the icons of every card line up
    const icons = document.createElement('div');
    icons.className = 'load-icons';
    const cells = [2, 3, 4, 5].map((n) => {
        const cell = document.createElement('span');
        cell.className = 'load-slot';
        cell.dataset.slot = String(n);
        const action = slots[n - 1].action;
        if (action) cell.dataset.action = action;
        icons.appendChild(cell);
        return cell;
    });
    const buttons = {};
    for (const mode of ['current', 'choose', 'copy']) {
        buttons[mode] = iconButton(mode, MODE_ICONS[mode]);
        cells[0].appendChild(buttons[mode]);
    }
    buttons.add = iconButton('add', MODE_ICONS.add);
    cells[1].appendChild(buttons.add);
    // the old name of "Add to closed panels", kept for scripts that find it
    buttons.add.classList.add('session-add-closed');
    // Copy to this server: only the cards of the sets in the dataset have it (slot 2 there; loadChoices says so)
    buttons.copy.hidden = true;
    // Download: the set as a file (it is no way to load, so loadChoices knows nothing of it). An uploaded set, not stored
    // anywhere yet, has Save in its place.
    let saver = null;
    const fileAction = kind === 'upload' ? save : download;
    if (fileAction) {
        const isSave = kind === 'upload';
        saver = iconButton(isSave ? 'save' : 'download', isSave ? MODE_ICONS.save : MODE_ICONS.download);
        saver.classList.add(isSave ? 'session-save-upload' : 'session-export');
        setTip(saver, slots[3].tooltip);
        saver.setAttribute('aria-label', slots[3].label);
        saver.addEventListener('click', async (e) => {
            e.stopPropagation();
            hideTip(saver);
            await fileAction();
        });
        cells[2].appendChild(saver);
    }
    if (remove) cells[3].appendChild(remove);      // Delete, a lock saying why not, or Forget
    el.appendChild(icons);

    let ready = Promise.resolve();
    let busy = false;
    let last = null;
    let lastCurrent = '';

    const update = (status) => {
        last = status;
        const current = getCurrent();
        lastCurrent = JSON.stringify(current);
        const choices = loadChoices({ ...(status || {}), ...current, copyTexts: { label: words.copyLabel, title: words.copyTooltip } });
        primary.dataset.mode = choices.primary.mode;
        primary.textContent = choices.primary.label;
        setTip(primary, choices.primary.title);
        primary.removeAttribute('aria-label');   // the visible label is its name
        buttons.copy.hidden = true;
        for (const a of choices.actions) {
            const b = buttons[a.mode];
            if (!b) continue;
            b.hidden = !a.visible;
            b.setAttribute('aria-disabled', a.enabled ? 'false' : 'true');
            b.classList.toggle('load-off', !a.enabled);
            setTip(b, a.title);
        }
        el.dataset.status = status ? 'ready' : 'pending';
    };
    // what is open may have changed since the buttons were drawn
    let suspended = false;
    const refresh = () => {
        if (last && !busy && JSON.stringify(getCurrent()) !== lastCurrent) update(last);
    };
    // tooltips dropped while a load ran come back when the pointer returns
    const back = () => {
        if (suspended) { suspended = false; restoreTips(el); }
        refresh();
    };
    el.addEventListener('mouseenter', back);
    el.addEventListener('focusin', back);
    const onDataset = () => {
        if (!el.isConnected) {
            document.removeEventListener('datasetChanged', onDataset);
            document.removeEventListener('datasetCleared', onDataset);
            return;
        }
        refresh();
    };
    document.addEventListener('datasetChanged', onDataset);
    document.addEventListener('datasetCleared', onDataset);

    const setDisabled = (value) => { [primary, ...Object.values(buttons), ...(saver ? [saver] : [])].forEach(b => { b.disabled = value; }); };
    const click = async (button, fixedMode) => {
        if (busy) return;
        hideTip(button);
        // the page is still starting: say so on the button and load once it can be applied
        const starting = pageReady();
        if (starting) {
            busy = true;
            setDisabled(true);
            const label = primary.textContent;
            primary.textContent = VOCABULARY.progress.loading;
            el.setAttribute('aria-busy', 'true');
            el.dataset.waiting = 'page';
            try { await starting; } finally {
                busy = false;
                setDisabled(false);
                el.removeAttribute('aria-busy');
                delete el.dataset.waiting;
                primary.textContent = label;
                if (last) update(last);
            }
        }
        // a click while the dataset is still being looked for waits for the answer
        await ready;
        refresh();
        const mode = fixedMode || primary.dataset.mode;
        // an icon that does not apply (its tooltip says why) does nothing
        if (fixedMode && button.getAttribute('aria-disabled') === 'true') return;
        // the mouse stays over a button that is disabled or gone while this loads
        suspendTips(el);
        suspended = true;
        try {
            await onLoad(mode);
        } finally {
            clearTips();
        }
    };
    primary.addEventListener('click', (e) => { e.stopPropagation(); click(primary, null); });
    for (const mode of Object.keys(buttons)) {
        buttons[mode].addEventListener('click', (e) => { e.stopPropagation(); click(buttons[mode], mode); });
    }
    update(null);

    return {
        el, update,
        setReady: (promise) => { ready = Promise.resolve(promise).catch(() => {}); },
        setBusy: (value) => {
            busy = value;
            el.classList.toggle('is-busy', value);
            setDisabled(value);
        }
    };
}

/**
 * The help ("?") popover: the three ways to load.
 * @returns {HTMLElement} the HTML of its body
 */
function helpContent() {
    const wrap = document.createElement('div');
    wrap.className = 'load-help';
    wrap.innerHTML = `
        <ul class="load-help-list">
            <li><span class="btn btn-primary btn-sm load-help-load">Load</span>
                <span><b>Load</b> switches to the set's dataset and opens the panels that were open when
                it was saved, in their layout, as a share link would. Panels it replaces stay in the
                closed list.</span></li>
            <li><span class="btn btn-outline-secondary btn-sm load-icon-btn"><i class="fas ${MODE_ICONS.current}"></i></span>
                <span><b>Load on the current dataset</b> does the same on the dataset that is open.</span></li>
            <li><span class="btn btn-outline-secondary btn-sm load-icon-btn"><i class="fas ${MODE_ICONS.add}"></i></span>
                <span><b>Add panels closed</b> only adds the set's panels to the closed list; the dataset
                and the open panels stay.</span></li>
            <li><span class="btn btn-outline-secondary btn-sm load-icon-btn"><i class="fas ${MODE_ICONS.download}"></i></span>
                <span><b>Download</b> writes the set as a file, without opening it.</span></li>
        </ul>
        <p><span class="session-style-badge" data-state="style">Style</span> means the set
        brings a style for plots on Default. It applies only when the set is loaded with its panels open
        (<b>Load</b> or <b>Load on the current dataset</b>), not with <b>Add panels closed</b>.
        <span class="session-dataset-badge" data-state="style">Style only</span> is a set with no panels and no
        dataset: its single <b>Apply style</b> button makes the style the session default.</p>
        <p><span class="session-dataset-badge" data-state="missing">not found here</span> means the set's dataset
        is not ${hw.onHere}: Load then uses the open dataset, and <i class="fas ${MODE_ICONS.choose}"></i>
        <b>Choose dataset</b> takes another.</p>`;
    return wrap;
}

let _help = null;

/**
 * Show or hide the "?" in the dialog's header (the Load dialog only). Its help is the shared pop-over (ui/popover.js): hovering the
 * "?" shows it, a click pins it (another click, the Esc key, a click elsewhere or closing the dialog hides it).
 * @param {boolean} show
 */
export function setLoadHelp(show) {
    const button = document.getElementById('session-help-btn');
    if (!button) return;
    button.hidden = !show;
    if (!show) { if (_help) _help.close('api'); return; }
    if (_help) return;
    let pinned = false;
    _help = createPopover({ anchor: button, name: 'load-help', title: 'What the Load buttons do', wide: true, trigger: 'manual',
        within: () => button.closest('.modal'),
        render: (body, ctl) => { ctl.surface.classList.add('load-help-popover'); body.appendChild(helpContent()); },
        onClose: () => { pinned = false; } });
    const open = () => { if (!_help.isOpen()) _help.open(); };
    button.addEventListener('mouseenter', open);
    button.addEventListener('mouseleave', () => { if (!pinned) _help.close('other'); });
    button.addEventListener('click', () => {
        pinned = !pinned;
        if (pinned) open(); else _help.close('anchor');
    });
    const modal = document.getElementById('session-modal');
    modal.addEventListener('hidden.bs.modal', () => _help.close('api'));
    modal.addEventListener('hide.bs.modal', clearTips);
}
