/**
 * Plotly's own words when it cannot create a WebGL context ("WebGL is not supported by your browser - visit
 * https://get.webgl.org", and a click anywhere on the plot opens that site in a new tab) are replaced by ours. After a graphics
 * error (the GPU ran out of memory, the driver reset) Chrome turns WebGL off for the tab: a reload does not bring it back, a new
 * tab does. A browser that has no graphics at all looks the same from here, so the page names no cause: it says what to do and
 * offers that tab; it never opens one by itself. Plotly puts a `.no-webgl` element into the
 * plot's container; one observer for the whole page catches it wherever a plot is drawn.
 */
const MESSAGE = 'Graphics (WebGL) are off for this page, so this plot cannot be drawn. Open a new tab; if that does not help, '
    + 'turn on graphics acceleration in the browser\'s settings. Your view link is kept.';

/** Replace Plotly's message in `box` (its `.no-webgl` element) with ours, once. @param {HTMLElement} box */
function replaceNoWebGl(box) {
    if (!box || box.dataset.azWebglBlocked) return;
    box.dataset.azWebglBlocked = '1';
    box.onclick = null;
    box.style.cursor = 'default';
    box.setAttribute('role', 'alert');
    const text = document.createElement('p');
    text.className = 'webgl-blocked__text';
    text.textContent = MESSAGE;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-primary btn-sm webgl-blocked__open';
    button.textContent = 'Open in a new tab';
    button.addEventListener('click', (event) => {
        event.stopPropagation();
        window.open(window.location.href, '_blank', 'noopener');
    });
    const wrap = document.createElement('div');
    wrap.style.cssText = 'position:relative;top:50%;left:50%;width:70%;max-width:32em;transform:translate(-50%,-50%);'
        + 'text-align:center;font-size:14px;line-height:1.4';
    wrap.append(text, button);
    box.replaceChildren(wrap);
}

function scan(node) {
    if (!(node instanceof Element)) return;
    if (node.classList.contains('no-webgl')) replaceNoWebGl(node);
    else node.querySelectorAll('.no-webgl').forEach(replaceNoWebGl);
}

if (typeof MutationObserver === 'function' && typeof document !== 'undefined') {
    new MutationObserver((records) => {
        for (const record of records) record.addedNodes.forEach(scan);
    }).observe(document.documentElement, { childList: true, subtree: true });
}

/**
 * A lost context of a large plot came back (large-plot.js watchGpu): its placeholder says Redraw will work, and the plot is drawn
 * again on its own after a moment (the note is read first), only while the tab is shown. At most once per 20 s, so a plot that loses
 * its context again at once does not loop; then the note and the button stay.
 * @param {HTMLElement} plotContainer @param {{autoAt?: number}} state - the plot's watch state
 */
export function noteRestored(plotContainer, state) {
    const box = plotContainer.querySelector('.coverage-placeholder');
    if (!box || box.querySelector('.coverage-placeholder__restored')) return;
    const note = document.createElement('div');
    note.className = 'coverage-placeholder__restored';
    note.textContent = 'The graphics context is back; Redraw can draw the plot again.';
    box.appendChild(note);
    const now = Date.now();
    if (state.autoAt && now - state.autoAt < 20000) return;
    state.autoAt = now;
    setTimeout(() => {
        const still = plotContainer.querySelector('.coverage-placeholder__restored');
        const button = still && plotContainer.querySelector('.coverage-placeholder button[data-ps-action="redraw"]');
        if (button && !document.hidden) button.click();
    }, 1500);
}
