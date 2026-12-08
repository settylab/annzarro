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

/** Say "Copied" on a button for a moment, then put its label back. */
export function flashLabel(button, text, ms = 2000) {
  if (!button) return;
  const before = [...button.childNodes];
  button.textContent = text;
  setTimeout(() => { button.replaceChildren(...before); }, ms);
}
