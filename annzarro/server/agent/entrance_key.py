"""The key the entrance shows, and the issuers whose agents it lets in, as they are at each handshake (contract 0.10.0, 5.4)."""
from __future__ import annotations

import logging
import ssl
import threading

from annzarro.agent import next_key, version1

from . import identity, key_change

logger = logging.getLogger(__name__)


def context_of(folder, now) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.num_tickets = 0             # no resumed connection: every one proves both keys
    version1.restrict(context)
    context.load_cert_chain(identity._certificate_file(folder, now.current), identity._key_file(folder, now.current))
    for name in (now.current, *(name for name, _ in now.issuers)):      # the issuers of its agents' certificates, and nobody else
        context.load_verify_locations(identity._certificate_file(folder, name))
    context.verify_mode = ssl.CERT_OPTIONAL
    return context


class Door:
    """One in each process that serves. Every handshake asks it for the context: that is one look at ``identity.json``, and a new context where
    the file or the clock says another key than before. Where the key cannot be used there is none, and no handshake."""

    def __init__(self, config, instance):
        self._config, self._instance = config, instance
        self._lock = threading.Lock()
        self._made = (None, None)           # the standing, and the context made for it
        self._said = None

    @property
    def fingerprint(self) -> str:
        return identity.look(self._config).current

    def context(self) -> ssl.SSLContext:
        try:
            found = self._context()
        except (identity.IdentityError, OSError, ValueError) as error:
            if str(error) != self._said:            # once, not for every caller
                self._said = str(error)
                logger.warning("Agents: nobody can connect: %s", error)
            raise
        self._said = None
        return found

    def _context(self):
        made, now = self._made, identity.look(self._config)
        # the key too: a folder of before that was put back says what this context was made for
        if made[0] == now and identity.is_known(self._config, now.current):
            return made[1]
        with self._lock:
            if self._made[0] != now or not identity.is_known(self._config, now.current):
                made = identity.with_standing(self._config, lambda folder, now: (now, context_of(folder, now)))
                # before anybody meets the new key: a program on this computer that does reads the run file again, once
                key_change.settle_or_say(self._config, self._instance)
                self._made = made
            return self._made[1]

    def headers(self) -> dict:
        """What every answer to an allowed agent carries beside its own."""
        found = key_change.announced(self._config)
        return {next_key.HEADER: found.text()} if found else {}
