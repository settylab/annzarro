"""How the certificate of a web site is checked: by the computer's own judgement (truststore), which also knows the certificates a lab's IT has
put there. Python's own way looks for a file where its builder put one, and may find none: uv's Python found none on macOS 26. On macOS 15 the
frozen app did find some.

Only for connections to a site. An AnnZarro at its address for agents is known by its key (``annzarro.agent.bridge.transport.wrap_version1``),
and ``ssl`` itself is not changed for anybody else.

A Mac and Windows may ask the network while they judge. No time limit of ours reaches into that, and for a web dataset the other web reads of the
process wait meanwhile (``test_site_certificates.py`` measures it).
"""
import functools
import glob
import logging
import os
import ssl
import sys

logger = logging.getLogger(__name__)

#: Before it, threads that share a context could switch its check off (see pyproject.toml).
OLDEST = (0, 10, 5)


@functools.lru_cache(maxsize=None)
def _system_class():
    """The class of a context that asks the computer. Raises whatever stands in its way."""
    import truststore
    if tuple(int(part) for part in truststore.__version__.split(".")[:3]) < OLDEST:
        raise ImportError(f"truststore {truststore.__version__} is older than {'.'.join(map(str, OLDEST))}")

    class SiteContext(truststore.SSLContext):
        def wrap_socket(self, sock, *args, server_hostname=None, **how):          # a Mac's check takes a name in ASCII only
            return super().wrap_socket(sock, *args, server_hostname=server_hostname and server_hostname.encode("idna").decode(), **how)
    return SiteContext


def _system_context() -> ssl.SSLContext:
    context = _system_class()(ssl.PROTOCOL_TLS_CLIENT)
    if sys.version_info >= (3, 13):          # as ssl.create_default_context sets them; a Mac and Windows judge by their own rules
        context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN | ssl.VERIFY_X509_STRICT
    if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
        raise ImportError("it makes a context that does not check")
    return context


@functools.lru_cache(maxsize=None)
def _say_once(why: str) -> None:
    logger.warning("The computer's own check of certificates cannot be used (%s); Python's is.", why)


def _user_named_some() -> bool:
    """Whether the variables that Python and OpenSSL follow name certificates. A Mac's and Windows' own check do not look there."""
    return os.path.isfile(os.environ.get("SSL_CERT_FILE", "")) or any(
        folder and glob.glob(os.path.join(glob.escape(folder), "*")) for folder in os.environ.get("SSL_CERT_DIR", "").split(os.pathsep))


def site_context(ca_file=None) -> ssl.SSLContext:
    """Chain and name are always checked. ``ca_file``: the file of an authority; OSError where it cannot be read. Who gives one, or names some
    in SSL_CERT_FILE or SSL_CERT_DIR, has said whom to trust: Python's own check then, since a Mac refuses a home-made certificate that does not
    say it is a server's, whoever signed it. Python's own also wherever anything about the computer's is not as it should be."""
    if not ca_file and not _user_named_some():
        try:
            return _system_context()
        except Exception as error:  # noqa: BLE001
            _say_once(f"{type(error).__name__}: {error}")
    context = ssl.create_default_context()
    if ca_file:
        context.load_verify_locations(cafile=ca_file)
    return context


#: The one context of a process, for a library that keeps its connections by the options they were made with.
shared_site_context = functools.lru_cache(maxsize=None)(site_context)


def who_checks() -> str:
    """For the log of a start."""
    if type(site_context()) is ssl.SSLContext:
        return "Python's own check"
    import truststore
    return f"this computer's own check (truststore {truststore.__version__})"
