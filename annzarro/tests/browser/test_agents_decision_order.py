"""What an agent may do is never more than the last thing the user agreed to, whatever becomes of the requests: random orders of real presses in
two tabs of one browser against a real server, each request and each reply slow, overtaken or lost. The judge goes by the order of the
presses; what is in force is read from the server's files.

``ANNZARRO_DECISION_ORDERS`` sets how many orders are tried (36; chosen). The seed is fixed. Needs Playwright with Chromium; skipped otherwise,
unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import random

from annzarro.tests.browser import agents_order
from annzarro.tests.browser.test_agents_levels import browser, owner_server  # noqa: F401  (fixtures)

ORDERS = int(os.environ.get("ANNZARRO_DECISION_ORDERS", "36"))
SEED = 36
PRESSES = 6
#: What is pressed, by question: the raises and the lowerings of each. An order asks mostly about one of them.
LEVEL = [("level", "change"), ("level", "add"), ("level", "ask"), ("level", "ask"), ("stop", None)]
PAUSE = [("pause", True), ("pause", False), ("all", True), ("all", False)]
SCOPES = [[("images", "on"), ("images", "ask"), ("images", "off")], [("values", True), ("values", False)], [("view", True), ("view", False)]]
LOCK = [("lock", None), ("unlock", None), ("unlock", None)]
FOCUS = [LEVEL, LEVEL + PAUSE, LEVEL + LOCK, *SCOPES]
ALL = [*LEVEL, *PAUSE, *LOCK, *(op for scope in SCOPES for op in scope), ("revoke", None)]


def _run(order, rng):
    """One random order, then everything that was not lost arrives in a random order."""
    allowed = rng.random() < 0.85
    focus = rng.choice(FOCUS) if allowed else [("allow", True), ("deny", None), ("deny", None)]
    order.begin("allowed" if allowed else "pending", locked=(1,) if LOCK[0] in focus or rng.random() < 0.1 else (),
                images=rng.choice(["ask", "on"]) if allowed else "ask", values=allowed and rng.random() < 0.3, view=allowed and rng.random() < 0.3)
    pressed = 0
    for _ in range(PRESSES * 5):
        if pressed == PRESSES:
            break
        what, arg = rng.choice(focus if rng.random() < 0.8 else ALL)
        pressed += order.press(rng.randrange(2), what, arg) is not None
        if rng.random() < 0.15:
            order.hold_state(rng.randrange(2))
        on_its_way = order.outstanding()
        for tab, call, phase in rng.sample(on_its_way, min(len(on_its_way), rng.choice([0, 0, 0, 1, 2]))):
            how = order.lose if rng.random() < 0.12 else order.hear if phase == "waiting" else order.see
            how(tab, call)
    order.finish(lambda rows: rng.sample(rows, len(rows)))


def test_no_order_of_the_answers_gives_an_agent_more_than_the_last_one(owner_server, browser):  # noqa: F811
    context = agents_order.context(browser)
    order = agents_order.Order(owner_server, context)
    pressed = 0
    for number in range(ORDERS):
        _run(order, random.Random(f"{SEED}-{number}"))
        more = order.excess()
        assert not more, "\n".join([f"order {number}: more is in force than the user agreed to last: "
                                    + "; ".join(f"{what} is {now}, agreed was {said}" for what, now, said in more), order.told()])
        pressed += len(order.presses)
    assert pressed >= 3 * ORDERS, "the orders hold presses"
    context.close()
