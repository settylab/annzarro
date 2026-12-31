/**
 * The hidden page an agent's drawing is made in, where this page hands it over as text (no sign-in): its policy names this page's own
 * address beside 'self', and nothing else in the document changes (static/js/agents/stage-host.js).
 *
 * Run:  node --test annzarro/tests/js/stage-host-policy.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { createStageHost } = await import('../../../static/js/agents/stage-host.js');

const POLICY = "default-src &#39;self&#39;; connect-src &#39;self&#39;; script-src &#39;self&#39; &#39;sha256-abc=&#39;; style-src &#39;self&#39; &#39;unsafe-inline&#39;; img-src &#39;self&#39; data: blob:; object-src &#39;none&#39;";
const document = (policy) => `<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy}"><meta name="annzarro-stage" content="1"></head><body>&#39;self&#39;</body></html>`;

/** What the frame is given on a page at `address`; `src` where it is sent there by its address. */
async function given(address, { headers = { 'X-Owner': 'k' }, sent = document(POLICY) } = {}) {
    const frame = { style: {}, dataset: {}, setAttribute() {}, remove() {} };
    const asked = [];
    let there = null;
    const put = new Promise((resolve) => { there = resolve; });
    const win = { location: new URL(address), setTimeout, clearTimeout, requestAnimationFrame: (f) => setTimeout(f, 1), cancelAnimationFrame: clearTimeout,
        document: { createElement: () => frame, body: { appendChild: () => there() } } };
    const host = createStageHost({ appUrl: (path) => path, headers: () => headers, win, fetchFn: async (url) => { asked.push(url); return new Response(sent); } });
    const opened = host.open({ id: 'one', dataset: 'a.zarr' });
    opened.catch(() => {});
    await put;
    host.close();
    await assert.rejects(opened);
    return { ...frame, asked };
}

test("the page's own address stands beside every 'self' of the policy, whatever it is called", async () => {
    for (const [address, origin] of [['http://127.0.0.1:8765/?view=1#x', 'http://127.0.0.1:8765'], ['http://my-machine/', 'http://my-machine'],
        ['http://localhost:18765/', 'http://localhost:18765'], ['https://lab.example.org/annzarro/', 'https://lab.example.org'],
        ['https://lab.example.org:8443/a/b', 'https://lab.example.org:8443'], ['HTTPS://Lab.Example.ORG/', 'https://lab.example.org']]) {
        const { srcdoc } = await given(address);
        const base = `<base href="${origin}/">`;
        const named = POLICY.replaceAll('&#39;self&#39;', `&#39;self&#39; ${origin}`);
        assert.equal(srcdoc, document(named).replace('<head>', `<head>${base}`), 'the policy and the base, and not a letter more');
    }
});

test('no part of the address but where the page is comes into the policy', async () => {
    const { srcdoc } = await given("http://localhost:8765/a;script-src *?x='unsafe-inline'#https://elsewhere.example");
    const policy = /http-equiv="Content-Security-Policy" content="([^"]*)"/.exec(srcdoc)[1];
    assert.equal(policy, POLICY.replaceAll('&#39;self&#39;', '&#39;self&#39; http://localhost:8765'));
});

test('an address a policy cannot name is left out, and the document stays as it was sent', async () => {
    for (const address of ['http://[::1]:8765/', 'http://my_machine:8765/']) {
        const { srcdoc } = await given(address);
        assert.equal(srcdoc.replace(/<base href="[^"]*">/, ''), document(POLICY), address);
    }
});

test("a policy that holds no 'self' and a text without the tag stay as they were sent, to the letter", async () => {
    const none = document("default-src &#39;none&#39;; img-src data:"), untagged = '<!DOCTYPE html><html><head><title>&#39;self&#39;</title></head><body></body></html>';
    for (const sent of [none, untagged]) {
        const { srcdoc } = await given('http://127.0.0.1:8765/', { sent });
        assert.equal(srcdoc, sent.replace('<head>', '<head><base href="http://127.0.0.1:8765/">'));
    }
});

test('with sign-in the frame goes to the address, and nothing is rewritten', async () => {
    const frame = await given('https://lab.example.org/', { headers: {} });
    assert.equal(frame.srcdoc, undefined);
    assert.match(frame.src, /agent\/stage\?dataset_path=a\.zarr$/);
    assert.deepEqual(frame.asked, []);
});
