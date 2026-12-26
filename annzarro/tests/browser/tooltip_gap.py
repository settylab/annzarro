"""The moment in which a tooltip was lost, made on purpose: the pointer leaves a button while its tooltip is still fading in, the
keyboard reaches the button, and only then does the fade end (utils/tooltip-return.js).

The fade is held for as long as it takes, and its end is sent by hand, so nothing here depends on how fast the machine is.
"""

_RUN = """async ([selector, way]) => {
  const el = document.querySelector(selector), tip = bootstrap.Tooltip.getInstance(el), pause = (ms) => new Promise((r) => setTimeout(r, ms));
  const pointer = (type) => el.dispatchEvent(new MouseEvent(type, { bubbles: true, relatedTarget: document.body }));
  const shown = () => !!(tip.tip && tip.tip.isConnected && tip.tip.classList.contains('show'));
  const until = async (is) => { for (let i = 0; i < 500 && !is(); i++) await pause(10); if (!is()) throw new Error(`${way}: waited in vain for ${is}`); };
  const faded = () => tip.tip.dispatchEvent(new Event('transitionend', { bubbles: true }));
  const hold = document.head.appendChild(document.createElement('style'));
  hold.textContent = '.tooltip.fade { transition: opacity 60s linear !important; }';
  try {
    pointer('mouseover'); await until(shown);
    if (way === 'focus, still shown') { pointer('mouseout'); el.focus(); faded(); }
    else {
      pointer('mouseout'); await until(() => !shown());
      if (way === 'focus, already hidden') el.focus();
      if (way === 'focus, then closed') { el.focus(); tip.hide(); await until(shown); tip.hide(); }
      faded();
    }
    await pause(800);
    return { shown: shown(), left: !shown() && !!document.querySelector('.tooltip'), text: shown() ? tip.tip.textContent.trim() : '', focused: document.activeElement === el };
  } finally {
    el.blur(); tip.hide(); if (tip.tip) faded(); tip._disposePopper(); hold.remove(); await pause(50);      // also what an unshown one left
  }
}"""

#: how the button is reached or left -> whether its tooltip is there afterwards
WAYS = {"focus, already hidden": True, "focus, still shown": True, "left alone": False, "focus, then closed": False}


def check_tooltip(page, selector):
    """The tooltip of ``selector`` is there after each way to the keyboard focus, and stays away where nobody asks for it."""
    got = {way: page.evaluate(_RUN, [selector, way]) for way in WAYS}
    assert {way: g["shown"] for way, g in got.items()} == WAYS, got
    assert not any(g["left"] for g in got.values()), f"an empty tooltip is left on the page: {got}"
    assert all(g["text"] and g["focused"] for g in got.values() if g["shown"]), got
