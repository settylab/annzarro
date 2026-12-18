"""The autosave slot of a window, as the browser tests read and seed it (static/js/utils/window-slots.js).

A window writes `annzarro_autosave:<WID>`, WID being in its sessionStorage (`annzarro_window`).
"""
import json

#: JS expression: the key of this window's own autosave slot
OWN_KEY = "('annzarro_autosave:' + sessionStorage.getItem('annzarro_window'))"
#: JS expression: this window's autosave (a JSON string) or null
OWN_AUTOSAVE = f"localStorage.getItem({OWN_KEY})"
#: JS expression: this window's autosave, from localStorage or (a session-only site) sessionStorage
OWN_AUTOSAVE_ANY = f"(localStorage.getItem({OWN_KEY}) || sessionStorage.getItem({OWN_KEY}))"


def seed_own_js(doc, wid="test-window"):
    """JS statements that make `doc` this window's autosave (a tab that autosaved before)."""
    return (f"sessionStorage.setItem('annzarro_window', {json.dumps(wid)}); "
            f"localStorage.setItem('annzarro_autosave:{wid}', {json.dumps(json.dumps(doc))});")


#: JS expression: the key to WRITE this window's slot under (also keeps the window id for a reload); the page must be loaded
OWN_KEY_FOR_WRITE = "window.sessionManager.ownSlotKey()"
