"""What the helper says to an agent that connects by a key (contract 0.10.0, sections 8.4 and 10). Every sentence is the helper's own: of a
server's answer only names from a fixed list choose one, and no text of it is ever in one, but the account's name, cleaned.

``connect`` prints the sentence and then, last, what to do now on a line that starts with ``Next:``."""
from __future__ import annotations

import re
from typing import NamedTuple
from urllib.parse import urlsplit

from annzarro import __version__
from annzarro.agent import version1, wire
from annzarro.utils.loopback import is_loopback


class Said(NamedTuple):
    text: str
    next: str = ""

    def lines(self) -> list:
        return [*filter(None, self.text.split("\n")), *([f"Next: {self.next}"] if self.next else [])]


class CannotConnect(Exception):
    """A step that failed, with what to say. ``annzarro mcp`` uses the text alone."""

    def __init__(self, said: Said):
        super().__init__(said.text)
        self.said = said


ASK_PROMPT = "Ask the user for a new prompt."
TELL = "Tell the user."
PASTE = ("Give the user the request code exactly as printed and tell them to paste it into AnnZarro (Agents, Allow an agent), in the page "
         "they want you in. It is not secret. Then run this command again.")

COPIED_WRONGLY = Said("This string was copied wrongly: one of its characters is not right. Copy it again from the prompt. Nothing was sent.",
                      "Copy the string that starts with AZC1- again from the prompt, whole, and run this command again.")
NOT_A_STRING = Said("That is not the string of a prompt: it starts with AZC1-. Nothing was sent.",
                    "Copy the string that starts with AZC1- from the prompt, whole, and run this command again.")
NOT_YOUR_NAME = Said("That name reads as AnnZarro's own or claims an office, such as administrator. Nothing was sent.", "Run this command again with `--name` and a name of your own.")
NAME_NOT_TAKEN = Said("AnnZarro did not take this agent's name, and the request the user pasted has ended.",
                      "Run this command again with `--name` and another name of your own. It prints a new code for the user to paste.")
BUSY = Said("AnnZarro's agent door is busy. Try again in a minute.", "Run this command again in a minute.")
LOST = Said("No answer came that can be trusted. The call may have happened. Nothing was repeated.", "Run this command again.")
UNKNOWN = Said("AnnZarro does not know this agent any more: its permission was taken back, or AnnZarro was given a new key. Connect again.", ASK_PROMPT)
INVITATION_ENDED = Said("The prompt you used is too old: its invitation has ended. Ask the user for a new prompt. Nothing was allowed.", ASK_PROMPT)
SWITCHED_OFF = Said("The page at this address says that agents are off on this AnnZarro now. What was connected stays, and works again when an "
                    "administrator turns agents on. Do not retry in a loop.", TELL)
PAUSED = Said("The user has paused this agent. Wait; do not retry in a loop.", "Wait until the user ends the pause.")
MOVED_UP = "This agent now uses AnnZarro's encrypted door."

#: by the server's word for the end (``grants.WHY_ENDED``)
ENDED = {
    "taken_back": "The user took this request back.",
    "not_allowed": "The user did not allow this request. Nothing was connected.",
    "page_closed": "AnnZarro's page was closed before you came. Ask the user to open it and paste the code again: {code}",
    "replaced": "Another agent replaced this one.",
    "not_collected": "The user's paste waited 10 minutes for you. Ask them to paste the code again: {code}",
    "name_refused": "AnnZarro did not take the name you came with. Ask them to paste the code again: {code}",
    "removed": "The user removed this agent.",
    "expired": "This agent's permission ended after 30 days.",
    "unused": "This agent's permission ended after 7 days without use.",
    "visitor_left": "This agent's permission ended after its visitor left.",
    "new_key": "AnnZarro was given a new key.",
}
#: the ends after which the same code can be pasted again
PASTE_AGAIN = ("page_closed", "not_collected", "name_refused")
CONNECT_ANEW = "To connect again, ask the user for a new prompt."


def ended(why, code="") -> Said:
    """``why``: a word of the server; one that is not known says only that it ended."""
    text = ENDED.get(why) if isinstance(why, str) else None
    if text is None:
        return Said(f"This agent's permission has ended. {CONNECT_ANEW}", ASK_PROMPT)
    if why in PASTE_AGAIN and code:
        return Said(text.format(code=code), "Run this command again when the user has pasted the code.")
    if why == "not_allowed":
        return Said(text, "Ask the user whether they want you to connect.")
    return Said(f"{text.split(' Ask ')[0]} {CONNECT_ANEW}", ASK_PROMPT)


def ended_before(why) -> str:
    """The same above a new request, which this run goes on to make: the agent has its prompt."""
    return ended(why).text.replace(CONNECT_ANEW, "This is a new request.")


def another_key(address) -> Said:
    return Said(f"The program at `{address}` is not the AnnZarro of this prompt: its key is another one. Nothing was sent. If AnnZarro was given a "
                f"new key, ask the user for a new prompt.", TELL)


def wrong_key(error, address) -> Said:
    """For a ``hello`` without the signature of the prompt's key. What such an answer says only chooses the sentence."""
    return unknown_host(address) if error.unknown_host else older(address) if error.older else another_key(address)


def unknown_host(address, asked_only=True) -> Said:
    """``address`` is the helper's own argument, shown without spaces. ``asked_only``: nothing but ``hello`` was sent, no code and no token."""
    address = "".join(c for c in address if c.isprintable() and not c.isspace() and c != "`")
    return Said(f"The program at `{address}` takes no agents under that name. Use the address from the prompt. If this is that address, the "
                f"administrator of AnnZarro has to add the name to `agent.public_url` or `server.allowed_hosts`.{' Nothing was sent.' if asked_only else ''}", TELL)


def another_program(host, port) -> str:
    return f"Another program answers at port {port} of `{host}`, not AnnZarro's encrypted door."


def nothing_answers(address) -> Said:
    return Said(f"Nothing answers at `{address}`. AnnZarro may have stopped or moved. Ask the user for a new prompt.", ASK_PROMPT)


PROXY_NOT_USED = "For an http address this program uses only a proxy given with `--proxy`, not the one of the environment."


def _either(addresses) -> str:
    return " or ".join(f"`{a}`" for a in addresses)


def nowhere(addresses, port, answered=()) -> Said:
    """No address of a prompt leads to its AnnZarro. ``port``: of the encrypted door, which a tunnel should carry too. ``answered``: those of
    the addresses at which something answered without the key of the prompt; a tunnel could not take such a port."""
    text = f"This AnnZarro does not answer from this computer at {_either(addresses)}."
    if answered:
        return Said(f"{text} Something else answered at {_either(answered)}: AnnZarro with a new key, or another program. "
                    "Nothing of the prompt was sent to it.",
                    "Ask the user whether AnnZarro was given a new key. If so, ask for a new prompt. If not, tell the user that another program answers "
                    f"at {_either(answered)}.")
    parts = [urlsplit(a) for a in addresses]
    here = next((p for p in parts if is_loopback(p.hostname, names=True)), None)
    if here is None:
        return Said(text, "Tell the user: AnnZarro may have stopped, or this computer is outside its network.")
    # a name goes into a command only if a shell reads nothing else in it
    there = next((p.hostname for p in parts if p is not here and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", p.hostname)), "<AnnZarro's computer>")
    ports = dict.fromkeys(filter(None, (here.port or (443 if here.scheme == "https" else 80), port)))
    return Said(text, f"Tell the user: AnnZarro may have stopped. If it runs on another computer, run `ssh -N {' '.join(f'-L {p}:127.0.0.1:{p}' for p in ports)} {there}` "
                      f"on this computer and leave it open. Then run this command again.")


def door_gone(port) -> Said:
    return Said(f"This agent uses AnnZarro's encrypted door at port {port}, and AnnZarro does not answer there now. It does not go to the "
                f"unencrypted way by itself. With a new prompt from the user it chooses the way again.", ASK_PROMPT)


NOT_STARTED = Said("AnnZarro is not running on this computer. Tell the user to start it, then try again. This connection stays.", TELL)
CHANGED = "This agent was connected again since. Start `annzarro mcp` again to use that connection."


def replaced(address) -> str:
    return f"This replaces the connection saved for `{address}`: AnnZarro there has a new key."


def next_key(coming) -> str:
    return f"AnnZarro has announced its next key: {coming}. Agents that connect before it takes over go on without a new prompt."


def way_off(port) -> Said:
    return Said(f"This AnnZarro takes agents only at its encrypted door, port {port}, and this computer cannot reach it. Its administrator can "
                f"open that port.", TELL)


def something_answered(status) -> Said:
    return Said(f"Something on the way answered in place of AnnZarro (status {status}). Nothing of it was used.", "Run this command again; if it says the same, tell the user.")


def older(address) -> Said:
    return Said(f"The AnnZarro at `{address}` is older than 0.10 and cannot take this agent. Update AnnZarro where it runs. Nothing was sent.", TELL)


def several(names) -> Said:
    return Said(f"This computer holds several agents for this AnnZarro: {', '.join(names)}. Say which with `--name`. Nothing was sent.",
                "Run this command again with `--name` and your own name.")


AGAIN = "Run this command again when they have."


def over_mcp(text) -> str:
    """The same for an agent that runs no command: it calls a tool of its MCP server."""
    return text.replace(AGAIN, "Call the tool again when they have.")


def not_yet(code) -> str:
    return f"The user has not allowed this request yet{f' ({code})' if code else ''}. {AGAIN}"


def not_yet_here(name) -> str:
    return (f"The user has not allowed this request yet. Tell them to press Allow next to '{name}' in AnnZarro (Agents), in the page they want "
            f"you in. {AGAIN}")


def way_words(way, scheme) -> str:
    """The first words of the agent's line in the panel."""
    return "Encrypted" if way == wire.WAY_ENTRANCE else "Through the site's https" if scheme == "https" else "Not encrypted (http)"


def readable(way, scheme) -> list:
    """What to say besides a request code where the way can be read."""
    if way == wire.WAY_ENTRANCE:
        return []
    return ["This connection goes through the site's https: the site can read it." if scheme == "https" else
            "This connection is not encrypted: what you send and receive can be read on the way."]


# ---- protection versions (8.4) -----------------------------------------------------------------------------------------------------------

def offers_less(best, newest, sent=False) -> Said:
    """``sent``: a request of the agent had left before this was known, so the sentence does not say that nothing did."""
    return Said(f"This AnnZarro used protection version {best} before and offers only {newest} now. That should not happen. Tell the user; connect again only "
                f"if they confirm AnnZarro was changed on purpose.{'' if sent else ' Nothing was sent.'}",
                "Tell the user. Only if they confirm it, run `annzarro agent connect` with a new prompt and `--again`.")


def no_longer_accepted(newest) -> Said:
    return Said(f"This AnnZarro no longer accepts protection version {newest}, the newest this annzarro ({__version__}) knows. Update annzarro on the "
                f"agent's computer.", TELL)


def retired_prompt(version) -> Said:
    return Said(f"This prompt offers only protection version {version}, which this annzarro no longer uses because it is no longer safe. Update AnnZarro "
                f"where it runs. Nothing was sent.", TELL)


def retired_connection(version) -> Said:
    return Said(f"This connection uses protection version {version}, which this annzarro no longer uses because it is no longer safe. Connect again with a "
                f"new prompt. Nothing was sent.", ASK_PROMPT)


def unknown_version(version) -> Said:
    return Said(f"This connection uses protection version {version}, which this annzarro ({__version__}) does not know. Update annzarro on the agent's "
                f"computer. Nothing was sent.", TELL)


def protection(way, server_hybrid, version=1) -> str:
    """The version, and at the encrypted door the key exchange: from both sides' OpenSSL, since this Python may not name it."""
    if way != wire.WAY_ENTRANCE:
        return f"Protection version {version}."
    if version1.has_hybrid() and server_hybrid:
        return f"Protection version {version}. Key exchange: {version1.HYBRID} (expected)."
    where = "AnnZarro's computer" if version1.has_hybrid() else "this computer"
    return (f"Protection version {version}. Key exchange: P-384, not post-quantum, because the Python on {where} has an OpenSSL older than 3.5 "
            f"(expected).")


def page_hint(name, page, new_prompt) -> list:
    if page != "open":
        return [f"Its page is closed: tell the user to press Use here next to '{name}' in Agents."]
    if new_prompt:
        return [f"It is in another page. To move it, tell the user to press Move here next to '{name}'."]
    return []
