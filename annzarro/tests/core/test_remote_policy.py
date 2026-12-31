"""Unit tests for remote dataset dispatch and the remote-store access policy.

No network: every test here either refuses before a request is made or stubs
the opener. The HTTP round trip is covered by
``annzarro/tests/integration/test_remote_http_store.py``.
"""

import ssl
import sys

import pytest

import annzarro.core as core
from annzarro.core import remote
from annzarro.core.remote import (
    RemoteAccessDenied,
    RemoteDependencyError,
    RemotePolicy,
    is_remote_path,
    remote_scheme,
)

LOCAL = {"host": "127.0.0.1", "auth_enabled": False, "proxy_count": 0}


@pytest.fixture(autouse=True)
def _restore_policy():
    saved = remote.get_remote_policy()
    yield
    remote._policy = saved


# --------------------------------------------------------------------------
# path classification
# --------------------------------------------------------------------------

@pytest.mark.parametrize("path,scheme", [
    ("s3://bucket/data/pbmc.zarr", "s3"),
    ("S3://bucket/pbmc.zarr", "s3"),
    ("gs://bucket/pbmc.zarr", "gs"),
    ("gcs://bucket/pbmc.zarr", "gcs"),
    ("http://host/pbmc.zarr", "http"),
    ("https://host:8443/a/b/pbmc.zarr/", "https"),
    ("/data/pbmc.zarr", None),
    ("data/pbmc.zarr", None),
    ("C:\\data\\pbmc.zarr", None),
    ("file:///data/pbmc.zarr", None),
    ("ftp://host/pbmc.zarr", None),
    (None, None),
])
def test_remote_scheme(path, scheme):
    assert remote_scheme(path) == scheme
    assert is_remote_path(path) == (scheme is not None)


# --------------------------------------------------------------------------
# get_reader dispatch
# --------------------------------------------------------------------------

@pytest.fixture
def opened(monkeypatch):
    """Record remote opens instead of making them."""
    calls = []
    monkeypatch.setattr(core.zarr_reader, "_get_remote_root",
                        lambda url: calls.append(url) or object())
    return calls


@pytest.mark.parametrize("url", [
    "s3://bucket/pbmc.zarr",
    "gs://bucket/pbmc.zarr",
    "http://127.0.0.1:9/pbmc.zarr",
    "https://data.example.org/atlas/pbmc.zarr/",
    # a bucket prefix with no .zarr suffix is still a valid store root
    "s3://bucket/some/prefix",
])
def test_get_reader_sends_remote_urls_to_zarr_without_local_check(url, opened):
    assert core.get_reader(url) is core.zarr_reader
    assert opened == [url]


@pytest.mark.parametrize("scheme", sorted(remote.REMOTE_SCHEMES))
def test_every_remote_scheme_skips_the_local_format_check(scheme, opened, monkeypatch):
    """_get_root once listed s3/http/https by hand, so gs:// and gcs:// URLs
    were stat'ed as local directories before being opened remotely."""
    def local_check(path):
        raise AssertionError(f"local format check on {path}")
    # the module, not core.zarr_reader (the reader instance of that name)
    monkeypatch.setattr(sys.modules["annzarro.core.zarr_reader"], "zarr_format_problem", local_check)
    url = f"{scheme}://bucket/pbmc.zarr"
    core.zarr_reader._get_root(url)
    assert opened == [url]


@pytest.mark.parametrize("url", [
    "s3://bucket/pbmc.h5ad",
    "https://data.example.org/pbmc.H5AD",
    "http://host/pbmc.h5ad/",
])
def test_get_reader_refuses_remote_h5ad(url, opened):
    with pytest.raises(ValueError, match="Remote .h5ad files are not supported"):
        core.get_reader(url)
    assert opened == []


def test_get_reader_local_paths_unchanged(tmp_path):
    with pytest.raises(FileNotFoundError):
        core.get_reader(str(tmp_path / "missing.zarr"))
    store = tmp_path / "ok.zarr"
    store.mkdir()
    assert core.get_reader(str(store)) is core.zarr_reader
    h5 = tmp_path / "ok.h5ad"
    h5.write_bytes(b"")
    assert core.get_reader(str(h5)) is core.h5ad_reader_obj


def test_get_reader_enforces_policy_before_any_request(monkeypatch):
    remote.configure_remote_policy({"host": "0.0.0.0"}, environ={})

    def boom(*a, **k):  # pragma: no cover - must not be reached
        raise AssertionError("a refused URL must not be opened")

    monkeypatch.setattr(remote.zarr, "open_group", boom)
    monkeypatch.setattr(remote.zarr, "open_consolidated", boom, raising=False)
    with pytest.raises(RemoteAccessDenied):
        core.get_reader("https://169.254.169.254/latest/meta-data.zarr")


# --------------------------------------------------------------------------
# policy resolution
# --------------------------------------------------------------------------

def _policy(environ=None, **config):
    return RemotePolicy.from_config(config, environ=environ or {})


def test_auto_allows_local_single_user_server():
    p = _policy(**LOCAL)
    assert p.enabled and not p.restricted
    p.check("https://anywhere.example.org/x.zarr")
    p.check("http://localhost:8080/x.zarr")


@pytest.mark.parametrize("override", [
    {"auth_enabled": True},
    {"host": "0.0.0.0"},
    {"host": "lab-server.internal"},
    {"proxy_count": 1},
])
def test_auto_disables_remote_on_hosted_server(override):
    p = _policy(**{**LOCAL, **override})
    assert not p.enabled
    with pytest.raises(RemoteAccessDenied, match="disabled"):
        p.check("s3://bucket/x.zarr")


def test_auto_follows_explicit_hosted_setting():
    # server.hosted is the switch the WSGI entry point sets; it must decide
    # remote access the same way it decides path confinement.
    assert not _policy(**{**LOCAL, "hosted": True}).enabled
    p = _policy(**{**LOCAL, "host": "0.0.0.0", "hosted": False})
    assert p.enabled and not p.restricted


def test_auto_hosted_with_allowlist_allows_only_the_allowlist():
    p = _policy(**{**LOCAL, "auth_enabled": True,
                   "remote_allowlist": ["s3://lab-bucket/atlases/", "https://Data.Example.org"]})
    assert p.enabled and p.restricted
    p.check("s3://lab-bucket/atlases/pbmc.zarr")
    p.check("s3://lab-bucket/atlases")
    p.check("https://data.example.org/any/where.zarr")
    for url in [
        "s3://lab-bucket/other/pbmc.zarr",          # outside the prefix
        "s3://lab-bucket/atlases-private/x.zarr",   # prefix but not a path boundary
        "s3://lab-bucket-evil/atlases/x.zarr",      # bucket name prefix
        "https://data.example.org.evil.com/x.zarr", # host name prefix
        "http://data.example.org/x.zarr",           # scheme downgrade
        "https://data.example.org:8443/x.zarr",     # different port
        "gs://lab-bucket/atlases/x.zarr",           # different scheme
    ]:
        with pytest.raises(RemoteAccessDenied):
            p.check(url)


def test_allowlist_cannot_be_escaped_with_dot_segments():
    p = _policy(**LOCAL, remote_allowlist="https://data.example.org/public/")
    with pytest.raises(ValueError, match=r"'\.\.'"):
        p.check("https://data.example.org/public/../private/x.zarr")


def test_explicit_allow_and_deny():
    assert _policy(**{**LOCAL, "auth_enabled": True}, remote_stores="allow").enabled
    assert not _policy(**LOCAL, remote_stores="deny").enabled
    assert not _policy(**LOCAL, remote_stores=False).enabled
    # deny wins over an allowlist
    p = _policy(**LOCAL, remote_stores="deny", remote_allowlist=["s3://b/"])
    with pytest.raises(RemoteAccessDenied):
        p.check("s3://b/x.zarr")


def test_environment_overrides_config():
    env = {"ANNZARRO_REMOTE_STORES": "deny"}
    assert not _policy(env, **LOCAL, remote_stores="allow").enabled
    env = {"ANNZARRO_REMOTE_ALLOWLIST": "s3://a/, https://b.org/x/"}
    p = _policy(env, **{**LOCAL, "auth_enabled": True})
    assert p.enabled
    p.check("https://b.org/x/y.zarr")
    env = {"ANNZARRO_REMOTE_CREDENTIALS": "environment"}
    assert _policy(env, **LOCAL).credentials == "environment"


@pytest.mark.parametrize("config", [
    {"remote_stores": "maybe"},
    {"remote_credentials": "root"},
    {"remote_allowlist": ["/local/path"]},
    {"remote_allowlist": ["https://user:pw@host/"]},
])
def test_invalid_config_is_rejected(config):
    with pytest.raises(ValueError):
        _policy(**LOCAL, **config)


@pytest.mark.parametrize("url,match", [
    ("https://user:secret@host/x.zarr", "credentials"),
    ("https://host/x.zarr?X-Amz-Signature=abc", "query string"),
    ("https://host/x.zarr#frag", "query string"),
    ("s3:///x.zarr", "no host"),
])
def test_url_shapes_that_would_leak_or_mislead_are_refused(url, match):
    with pytest.raises(ValueError, match=match):
        _policy(**LOCAL).check(url)


def test_refusal_message_does_not_echo_credentials():
    with pytest.raises(ValueError) as info:
        _policy(**LOCAL).check("https://user:hunter2@host/x.zarr")
    assert "hunter2" not in str(info.value)


# --------------------------------------------------------------------------
# credentials -> storage options
# --------------------------------------------------------------------------

def test_storage_options_default_to_anonymous():
    pytest.importorskip("aiohttp")  # the [remote] extra
    p = _policy(**LOCAL)
    assert p.storage_options("s3://b/x.zarr")["anon"] is True
    assert p.storage_options("gs://b/x.zarr")["token"] == "anon"
    # plain HTTP has no credentials; only the 403-as-missing hook, timeouts and the check of the site's certificate
    opts = p.storage_options("https://h/x.zarr")
    assert set(opts) == {"client_kwargs", "ssl"}
    assert opts["ssl"].verify_mode == ssl.CERT_REQUIRED and opts["ssl"].check_hostname
    assert p.storage_options("https://h/x.zarr")["ssl"] is opts["ssl"], "another one each time would make a new connection pool each time"
    assert opts["client_kwargs"]["raise_for_status"] is remote._http_status


def test_storage_options_environment_uses_backend_credential_chain():
    pytest.importorskip("aiohttp")  # the [remote] extra
    p = _policy(**LOCAL, remote_credentials="environment")
    # no explicit keys: s3fs/gcsfs fall back to env vars, profiles, roles
    assert "anon" not in p.storage_options("s3://b/x.zarr")
    assert "token" not in p.storage_options("gs://b/x.zarr")


# --------------------------------------------------------------------------
# timeouts
# --------------------------------------------------------------------------

def test_timeouts_default_and_reach_every_backend():
    pytest.importorskip("aiohttp")
    p = _policy(**LOCAL)
    assert (p.connect_timeout, p.read_timeout) == (10.0, 30.0)
    p = _policy(**LOCAL, remote_connect_timeout_s=3, remote_read_timeout_s="7.5")
    s3 = p.storage_options("s3://b/x.zarr")["config_kwargs"]
    assert (s3["connect_timeout"], s3["read_timeout"]) == (3.0, 7.5)
    for url, timeout in [
        ("gs://b/x.zarr", lambda o: o["requests_timeout"]),
        ("https://h/x.zarr", lambda o: o["client_kwargs"]["timeout"]),
    ]:
        t = timeout(p.storage_options(url))
        # per-socket bounds, not a cap on a whole (possibly large) transfer
        assert (t.sock_connect, t.sock_read, t.total) == (3.0, 7.5, None)
    t = _policy(**LOCAL, remote_allowlist=["https://h/"],
                remote_read_timeout_s=2).storage_options("https://h/x.zarr")
    assert t["client_kwargs"]["timeout"].sock_read == 2.0


def test_timeout_environment_override_and_validation():
    env = {"ANNZARRO_REMOTE_CONNECT_TIMEOUT": "1", "ANNZARRO_REMOTE_READ_TIMEOUT": "2"}
    p = _policy(env, **LOCAL, remote_read_timeout_s=99)
    assert (p.connect_timeout, p.read_timeout) == (1.0, 2.0)
    for bad in (0, -1, "soon"):
        with pytest.raises(ValueError, match="remote_read_timeout_s"):
            _policy(**LOCAL, remote_read_timeout_s=bad)


def test_chunk_cache_budget():
    assert _policy(**LOCAL).chunk_cache_mb == 256
    assert _policy(**LOCAL, remote_chunk_cache_mb=0).chunk_cache_mb == 0
    assert _policy({"ANNZARRO_REMOTE_CHUNK_CACHE_MB": "64"}, **LOCAL).chunk_cache_mb == 64
    for bad in (-1, "lots"):
        with pytest.raises(ValueError, match="remote_chunk_cache_mb"):
            _policy(**LOCAL, remote_chunk_cache_mb=bad)


def test_is_timeout_sees_through_wrapping():
    class ReadTimeoutError(Exception):  # botocore's is not a TimeoutError
        pass

    assert remote.is_timeout(TimeoutError())
    assert remote.is_timeout(ReadTimeoutError())
    try:
        try:
            raise TimeoutError("socket")
        except TimeoutError as inner:
            raise RuntimeError("zarr wrapped it") from inner
    except RuntimeError as outer:
        assert remote.is_timeout(outer)
    assert not remote.is_timeout(RuntimeError("no"))
    assert not remote.is_timeout(FileNotFoundError("missing"))


def test_allowlisted_http_does_not_follow_redirects():
    pytest.importorskip("aiohttp")  # the [remote] extra
    p = _policy(**LOCAL, remote_allowlist=["https://h/"])
    opts = p.storage_options("https://h/x.zarr")
    assert opts["allow_redirects"] is False
    assert opts["client_kwargs"]["raise_for_status"] is remote._http_status_restricted


def test_http_403_reads_as_a_missing_key_and_redirects_as_refusal():
    import asyncio

    class Resp:
        def __init__(self, status):
            self.status, self.url = status, "https://h/x.zarr/.zattrs"

    run = asyncio.run
    assert run(remote._http_status(Resp(200))) is None
    assert run(remote._http_status(Resp(302))) is None
    with pytest.raises(FileNotFoundError):
        run(remote._http_status(Resp(403)))
    with pytest.raises(RemoteAccessDenied, match="redirect"):
        run(remote._http_status_restricted(Resp(302)))
    with pytest.raises(FileNotFoundError):
        run(remote._http_status_restricted(Resp(403)))


def test_policy_description_contains_no_secrets(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "s3cr3t-value")
    p = _policy(**LOCAL, remote_credentials="environment")
    assert "s3cr3t-value" not in p.describe()


# --------------------------------------------------------------------------
# missing optional dependencies
# --------------------------------------------------------------------------

def test_missing_backend_names_the_extra(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "s3fs":
            raise ImportError("No module named 's3fs'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RemoteDependencyError, match=r"annzarro\[remote\]") as info:
        remote.open_remote_group("s3://bucket/x.zarr", policy=_policy(**LOCAL))
    assert isinstance(info.value, ImportError)
    assert "s3fs" in str(info.value)


# --------------------------------------------------------------------------
# the per-request deadline
# --------------------------------------------------------------------------

HOSTED = {"host": "0.0.0.0", "auth_enabled": True, "proxy_count": 1}


def test_request_timeout_defaults_to_120_hosted_and_600_single_user():
    assert _policy(**HOSTED).request_timeout == 120.0
    assert _policy(**LOCAL).request_timeout == 600.0
    assert _policy(hosted=True).request_timeout == 120.0
    assert _policy(hosted=False, host="0.0.0.0").request_timeout == 600.0
    assert _policy().request_timeout == 600.0  # no config at all is a library user


def test_request_timeout_explicit_applies_everywhere_and_zero_is_off():
    for config in (HOSTED, LOCAL):
        assert _policy(**config, remote_request_timeout_s=45).request_timeout == 45.0
        assert _policy(**config, remote_request_timeout_s="2.5").request_timeout == 2.5
        assert _policy(**config, remote_request_timeout_s=0).request_timeout is None


def test_request_timeout_environment_override_and_validation():
    env = {remote.ENV_REQUEST_TIMEOUT: "9"}
    assert _policy(env, **HOSTED, remote_request_timeout_s=99).request_timeout == 9.0
    assert _policy({remote.ENV_REQUEST_TIMEOUT: "0"}, **HOSTED).request_timeout is None
    for bad in (-1, "soon"):
        with pytest.raises(ValueError, match="remote_request_timeout_s"):
            _policy(**LOCAL, remote_request_timeout_s=bad)


def test_describe_names_the_request_limit():
    assert "request=120s" in _policy(**HOSTED, remote_stores="allow").describe()
    assert "request=off" in _policy(**LOCAL, remote_request_timeout_s=0).describe()
