/**
 * Draw markup again in place: what is there already and still wanted stays the same element, with its new words and attributes. A
 * press that began on a button before its panel's words changed then ends on that button, and the focus stays on it
 * (utils/panel-surface.js: a panel's strip, a notice over its plot). And a pop-over that is pressed on keeps its width until the press
 * ends (`--ps-held`, styles.css): it hangs at its right edge, and a longer text would carry the button away from under the pointer.
 */

/** What tells an element from its siblings: its first class, and a tag or a pop-over by its name, a button by its name and its words (another word is another button), a list of names by the names. */
function keyOf(node) {
    if (node.nodeType !== 1) return node.nodeType;
    const { tag, pop, psAction } = node.dataset;
    const words = psAction ? node.textContent : isNames(node) ? node.querySelector('ul').textContent : '';
    return [node.tagName, node.classList[0], tag, pop, psAction, words].join('|');
}

const isNames = (node) => node.classList.contains('ps-names');

function fit(box, next) {
    let at = box.firstChild;
    for (const want of [...next.childNodes]) {
        const key = keyOf(want);
        let kept = at;
        while (kept && keyOf(kept) !== key) kept = kept.nextSibling;
        if (!kept) { box.insertBefore(want, at); continue; }
        while (at !== kept) { const gone = at; at = at.nextSibling; gone.remove(); }
        at = kept.nextSibling;
        if (kept.nodeType !== 1) { if (kept.data !== want.data) kept.data = want.data; continue; }
        if (isNames(kept)) continue;      // the same names: their search and what it found stay
        for (const { name } of [...kept.attributes]) if (!want.hasAttribute(name)) kept.removeAttribute(name);
        for (const { name, value } of want.attributes) if (kept.getAttribute(name) !== value) kept.setAttribute(name, value);
        if (kept.type === 'checkbox') kept.checked = want.checked;
        fit(kept, want);
    }
    while (at) { const gone = at; at = at.nextSibling; gone.remove(); }
}

/** @param {HTMLElement} el @param {string} html - escaped by who wrote it */
export function repaint(el, html) {
    if (!el.firstElementChild) { el.innerHTML = html; return; }
    const next = el.cloneNode(false);
    next.innerHTML = html;
    fit(el, next);
}

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    let held = null, ends = null;
    const letGo = () => { clearTimeout(ends); if (held) held.style.removeProperty('--ps-held'); held = null; };
    document.addEventListener('pointerdown', (e) => {
        letGo();
        held = e.target.closest ? e.target.closest('.plot-status .ps-pop')?.parentElement : null;
        if (held) held.style.setProperty('--ps-held', `${Math.ceil(e.target.closest('.ps-pop').getBoundingClientRect().width)}px`);
    }, true);
    for (const end of ['pointerup', 'pointercancel']) document.addEventListener(end, () => { ends = setTimeout(letGo, 50); }, true);      // after the click, also a touch's
}
