/** The desktop app's "Open file or folder…" button(s) of the dataset browser. */

/**
 * One "Open file or folder..." button, or on Windows and Linux one per kind (the system has no dialog for both).
 * @param {Object} o
 * @param {HTMLElement} o.button - the button the template has; `buttons` starts as [button], extra ones are added after it
 * @param {HTMLElement[]} o.buttons - the buttons made so far (changed in place)
 * @param {Object} o.services - `nativeOpen`, `nativeKinds` (see utils/dataset-browser.js)
 * @param {(which: string|undefined) => void} o.click - what a button does
 */
export function configureNative({ button, buttons, services, click }) {
    button.hidden = !services.nativeOpen;
    for (const extra of buttons.slice(1)) extra.remove();
    buttons.length = 1;
    if (!services.nativeOpen) return;
    const kinds = services.nativeKinds || [undefined];
    if (kinds.length === 1) {
        button.dataset.which = '';
        button.innerHTML = '<i class="fas fa-folder-open" aria-hidden="true"></i> Open file or folder&hellip;';
        return;
    }
    const labels = { h5ad: 'Open .h5ad File…', zarr: 'Open .zarr Folder…' };
    kinds.forEach((kind, i) => {
        let b = button;
        if (i > 0) {
            b = button.cloneNode(true);
            b.id = `dsb-open-native-${kind}`;
            b.addEventListener('click', () => click(kind));
            button.after(b);
            buttons.push(b);
        }
        b.dataset.which = kind;
        b.innerHTML = `<i class="fas fa-folder-open" aria-hidden="true"></i> ${labels[kind]}`;
        b.classList.toggle('me-2', true);
    });
}
