/**
 * Plotly's own words when it cannot create a WebGL context ("WebGL is not supported by your browser - visit
 * https://get.webgl.org", and a click anywhere on the plot opens that site in a new tab) are replaced by ours. After a graphics
 * error (the GPU ran out of memory, the driver reset) Chrome turns WebGL off for the tab: a reload does not bring it back, a new
 * tab does. The page says so and offers that tab; it never opens one by itself. Plotly puts a `.no-webgl` element into the
 * plot's container; one observer for the whole page catches it wherever a plot is drawn.
 */
const MESSAGE = 'The browser has turned off graphics for this tab after a graphics error. '
    + 'Open AnnZarro in a new tab to continue; your view link is kept.';

/** Replace Plotly's message in `box` (its `.no-webgl` element) with ours, once. @param {HTMLElement} box */
export function replaceNoWebGl(box) {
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
