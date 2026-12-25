"""The parts of the Agents panel ("For you", "Agents", "Activity"): a test says which one it works in, by the name a user reads."""

PARTS = {"For you": "you", "Agents": "agents", "Activity": "activity"}


def show_part(page, name):
    """The panel's part `name`, as a user's press on it; "Connect another agent" is unfolded in Agents."""
    page.evaluate("(part) => document.getElementById(`agents-tab-${part}`).click()", PARTS[name])      # through the DOM: a notice may stand over the header
    page.wait_for_selector(f"#agents-pane-{PARTS[name]}.active")
    if name == "Agents":
        page.evaluate("() => { document.querySelector('.agents-another').open = true; }")


def shown_part(page):
    return next(name for name, part in PARTS.items() if page.query_selector(f"#agents-pane-{part}.active"))
