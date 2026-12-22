/**
 * "Copied!" on a header button: a check mark in its icon's place for two seconds, at the same width, so the buttons beside it
 * stay where they are.
 */
const timers = new WeakMap();

export function sayCopied(button) {
    const icon = button.querySelector('i');
    const label = button.querySelector('.btn-label');
    const before = timers.get(button) || { icon: icon.className, label: label.textContent };
    clearTimeout(before.timer);
    button.style.width = `${button.getBoundingClientRect().width}px`;
    icon.className = 'fas fa-check';
    label.textContent = 'Copied!';
    timers.set(button, { ...before, timer: setTimeout(() => {
        icon.className = before.icon;
        label.textContent = before.label;
        button.style.width = '';
        timers.delete(button);
    }, 2000) });
}
