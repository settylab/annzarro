/**
 * The page a share link leads to: the token behind the # leaves the address at once and is sent only when the button is pressed. The view that came
 * with the link goes on in the address, as with any link.
 */
const button = document.getElementById('share-open');
const said = document.getElementById('share-said');
const root = button.dataset.root;
const [token, mark] = location.hash.slice(1).split('.');
document.getElementById('share-once').hidden = mark !== '1';
location.replace('#');          // in place of the entry that has the token, without loading the page again
let instead = false;            // whether this browser gives up the shared dataset it has open
/** Chosen: how long the button takes no press once it is seen or says something new, so that one meant for what was there before opens nothing. */
const REST_MS = 600;
let resting = 0, asking = false, focused = false;
function rest() {
    if (!resting && !asking) focused = document.activeElement === button;           // a button that takes no press loses the focus
    const turn = ++resting;
    button.disabled = true;
    // the first frame is drawn only once the page is in sight
    requestAnimationFrame(() => setTimeout(() => {
        if (turn !== resting) return;
        resting = 0;
        button.disabled = asking;
        if (focused) button.focus();
    }, REST_MS));
}
document.addEventListener('visibilitychange', rest);
window.addEventListener('focus', rest);         // a window that lay over a part of the page has closed
rest();
button.addEventListener('click', async () => {
    focused = document.activeElement === button;
    button.disabled = asking = true;
    try {
        const reply = await globalThis.fetch(`${root}/api/v1/share/open`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(instead ? { token, instead } : { token }) });
        const answer = await reply.json();
        if (reply.ok) {
            const came = await globalThis.fetch(`${root}/api/v1/share/view`, { cache: 'no-store' });
            const { view } = came.ok ? await came.json() : {};
            const { buildDeepLinkUrl, encodeViewPayload } = await import('./utils/deeplink.js');        // not before: it asks for the settings
            location.replace(view ? buildDeepLinkUrl(`${location.origin}${root}/`, answer.dataset, await encodeViewPayload(view))
                : `${root}/?dataset_path=${encodeURIComponent(answer.dataset)}`);
        } else {
            said.textContent = answer.error;
            instead = answer.reason === 'another_open';
            button.textContent = instead ? 'Open this one instead' : 'Open the dataset';
            if (instead) rest();
        }
    } catch {
        said.textContent = 'AnnZarro did not answer. Try again.';
    }
    asking = false;
    button.disabled = resting > 0;
    if (focused) button.focus();
});
