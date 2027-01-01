// A button's state while its action runs, and a brief confirmation on its label.

/**
 * Show on a button that its action is running (its label, and aria-busy for
 * assistive technology); the returned function puts the button back.
 * @param {HTMLElement|null} button
 * @param {string} label
 * @returns {Function}
 */
export function markBusy(button, label) {
  if (!button) return () => {};
  const before = [...button.childNodes];
  button.setAttribute('aria-busy', 'true');
  button.textContent = label;
  return () => { button.removeAttribute('aria-busy'); button.replaceChildren(...before); };
}

const _said = new WeakMap();      // button -> {words, least, clock}: its own words and least size, while something else is said on it

/**
 * Say "Copied" on a button (one text and nothing else) for a moment, then put its label back. A press that is on as the words change counts: the button
 * gets no smaller, and its text is written over, not replaced (WebKit makes no click of a press whose text went).
 */
export function flashLabel(button, text, ms = 2000) {
  if (!button) return;
  const label = button.firstChild;
  const own = _said.get(button) || { words: label.data, least: { minWidth: button.style.minWidth, minHeight: button.style.minHeight } };
  const { width, height } = button.getBoundingClientRect();
  clearTimeout(own.clock);
  Object.assign(button.style, { minWidth: `${width}px`, minHeight: `${height}px` });
  label.data = text;
  own.clock = setTimeout(() => { _said.delete(button); label.data = own.words; Object.assign(button.style, own.least); }, ms);
  _said.set(button, own);
}
