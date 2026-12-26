/** The page a share link leads to: the token behind the # leaves the address at once and is sent only when the button is pressed. */
(function () {
    const button = document.getElementById('share-open');
    const said = document.getElementById('share-said');
    const root = button.dataset.root;
    const token = location.hash.slice(1);
    location.replace('#');          // in place of the entry that has the token, without loading the page again
    button.addEventListener('click', async () => {
        button.disabled = true;
        try {
            const reply = await globalThis.fetch(`${root}/api/v1/share/open`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) });
            const answer = await reply.json();
            if (reply.ok) location.replace(`${root}/?dataset_path=${encodeURIComponent(answer.dataset)}`);
            else said.textContent = answer.error;
        } catch (_) {
            said.textContent = 'AnnZarro did not answer. Try again.';
        }
        button.disabled = false;
    });
}());
