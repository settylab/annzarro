/**
 * The badge of the loading display (static/js/utils/wait.js): what is drawn already is never covered, and a badge in the panel's
 * bottom bar says it is updating or out of date. The strip is panel-surface.js's, the DOM a minimal stand-in.
 *
 * Run:  node --test annzarro/tests/js/wait-badge.test.mjs
 */
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';

class El {
    constructor(tag) {
        this.tagName = tag.toUpperCase();
        this.children = [];
        this.parentNode = null;
        this.dataset = {};
        this.attributes = {};
        this._className = '';
        this.innerHTML = '';
        this.style = {};
        this.classList = {
            add: (...cs) => { for (const c of cs) if (!this._classes().includes(c)) this._className += (this._className ? ' ' : '') + c; },
            remove: (...cs) => { this._className = this._classes().filter(c => !cs.includes(c)).join(' '); },
            contains: (c) => this._classes().includes(c)
        };
    }
    _classes() { return this._className ? this._className.split(/\s+/) : []; }
    get className() { return this._className; }
    set className(v) { this._className = v; }
    get ownerDocument() { return globalThis.document; }
    insertBefore(node, ref) {
        const i = this.children.indexOf(ref);
        this.children.splice(i < 0 ? this.children.length : i, 0, node);
        node.parentNode = this;
        return node;
    }
    appendChild(node) { this.children.push(node); node.parentNode = this; return node; }
    removeChild(node) { node.remove(); }
    remove() {
        if (!this.parentNode) return;
        this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1);
        this.parentNode = null;
    }
    setAttribute(k, v) { this.attributes[k] = String(v); if (k === 'class') this._className = String(v); }
    getAttribute(k) { return k === 'class' ? this._className : (k in this.attributes ? this.attributes[k] : null); }
    removeAttribute(k) { delete this.attributes[k]; }
    hasAttribute(k) { return k in this.attributes; }
}

/** The page's click listeners, in the capture phase first: the badge's own runs a button of its pop-over. */
const CLICKS = [];
const onClick = [];
globalThis.document = { addEventListener: (type, fn, capture) => { if (type === 'click') onClick.push(fn); if (type === 'click' && capture) CLICKS.push(fn); }, querySelectorAll: () => [] };
const pressed = (e) => onClick.at(-1)(e);      // wait.js's own listener: it is loaded after the strip's
const { wait } = await import('../../../static/js/utils/wait.js');
const { renderCoverageNotice, setStatusTag } = await import('../../../static/js/utils/panel-surface.js');
const { Coverage } = await import('../../../static/js/utils/coverage.js');

/** A panel with a plot host: `drawn` says whether Plotly has drawn it. */
function setup({ drawn }) {
    globalThis.document = { createElement: (tag) => new El(tag), createTextNode: (text) => ({ textContent: text }), addEventListener() {} };
    const panel = new El('div');
    const host = new El('div');
    host.id = 'plot-container-1';
    panel.appendChild(host);
    if (drawn) {
        host._fullLayout = {};
        renderCoverageNotice(host, Coverage.complete(5, 'cells'), 'cells', { persistent: true });      // a plot's strip is always there
    }
    const tag = () => {
        const strip = panel.children.find((c) => c.classList.contains('plot-status'));
        const m = strip && /data-tag="wait"[^>]*>([^<]*)</.exec(strip._body.innerHTML);
        return m ? m[1] : null;
    };
    const strip = () => panel.children.find((c) => c.classList.contains('plot-status')) || null;
    return { panel, host, tag, strip };
}

test('an edit before its time puts no badge, keeps one that is on when the other wait ends, and takes it away when it ends itself', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, tag } = setup({ drawn: true });
        const early = { text: 'Updating…', under: true, early: true };
        wait(host, early, 'edit');
        mock.timers.tick(1000);
        assert.equal(tag(), null, 'it puts none');
        assert.equal(host.hasAttribute('aria-busy'), false);
        wait(host, { ...early, early: false }, 'edit');
        assert.equal(tag(), 'Updating…', 'its time has come: at once');
        wait(host, null, 'edit');
        wait(host, early, 'edit');
        wait(host, { text: "Updating 'T'…" }, 'painter');
        wait(host, null, 'painter');
        mock.timers.tick(1000);
        assert.equal(tag(), null, 'a wait that ended before its badge leaves none');
        wait(host, { text: "Updating 'T'…" }, 'painter');
        mock.timers.tick(250);
        assert.equal(tag(), 'Updating…');
        wait(host, null, 'painter');
        assert.equal(tag(), 'Updating…', 'the edit is still on its way');
        wait(host, { ...early, early: false }, 'edit');
        assert.equal(tag(), 'Updating…');
        wait(host, early, 'edit');
        wait(host, null, 'edit');
        assert.equal(tag(), null, 'the end of the edit ends it, before its time too');
    } finally { mock.timers.reset(); }
});

test('a drawn host gets no line: after 250 ms the bar says "Updating…" with the count, and it goes at once', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, tag } = setup({ drawn: true });
        host.appendChild(new El('canvas'));
        assert.equal(wait(host, { text: "Computing 'T'…", count: '61 of 200 genes', cancel: () => {} }, 'k'), 'badge');
        assert.equal(host.children.filter((c) => c.classList.contains('az-wait')).length, 0, 'nothing lies over the drawing');
        assert.equal(host.hasAttribute('data-wait'), false);
        assert.equal(tag(), null, 'quick work shows nothing');
        mock.timers.tick(249);
        assert.equal(tag(), null);
        mock.timers.tick(1);
        assert.equal(tag(), 'Updating… 61 of 200 genes');
        assert.equal(wait(host, null, 'k'), null);
        assert.equal(tag(), null, 'gone in the same turn the new drawing is there');
    } finally { mock.timers.reset(); }
});

test('a quick job that ends before 250 ms puts no badge at all', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, tag } = setup({ drawn: true });
        wait(host, { text: 'Updating…' }, 'k');
        mock.timers.tick(100);
        wait(host, null, 'k');
        mock.timers.tick(1000);
        assert.equal(tag(), null);
    } finally { mock.timers.reset(); }
});

test('progress frames do not postpone the badge', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, tag } = setup({ drawn: true });
        for (let i = 1; i <= 5; i++) { wait(host, { text: 'Computing…', count: `${i} of 5 genes` }, 'k'); mock.timers.tick(60); }
        assert.equal(tag(), 'Updating… 5 of 5 genes', 'the last count, 300 ms after the first');
    } finally { mock.timers.reset(); }
});

test('a strip tag is a button only when it has something to open', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, strip } = setup({ drawn: true });
        setStatusTag(host, 'matrix', { text: '6 groups × 5 genes' });
        setStatusTag(host, 'why', { text: 'Not drawn', pop: { text: 'because' } });
        const html = strip()._body.innerHTML;
        assert.match(html, /<span class="ps-tag ps-tag--notice" data-tag="matrix" title="6 groups × 5 genes">/);
        assert.match(html, /<button class="ps-tag ps-tag--notice" data-tag="why" type="button" aria-expanded="false"/);
    } finally { mock.timers.reset(); }
});

test('a question on a drawn host is "Out of date", in the warning style, with its buttons and its tick in the pop-over', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, strip, tag } = setup({ drawn: true });
        wait(host, { text: "'T' will take about 2 minutes.", ask: [['Compute', () => {}, true, 'score-compute']], tick: { id: 'confirm', ticked: false } }, 'k');
        mock.timers.tick(250);
        assert.equal(tag(), 'Out of date');
        const html = strip()._body.innerHTML;
        assert.match(html, /ps-tag--warning/);
        assert.match(html, /data-ps-action="score-compute"/, 'the button is the pop-over\'s');
        assert.match(html, /data-ps-tick="confirm"/);
        assert.match(html, /will take about 2 minutes/);
        assert.equal(host.hasAttribute('aria-busy'), false, 'a question is not work');
    } finally { mock.timers.reset(); }
});

test('where nothing is drawn the line is as built, and the badge never shows', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, tag } = setup({ drawn: false });
        assert.equal(wait(host, { text: 'Reading cells…' }, 'k'), 'line');
        mock.timers.tick(1000);
        assert.equal(tag(), null);
        assert.equal(host.children.filter((c) => c.classList.contains('az-wait')).length, 1);
        assert.equal(host.getAttribute('data-wait'), 'over');
        // `line` is a place in the flow whatever the host holds
        const other = setup({ drawn: true });
        assert.equal(wait(other.host, { text: 'Opening…', line: true }, 'k'), 'line');
    } finally { mock.timers.reset(); }
});

test('a short wait of the panel does not hide the long one: the pop-over says each', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, strip, tag } = setup({ drawn: true });
        host.appendChild(new El('canvas'));
        wait(host, { text: "Computing 'T'…", detail: 'Stops by itself after 30 minutes.', cancel: () => {} }, 'score');
        wait(host, { text: 'Reading 60 cells…', cancel: () => {} }, 'points');      // the later one is what the badge counts
        mock.timers.tick(250);
        assert.ok(tag(), 'the badge is on');
        const html = strip()._body.innerHTML;
        assert.ok(html.includes('Reading 60 cells…') && html.includes('Stops by itself after 30 minutes.'), html);
    } finally { mock.timers.reset(); }
});

test('a tile and what is drawn in it share one badge: the one that ends first leaves it to the other', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        for (const first of ['tile', 'host']) {
            const { panel, host, tag } = setup({ drawn: true });
            panel.querySelector = (s) => (s === '.js-plotly-plot' ? host : null);
            const hosts = { tile: panel, host };
            wait(panel, { text: 'Loading part 2…' }, 'subset');
            wait(host, { text: 'Reading 500 rows…', count: '1 of 2' }, 'rows');
            mock.timers.tick(250);
            const other = first === 'tile' ? 'host' : 'tile';
            wait(hosts[first], null, first === 'tile' ? 'subset' : 'rows');
            assert.equal(tag(), other === 'host' ? 'Updating… 1 of 2' : 'Updating…', `${first} ended first`);
            wait(hosts[other], null, other === 'tile' ? 'subset' : 'rows');
            assert.equal(tag(), null);
        }
    } finally {
        mock.timers.reset();
    }
});

/** Press the button `name` of the badge's pop-over; false when the pop-over has none. */
function press(strip, name) {
    if (!strip()._body.innerHTML.includes(`data-ps-action="${name}"`)) return false;
    const button = { dataset: { psAction: name }, closest: () => strip() };
    for (const fn of CLICKS) fn({ target: { closest: () => button } });
    return true;
}

/** A panel with these waits, [key, say] in the order they were said, its badge shown. */
function waiting(...says) {
    const panel = setup({ drawn: true });
    panel.host.appendChild(new El('canvas'));
    for (const [key, say] of says) wait(panel.host, say, key);
    mock.timers.tick(250);
    return panel;
}

test('Cancel stops each wait the pop-over names, once, and leaves the one that cannot be stopped', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const ran = [];
        const { host, strip, tag } = waiting(
            ['score', { text: 'Computing…', cancel: () => { ran.push('score'); wait(host, null, 'score'); } }],
            ['names', { text: 'Reading names…' }],
            ['points', { text: 'Reading 60 cells…', cancel: () => { ran.push('points'); wait(host, null, 'points'); } }]);
        assert.ok(press(strip, 'cancel'));
        assert.deepEqual(ran.sort(), ['points', 'score']);
        assert.equal(tag(), 'Updating…', 'the names are still read');
        assert.equal(strip()._body.innerHTML.includes('data-ps-action'), false);
    } finally { mock.timers.reset(); }
});

test('a wait that ended with the one before it is not canceled again, nor is one said since', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const ran = [];
        const load = (name) => ({ text: name, cancel: () => { ran.push(name); wait(host, null, 'axis'); wait(host, null, 'draw'); wait(host, { text: 'New', cancel: () => ran.push('new') }, 'later'); } });
        const { host, strip } = waiting(['axis', load('axis')], ['draw', load('draw')]);
        press(strip, 'cancel');
        assert.deepEqual(ran, ['draw'], 'one load, two of its steps');
    } finally { mock.timers.reset(); }
});

test('Cancel is offered when a wait beside the latest can be stopped, and says for how many plots', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const score = ['score', { text: 'Computing…', cancel: () => {}, cancelLabel: 'Cancel for 3 plots' }];
        assert.match(waiting(score, ['names', { text: 'Reading names…' }]).strip()._body.innerHTML, />Cancel for 3 plots</);
        assert.match(waiting(score, ['points', { text: 'Reading…', cancel: () => {} }]).strip()._body.innerHTML, />Cancel for 3 plots</);
    } finally { mock.timers.reset(); }
});

test('a question keeps its own buttons beside a wait that can be stopped', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const ran = [];
        const { strip } = waiting(['points', { text: 'Reading…', cancel: () => ran.push('points') }],
            ['score', { text: 'Will take 2 minutes.', ask: [['Compute', () => ran.push('compute'), true, 'score-compute']] }]);
        assert.equal(press(strip, 'cancel'), false);
        assert.ok(press(strip, 'score-compute'));
        assert.deepEqual(ran, ['compute']);
    } finally { mock.timers.reset(); }
});

for (const last of ['read', 'table']) {
    test(`Cancel leaves a wait that other panels share while the panel has one of its own, and then stops it (the ${last} said last)`, () => {
        mock.timers.enable({ apis: ['setTimeout'] });
        try {
            const ran = [];
            const end = (key) => () => { ran.push(key); wait(host, null, key); };
            const says = [['table', { text: 'Building…', apart: true, cancel: end('table'), cancelLabel: 'Cancel for 2 plots' }], ['read', { text: 'Reading…', cancel: end('read') }]];
            const { host, strip, tag } = waiting(...(last === 'read' ? says : says.reverse()));
            assert.match(strip()._body.innerHTML, />Cancel</, 'it stops this panel\'s own only, and says so');
            press(strip, 'cancel');
            assert.deepEqual(ran, ['read']);
            assert.match(strip()._body.innerHTML, /Building….*>Cancel for 2 plots</, 'the build is still said, with its own Cancel');
            press(strip, 'cancel');
            assert.deepEqual(ran, ['read', 'table']);
            assert.equal(tag(), null);
        } finally { mock.timers.reset(); }
    });
}

test('Cancel in the badge stops every wait its text names, once, and keeps the label that counts the plots', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const { host, strip } = setup({ drawn: true });
        const stopped = [];
        wait(host, { text: 'Computing the score…', cancel: () => { stopped.push('score'); wait(host, null, 'score'); }, cancelLabel: 'Cancel for 2 plots' }, 'score');
        wait(host, { text: 'Drawing 60 cells…' }, 'draw');
        wait(host, { text: 'Reading 60 cells…', cancel: () => { stopped.push('read'); wait(host, null, 'read'); } }, 'read');
        mock.timers.tick(250);
        const html = strip()._body.innerHTML;
        assert.equal(html.match(/data-ps-action="cancel"/g).length, 1);
        assert.match(html, />Cancel for 2 plots</);
        const button = { dataset: { psAction: 'cancel' }, closest: (s) => (s === '.plot-status' ? { _host: host } : button) };
        pressed({ target: button });
        pressed({ target: button });
        assert.deepEqual(stopped, ['read', 'score']);
    } finally { mock.timers.reset(); }
});

test('the buttons of a wait that ended are let go: they hold on to its panel', () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    try {
        const ran = [];
        const { host } = waiting(['score', { text: 'Will take 2 minutes.', ask: [['Compute', () => ran.push('compute'), true, 'score-compute']] }]);
        const button = () => { const b = { dataset: { psAction: 'score-compute' }, closest: (s) => (s === '.plot-status' ? { _host: host } : b) }; return b; };
        pressed({ target: button() });
        assert.deepEqual(ran, ['compute'], 'the case: the button is known');
        wait(host, null, 'score');
        pressed({ target: button() });
        assert.deepEqual(ran, ['compute']);
    } finally { mock.timers.reset(); }
});
