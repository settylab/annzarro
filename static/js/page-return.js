/*
 * A page the browser brings back whole from its memory (Back after signing out)
 * asks who is signed in before it shows anything. It is covered as it is put
 * away, so there is no moment in between: the same user finds it as it was,
 * for anybody else it loads anew, and without an answer it says so. With
 * sign-in off the user is empty and nothing here runs. A classic script in
 * <head>, so that it also holds for a page left before its modules ran.
 *
 * The other tabs of the same browser: every sign-out ends at the sign-in page,
 * which (like each page of a signed-in user) sends them one word. They ask the
 * same question unseen: the same user sees nothing of it, with nobody signed in
 * a tab covers itself and says so, and for another user it loads anew. While a
 * tab is covered it writes no session (session-manager.js).
 */
(function () {
    var WAIT_MS = 8000;
    var root = document.documentElement;
    var turn = 0, timer = null, note = null, focused = null;
    var told = false;        // of a sign-out, and no answer yet
    var stored = false;      // in the browser's memory: it asks as it comes back

    function meta(name) {
        var el = document.querySelector('meta[name="' + name + '"]');
        return (el && el.getAttribute('content')) || '';
    }
    var tabs = window.BroadcastChannel ? new BroadcastChannel('page-return ' + meta('annzarro-root')) : null;
    if (tabs && (meta('annzarro-user') || document.documentElement.hasAttribute('data-sign-in'))) tabs.postMessage(document.documentElement.hasAttribute('data-sign-in') ? 'out' : 'who');
    var user = meta('annzarro-user');
    if (!user) return;
    var plainFetch = window.fetch.bind(window);      // before utils/session-expiry.js wraps it: a refusal is answered here

    /** Nothing of a covered page is seen, read out or reached by a key; uncovered, the cursor is where it was. */
    function cover() {
        if (root.classList.contains('page-away')) return;
        root.classList.add('page-away');
        focused = document.activeElement;
        if (document.body) document.body.inert = true;
    }
    function uncover() {
        if (!root.classList.contains('page-away')) return;
        root.classList.remove('page-away');
        document.body.inert = false;
        if (focused && focused !== document.body) focused.focus({ preventScroll: true });
        focused = null;
    }

    function reload() { cover(); window.location.reload(); }

    function end() {
        turn += 1;
        clearTimeout(timer);
        if (note) note.remove();
        note = null;
    }

    function say(words, press) {
        if (note) note.remove();
        note = document.createElement('div');
        note.className = 'page-return-note';
        note.setAttribute('role', 'alert');
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-primary btn-sm';
        button.textContent = press;
        button.addEventListener('click', reload);
        note.append(words, button);
        root.append(note);      // beside the body, which is covered
        button.focus();
    }

    function unknown() { cover(); say('This page stays hidden until it is known who is signed in. ', 'Reload'); }

    /** `unseen`: a tab that stands open asks; it changes nothing before the answer, and without one stays as it is, unless a sign-out was told. */
    function ask(unseen) {
        if (unseen) { turn += 1; clearTimeout(timer); } else { end(); cover(); }
        var mine = turn;
        if (!unseen || told) timer = setTimeout(unknown, WAIT_MS);
        plainFetch(meta('annzarro-root') + '/api/v1/auth/me', { cache: 'no-store' }).then(function (response) {
            if (response.status === 401) return null;       // nobody is signed in
            if (!response.ok) throw new Error('no answer');
            return response.json();
        }).then(function (me) {
            if (mine !== turn) return;
            told = false;
            clearTimeout(timer);
            if (!me && unseen) { cover(); say('Signed out. ', 'Sign in'); return; }
            if (!me || me.username !== user) { reload(); return; }
            end();
            uncover();
        }).catch(function () { if (mine === turn && (!unseen || told)) unknown(); });
    }

    window.addEventListener('pagehide', function (event) {
        end();
        stored = event.persisted;
        if (stored) cover();
    });
    window.addEventListener('pageshow', function (event) { stored = false; if (event.persisted) ask(); });
    if (tabs) tabs.onmessage = function (event) { told = told || event.data === 'out'; if (!stored) ask(root.classList.contains('page-away') ? !!note : true); };

    // what is covered takes no key and gives no text; the browser's own shortcuts still work
    ['keydown', 'keyup', 'keypress', 'beforeinput', 'copy', 'cut', 'paste'].forEach(function (type) {
        window.addEventListener(type, function (event) {
            if (!root.classList.contains('page-away') || (note && note.contains(event.target))) return;
            event.stopImmediatePropagation();
            var own = event.ctrlKey || event.metaKey || event.altKey || event.key === 'Tab' || /^F\d/.test(event.key || '');
            if (!own) event.preventDefault();
        }, true);
    });
})();
