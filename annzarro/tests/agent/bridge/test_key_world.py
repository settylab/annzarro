"""The tests' own AnnZarro (``key_world``) ends on every system."""
import socket

from annzarro.tests.agent.bridge.key_world import make, site      # noqa: F401  (fixtures)


def test_the_site_stops_where_a_closed_port_takes_two_seconds_to_refuse(site, monkeypatch):      # noqa: F811
    """As on Windows, which tries a refused connection of loopback again for about 2 seconds: a shorter limit ends first, and says only that."""
    real = socket.create_connection

    def slow(address, timeout=None, **more):
        try:
            return real(address, timeout, **more)
        except ConnectionRefusedError:
            if timeout is not None and timeout < 2.5:
                raise TimeoutError("timed out") from None
            raise
    monkeypatch.setattr(socket, "create_connection", slow)
    site.stop()
