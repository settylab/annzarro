// The element of a panel's status strip (utils/panel-surface.js draws what is in it): a leaf, so that file stays as long as it was.

/**
 * A strip element for this anchor, placed right after it (a body for what is drawn, a live region of its own). `reserved`: the
 * empty strip a panel's markup holds from the start (plot-utilities/panel-ui-make.js): it is taken over, not made again.
 */
export function makeStrip(anchor, key, reserved = null) {
    const el = reserved || document.createElement('div');
    if (!reserved) {
        el.dataset.coverageFor = key;
        const parent = anchor.parentNode;
        parent.insertBefore(el, parent.children[Array.from(parent.children).indexOf(anchor) + 1] || null);
    }
    // what is drawn (rewritten as the state changes) lays out as the strip's own children (display: contents)
    const body = document.createElement('div');
    body.className = 'ps-body';
    body.setAttribute('style', 'display: contents');
    el.appendChild(body);
    el._body = body;
    // what a screen reader hears of the strip: a live region of its own in it, kept for the panel's life (a live region that
    // is replaced is not heard), which says the strip's state but not its quiet tags (a large plot's preview and hold, which
    // change on every pan: gesture-lod-host.js). The strip itself is not live, nor is what is drawn
    const said = document.createElement('span');
    said.className = 'ps-said';
    said.setAttribute('role', 'status');
    said.setAttribute('aria-live', 'polite');
    said.setAttribute('style', 'position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0');
    el.appendChild(said);
    el._said = said;
    return el;
}
