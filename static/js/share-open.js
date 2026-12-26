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
button.addEventListener('click', async () => {
    button.disabled = true;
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
        }
    } catch {
        said.textContent = 'AnnZarro did not answer. Try again.';
    }
    button.disabled = false;
});
