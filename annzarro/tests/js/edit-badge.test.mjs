/**
 * The badge of a plot an edit is on its way to (static/js/utils/host-binding.js): its time counts from the edit, not from the
 * last of the steps the edit goes through (a grouping's pause and answer, then the plot's own), and it goes when the plot has its
 * new values or will not get any.
 *
 * Run:  node --test annzarro/tests/js/edit-badge.test.mjs
 */
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';

globalThis.document = { createElement: () => null, addEventListener() {} };
const { createHostBinding } = await import('../../../static/js/utils/host-binding.js');
const { createDerivedSources } = await import('../../../static/js/utils/derived-sources.js');
const { registerReferences, setReferenceHost } = await import('../../../static/js/utils/panel-references.js');
const { beginWork } = await import('../../../static/js/utils/settle-bus.js');
const { renderCoverageNotice } = await import('../../../static/js/utils/panel-surface.js');
const { Coverage } = await import('../../../static/js/utils/coverage.js');

const panels = { T: [], G: ['T'], P: ['G'], OTHER: [] };
registerReferences('edit-badge', (config) => config.reads.map((id) => ({ id, via: 'partitioning', get() {}, set() {} })));
setReferenceHost({ panel: (id) => (panels[id] ? { type: 'edit-badge', config: { reads: panels[id] } } : null), ids: () => Object.keys(panels) });

/** An element with a strip that only remembers its attributes and children: what the badge needs of a drawn plot. */
class El {
    constructor() { this.children = []; this.attributes = {}; this.dataset = {}; this.style = {}; this.innerHTML = ''; this.parentNode = null; this.className = '';
        const names = () => this.className.split(' ').filter(Boolean);
        this.classList = { add: (...c) => { this.className = [...new Set([...names(), ...c])].join(' '); },
            remove: (...c) => { this.className = names().filter((x) => !c.includes(x)).join(' '); }, contains: (c) => names().includes(c) }; }
    get ownerDocument() { return globalThis.document; }
    appendChild(e) { this.children.push(e); e.parentNode = this; return e; }
    insertBefore(e, ref) { const i = this.children.indexOf(ref); this.children.splice(i < 0 ? this.children.length : i, 0, e); e.parentNode = this; return e; }
    removeChild(e) { this.children.splice(this.children.indexOf(e), 1); }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    setAttribute(k, v) { if (k === 'class') this.className = String(v); else this.attributes[k] = String(v); }
    getAttribute(k) { return k === 'class' ? this.className : this.attributes[k] ?? null; }
    removeAttribute(k) { delete this.attributes[k]; }
    hasAttribute(k) { return k in this.attributes; }
    querySelector() { return null; }
}

/** A plot P that reads a grouping G, which reads a table T: each a source with its own pause; the server answers when told to. */
function page() {
    globalThis.document = { createElement: () => new El(), createTextNode: (textContent) => ({ textContent }), addEventListener() {} };
    const panel = new El(), host = new El();
    Object.assign(host, { id: 'plot-container-P', isConnected: true, _fullLayout: {}, data: [{}] });
    panel.appendChild(host);
    renderCoverageNotice(host, Coverage.complete(5, 'cells'), 'cells', { persistent: true });      // a plot's strip is always there
    const versions = { G: 0, P: 0 }, states = new Map(), told = [];
    const set = (key, state) => { states.set(key, { state, ...(state === 'ready' ? { values: [key], header: {} } : {}) }); for (const fn of told) fn(key); };
    const sources = createDerivedSources({
        store: { on: (fn) => told.push(fn), snapshot: (key) => states.get(key) || { state: 'computing' }, attach() {}, detach() {}, poke() {} },
        sources: { get: (id) => (id in versions ? { title: id, recipe: () => ({ id, v: versions[id] }) } : null) },
        context: () => ({ dataset: 'd', subset: null, cells: 1 }),
        variantOf: (recipe) => ({ recipe, hash: `${recipe.id}${recipe.v}` }), editHashOf: (r) => `${r.id}${r.v}`, keyOf: ({ hash }) => hash
    });
    const binding = createHostBinding({ id: `edit-badge-${Math.random()}`, matches: () => true, describe: () => null,
        open: (h, role, setting, onChange) => ({ handle: sources.watch('P', { consumer: { kind: 'plot', role, panelId: 'P', host: h }, onChange: (snap) => { h.shows = snap.shownKey; onChange(snap); } }) }) });
    set('G0', 'ready'); set('P0', 'ready');
    // the plot's own request follows its grouping's answer, as in utils/group-sources.js
    const hold = sources.watch('G', { consumer: { kind: 'grouping', panelId: 'P' }, onChange: (snap) => {
        if (snap.state === 'ready' && snap.shownKey === `G${versions.G}` && versions.P !== versions.G) { versions.P = versions.G; sources.sourceChanged('P'); } } });
    hold.read();
    const rec = binding.recordFor(host, 'panel', {});
    rec.handle.read();
    return { host, set, sources, rec, edit: (id) => { if (id in versions) versions[id]++; sources.sourceChanged(id); },
        tag: () => { const strip = panel.children.find((c) => c.className.includes('plot-status')); const m = strip && /data-tag="wait"[^>]*>([^<]*)</.exec(strip._body.innerHTML); return m ? m[1] : null; },
        end() { rec.handle.release(); hold.release(); host.isConnected = false; mock.timers.tick(5000); } };
}

const run = (name, fn) => test(name, () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    const p = page();
    try { fn(p, (ms) => mock.timers.tick(ms)); } finally { p.end(); mock.timers.reset(); }
});

run('an edit that goes through two pauses has its badge 600 ms after the edit, and it goes with the answer', (p, tick) => {
    p.edit('G');
    tick(350);
    p.set('G1', 'ready');          // the grouping's answer: the plot's own pause begins
    tick(249);
    assert.equal(p.tag(), null, 'nothing before 600 ms');
    tick(1);
    assert.equal(p.tag(), 'Updating…', 'in the second pause already');
    tick(100);
    assert.equal(p.tag(), 'Updating…', 'and through to the plot\'s own request');
    p.set('P1', 'ready');
    tick(200);
    assert.equal(p.tag(), null);
});

run('an edit answered within 600 ms shows no badge, then or later', (p, tick) => {
    p.edit('P');
    tick(350);
    p.set('P1', 'ready');
    for (let i = 0; i < 20; i++) { tick(100); assert.equal(p.tag(), null); }
});

run('an edit made again during its pause keeps the time of the first', (p, tick) => {
    p.edit('P'); tick(300); p.edit('P'); tick(299);
    assert.equal(p.tag(), null);
    tick(1);
    assert.equal(p.tag(), 'Updating…');
});

run('an edit of a panel the plot is not computed from says nothing', (p, tick) => {
    panels.G = [];
    try { p.edit('OTHER'); tick(1000); assert.equal(p.tag(), null); } finally { panels.G = ['T']; }
});

run('the badge stays while the plot is being drawn', (p, tick) => {
    p.edit('P'); tick(700);
    const end = beginWork('a plot being drawn', p.host);
    p.set('P1', 'ready'); tick(100);
    assert.equal(p.tag(), 'Updating…');
    end(); tick(100);
    assert.equal(p.tag(), null);
});

for (const state of ['refused', 'failed', 'cancelled', 'stopped', 'awaiting', 'noscore']) {
    run(`a plot that gets no new values has no badge for ever: ${state}`, (p, tick) => {
        p.edit('P'); tick(700);
        assert.equal(p.tag(), 'Updating…');
        p.set('P1', state); tick(200);
        assert.equal(p.tag(), null);
    });
    run(`nor when what it reads gets none: ${state}`, (p, tick) => {
        p.edit('G'); tick(340);
        p.set('G1', state); tick(1000);
        assert.equal(p.tag(), null);
    });
}

run('a plot whose drawing is gone or that has left the page has none', (p, tick) => {
    p.edit('P'); tick(700);
    assert.equal(p.tag(), 'Updating…');
    p.host.isConnected = false;
    beginWork('anything')(); tick(10);
    assert.equal(p.tag(), null);
});
