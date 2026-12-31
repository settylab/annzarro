"""AnnZarro's own key and certificate (annzarro/server/agent/identity.py): what is made, with which rights, what stops a start, and that
nothing ever puts another key in the place of one that was there."""
import datetime as dt
import errno
import json
import logging
import multiprocessing
import os
import ssl
import stat
import subprocess
import sys
import threading
import traceback

import pytest

from annzarro import cli
from annzarro.agent import fingerprint, keys
from annzarro.server import atomic_store
from annzarro.server.agent import identity, owner

x509 = pytest.importorskip("cryptography.x509")
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

INSTANCE = "0123456789abcdef" * 2
KINDS = ("key", "crt", "identity.json")
posix = pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX permissions")


@pytest.fixture
def state(tmp_path):
    path = tmp_path / "state"
    path.mkdir(mode=0o700)
    return path


def _config(state):
    return {"state_dir": str(state)}


def _folder(state):
    return state / "agent-identity"


def _prepare(state):
    return identity.prepare(_config(state), INSTANCE)


def _refused(state, call=_prepare):
    with pytest.raises(identity.IdentityError) as error:
        call(state)
    return error.value.problem


def _file(state, kind):
    """The one file of this kind in the folder."""
    found = [p for p in _folder(state).iterdir() if p.name == kind or p.name.endswith("." + kind)]
    assert len(found) == 1, found
    return found[0]


def _names(made):
    return {f"{made.fingerprint}.key", f"{made.fingerprint}.crt", "identity.json"}


def _contents(state):
    return {p.name: p.read_bytes() for p in _folder(state).iterdir() if not p.name.endswith(".lock")}


def _mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def _certificate(state):
    return x509.load_pem_x509_certificate(_file(state, "crt").read_bytes())


# ---- what is made ---------------------------------------------------------------------------------------------------------------

def test_the_first_start_makes_a_p384_key_its_certificate_and_the_record(state):
    made = _prepare(state)
    folder = _folder(state)
    key = serialization.load_pem_private_key(made.key_file.read_bytes(), password=None)
    assert isinstance(key.curve, ec.SECP384R1) and b"BEGIN PRIVATE KEY" in made.key_file.read_bytes()
    spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    assert made.fingerprint == fingerprint.of(spki, "AZS1")
    assert (made.key_file, made.certificate_file) == (folder / f"{made.fingerprint}.key", folder / f"{made.fingerprint}.crt")
    record = json.loads((folder / "identity.json").read_text(encoding="utf-8"))
    assert dt.datetime.fromisoformat(record.pop("made")).tzinfo is not None
    assert record == {"version": 1, "current": made.fingerprint, "next": None, "issuers": []}


def test_the_certificate_is_the_contracts(state):
    _prepare(state)
    found = _certificate(state)
    assert found.subject == found.issuer and found.subject.rfc4514_string() == f"CN=AnnZarro {INSTANCE}"
    assert isinstance(found.signature_hash_algorithm, hashes.SHA384)
    assert found.not_valid_after_utc == dt.datetime(9999, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc)
    assert b"99991231235959Z" in found.public_bytes(serialization.Encoding.DER)
    constraints = found.extensions.get_extension_for_class(x509.BasicConstraints)
    assert constraints.critical and constraints.value.ca and constraints.value.path_length == 0
    usage = found.extensions.get_extension_for_class(x509.KeyUsage)
    said = [n for n in ("digital_signature", "key_cert_sign", "content_commitment", "key_encipherment", "data_encipherment",
                        "key_agreement", "crl_sign") if getattr(usage.value, n)]
    assert usage.critical and said == ["digital_signature", "key_cert_sign"]


def test_later_starts_and_readers_find_the_same_and_write_nothing(state):
    made, before = _prepare(state), _contents(state)
    times = {n: os.stat(_folder(state) / n).st_mtime_ns for n in before}
    assert _prepare(state) == made == identity.read(_config(state))
    assert _contents(state) == before and {n: os.stat(_folder(state) / n).st_mtime_ns for n in before} == times


def test_reading_makes_no_key(state):
    problem = _refused(state, lambda s: identity.read(_config(s)))
    assert "has no key" in problem and list(state.iterdir()) == []
    _folder(state).mkdir(mode=0o700)
    assert "has no key" in _refused(state, lambda s: identity.read(_config(s))) and _contents(state) == {}


# ---- the rights of every file ---------------------------------------------------------------------------------------------------

@posix
@pytest.mark.parametrize("umask", [0o000, 0o022, 0o077, 0o277])
def test_the_folder_is_0700_and_every_file_0600_whatever_the_umask(state, umask):
    old = os.umask(umask)
    try:
        made = _prepare(state)
    finally:
        os.umask(old)
    folder = _folder(state)
    assert _mode(folder) == 0o700
    modes = {p.name: _mode(p) for p in folder.iterdir()}
    assert _names(made) <= set(modes) and {n: m for n, m in modes.items() if m & 0o077} == {}
    assert {modes[n] for n in _names(made)} == {0o600}


@posix
@pytest.mark.parametrize("mode", [0o750, 0o701, 0o770, 0o777])
@pytest.mark.parametrize("full", [False, True], ids=["empty", "with a key"])
def test_a_folder_others_can_reach_stops_the_start_and_is_not_repaired(state, mode, full):
    if full:
        _prepare(state)
    else:
        _folder(state).mkdir()
    os.chmod(_folder(state), mode)
    before = _contents(state)
    for call in (_prepare, lambda s: identity.read(_config(s))):
        problem = _refused(state, call)
        assert str(_folder(state)) in problem.reason and f"{mode:04o}" in problem.reason
    assert _mode(_folder(state)) == mode and _contents(state) == before
    subprocess.run(problem.fix, shell=True, check=True)
    assert _prepare(state).fingerprint.startswith("AZS1-"), "the command the user was given works"
    assert {n: c for n, c in _contents(state).items() if n in before} == before


@posix
@pytest.mark.parametrize("name", KINDS)
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o666])
def test_a_file_others_can_reach_stops_the_start_and_is_not_repaired(state, name, mode):
    made, before = _prepare(state), _contents(state)
    path = _file(state, name)
    os.chmod(path, mode)
    problem = _refused(state)
    assert str(path) in problem.reason and "new-key" in problem.advice
    assert _mode(path) == mode and _contents(state) == before
    subprocess.run(problem.fix, shell=True, check=True)
    assert _prepare(state) == made


@posix
@pytest.mark.parametrize("name", ["", *KINDS])
def test_what_belongs_to_another_user_stops_the_start(state, monkeypatch, name):
    _prepare(state)
    path = _file(state, name) if name else _folder(state)
    inode, before = os.stat(path).st_ino, _contents(state)
    mine = owner._is_mine
    monkeypatch.setattr(owner, "_is_mine", lambda st: st.st_ino != inode and mine(st))
    problem = _refused(state)
    assert str(path) in problem.reason and "belongs to" in problem.reason and problem.fix is None, "nothing takes it over"
    assert _contents(state) == before


@posix
@pytest.mark.parametrize("name", ["", *KINDS])
def test_a_link_stops_the_start_also_one_that_points_nowhere(state, tmp_path, name):
    _prepare(state)
    path = _file(state, name) if name else _folder(state)
    moved = tmp_path / "elsewhere"
    os.rename(path, moved)
    path.symlink_to(moved)
    assert "it is a link" in _refused(state).reason
    os.rename(moved, tmp_path / "gone")
    assert "it is a link" in _refused(state).reason and not moved.exists()


@posix
def test_a_pipe_in_the_place_of_the_key_is_not_waited_for(state):
    _prepare(state)
    path = _file(state, "key")
    os.unlink(path)
    os.mkfifo(path, 0o600)
    assert "cannot be trusted" in _refused(state)


@posix
def test_a_state_directory_others_can_write_gets_no_key(state):
    os.chmod(state, 0o777)
    assert "can be written by other users" in _refused(state)
    assert list(state.iterdir()) == []


# ---- several processes ----------------------------------------------------------------------------------------------------------

def _start(state, barrier, out):
    keys.new_key()                  # the library is loaded before the race, not in it
    barrier.wait(60)
    try:
        out.put(identity.prepare({"state_dir": state}, INSTANCE).fingerprint)
    except BaseException as error:  # the parent must not wait for an answer that never comes
        out.put(repr(error))


def test_processes_that_start_at_the_same_moment_make_one_key(state):
    ctx = multiprocessing.get_context("spawn")
    count, rounds = 4, 3
    for n in range(rounds):
        place = state / str(n)
        place.mkdir(mode=0o700)
        barrier, out = ctx.Barrier(count), ctx.Queue()
        procs = [ctx.Process(target=_start, args=(str(place), barrier, out)) for _ in range(count)]
        [p.start() for p in procs]
        answers = [out.get(timeout=90) for _ in procs]
        [p.join(30) for p in procs]
        assert set(answers) == {identity.read(_config(place)).fingerprint}, answers
        assert set(_contents(place)) == _names(identity.read(_config(place))), "no temporary file stays"


def test_a_start_that_cannot_get_the_lock_says_so(state, monkeypatch):
    _prepare(state)
    monkeypatch.setattr(atomic_store, "DEFAULT_LOCK_TIMEOUT", 0.05)
    with atomic_store.locked(str(_folder(state) / "identity.json")):
        said = []
        t = threading.Thread(target=lambda: said.append(_refused(state)))
        t.start(), t.join(30)
    assert said and "another program holds" in said[0]


# ---- a key that cannot be read --------------------------------------------------------------------------------------------------

def _pem(key, password=None):
    how = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, how)


BAD_KEYS = {
    "cut short": lambda pem: pem[:len(pem) // 2],
    "last line gone": lambda pem: pem[:pem.rindex(b"-----END")],
    "empty": lambda pem: b"",
    "P-256": lambda pem: _pem(ec.generate_private_key(ec.SECP256R1())),
    "Ed25519": lambda pem: _pem(ed25519.Ed25519PrivateKey.generate()),
    "encrypted": lambda pem: _pem(ec.generate_private_key(ec.SECP384R1()), b"password"),
    "public half": lambda pem: serialization.load_pem_private_key(pem, None).public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    "not a key": lambda pem: b"\x00\xff" * 100,
    "another P-384 key": lambda pem: _pem(ec.generate_private_key(ec.SECP384R1())),
}


@pytest.mark.parametrize("recorded", [True, False], ids=["", "no record"])
@pytest.mark.parametrize("case", BAD_KEYS)
def test_a_key_that_cannot_be_used_stops_the_start_and_is_left_as_it_is(state, case, recorded):
    _prepare(state)
    path = _file(state, "key")
    path.write_bytes(BAD_KEYS[case](path.read_bytes()))
    if not recorded:
        os.unlink(_folder(state) / "identity.json")
    before = _contents(state)
    for call in (_prepare, lambda s: identity.read(_config(s)))[:2 if recorded else 1]:
        problem = _refused(state, call)
        assert "key cannot be read" in problem and str(path) in problem.advice and "new-key --now" in problem.advice
    assert _contents(state) == before


@pytest.mark.parametrize("case", [c for c in BAD_KEYS if c != "another P-384 key"])
def test_only_a_whole_p384_key_is_read_as_one(case):
    """Without the help of a file name: the agent's side reads its keys with the same function."""
    key = keys.new_key()
    assert keys.spki(keys.from_pem(keys.to_pem(key)).public_key()) == keys.spki(key.public_key())
    with pytest.raises(ValueError) as error:
        keys.from_pem(BAD_KEYS[case](keys.to_pem(key)))
    assert str(error.value) == "Not a P-384 private key."


@pytest.mark.parametrize("left", [["crt"], ["identity.json"], ["crt", "identity.json"]], ids="+".join)
def test_a_key_that_is_gone_is_not_made_again_while_anything_of_it_is_left(state, left):
    _prepare(state)
    for kind in set(KINDS) - set(left):
        os.unlink(_file(state, kind))
    before = _contents(state)
    assert "it is gone" in _refused(state)
    _refused(state, lambda s: identity.read(_config(s)))
    assert _contents(state) == before


def test_without_the_record_nothing_chooses_between_two_keys(state):
    _prepare(state)
    identity._new_key(_folder(state))
    os.unlink(_folder(state) / "identity.json")
    before = _contents(state)
    assert len(before) == 3 and "it alone says which key is current" in _refused(state) and _contents(state) == before


def test_another_key_beside_the_current_one_changes_nothing_until_the_record_names_it(state):
    """What a change of the key is built on: write the new one whole, then replace one file. Both certificates have one name, and the
    agents' name their issuer's key, so a server that is given both takes the agents of either key, in either order."""
    old, folder = _prepare(state), _folder(state)
    agents = [_agent_certificate(state, old)]
    name = identity._new_key(folder)
    identity._frame(folder, name, INSTANCE)
    assert name != old.fingerprint and identity.read(_config(state)) == old == _prepare(state)
    identity._make_current(folder, name)
    new = identity.read(_config(state))
    assert new.fingerprint == name and _prepare(state) == new
    agents.append(_agent_certificate(state, new))
    for agent in agents:
        for issuers in ((old, new), (new, old)):
            assert fingerprint.matches(name, _handshake(new, agent, issuers), "AZS1")
    with pytest.raises(ssl.SSLError):
        _handshake(new, agents[0], (new,))


@pytest.mark.parametrize("text", ["", "{", "[]", "{}", '{"version": 2, "current": "AZS2-X"}', '{"version": 1, "current": null}',
                                  '{"version": 1, "current": "../../elsewhere"}', '{"version": 1}', "\x00"])
def test_a_record_that_cannot_be_read_stops_the_start(state, text):
    _prepare(state)
    (_folder(state) / "identity.json").write_text(text, encoding="utf-8")
    before = _contents(state)
    assert "identity.json" in _refused(state).reason and _contents(state) == before


def test_nothing_of_the_key_is_in_an_error_a_log_or_a_repr(state, caplog):
    caplog.set_level(logging.DEBUG)
    made = _prepare(state)
    said = [repr(made), str(made)]
    path = _file(state, "key")
    whole = path.read_bytes()
    for case, change in BAD_KEYS.items():
        path.write_bytes(change(whole))
        try:
            _prepare(state)
        except identity.IdentityError as error:
            said += [str(error), repr(error), "".join(traceback.format_exception(error))]
        else:
            pytest.fail(case)
    text = "\n".join([*said, caplog.text])
    body = "".join(whole.decode().splitlines()[1:-1])
    assert caplog.records and len(body) > 200
    assert [body[i:i + 12] for i in range(len(body) - 12) if body[i:i + 12] in text] == []


# ---- a full disk ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("nth,left", [(1, []), (2, ["key"]), (3, ["crt", "key"])], ids=["key", "certificate", "record"])
def test_a_full_disk_stops_the_start_with_a_sentence_and_the_next_one_completes_it(state, monkeypatch, nth, left):
    real, files = os.fsync, []

    def full(fd):
        if stat.S_ISREG(os.fstat(fd).st_mode):
            files.append(fd)
            if len(files) == nth:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        return real(fd)
    monkeypatch.setattr(os, "fsync", full)
    problem = _refused(state)
    assert len(files) == nth and "could not read or write its key" in problem and "log says why" in problem
    before = _contents(state)
    assert sorted(n.rsplit(".")[-1] for n in before) == left, "whole files only, and no temporary one"
    monkeypatch.setattr(os, "fsync", real)
    made = _prepare(state)
    after = _contents(state)
    assert set(after) == _names(made) and {n: after[n] for n in before} == before
    assert json.loads(after["identity.json"])["current"] == made.fingerprint


# ---- the certificate is renewed, the key stays ----------------------------------------------------------------------------------

def _agent_certificate(state, made):
    """A client certificate this key signs now, with its own key, in one file for ``ssl``."""
    issuer = serialization.load_pem_private_key(made.key_file.read_bytes(), None)
    frame = x509.load_pem_x509_certificate(made.certificate_file.read_bytes())
    key, now = ec.generate_private_key(ec.SECP384R1()), dt.datetime.now(dt.timezone.utc)
    signed = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "grant")]))
              .issuer_name(frame.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=30))
              .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
              .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(
                  frame.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value), critical=False).sign(issuer, hashes.SHA384()))
    path = state / f"agent-{made.fingerprint}.pem"
    path.write_bytes(_pem(key) + signed.public_bytes(serialization.Encoding.PEM))
    return path


def _handshake(made, client_file, issuers=None):
    """TLS 1.3 in memory between this identity and an agent; returns the SubjectPublicKeyInfo the agent saw."""
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.minimum_version = ssl.TLSVersion.TLSv1_3
    server.load_cert_chain(made.certificate_file, made.key_file)
    for issuer in issuers or (made,):
        server.load_verify_locations(issuer.certificate_file)
    server.verify_mode = ssl.CERT_REQUIRED
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.check_hostname, client.verify_mode = False, ssl.CERT_NONE
    client.load_cert_chain(client_file)
    a, b = ssl.MemoryBIO(), ssl.MemoryBIO()
    ends = [client.wrap_bio(a, b), server.wrap_bio(b, a, server_side=True)]
    for _ in range(10):
        for end in list(ends):
            try:
                end.do_handshake()
                ends.remove(end)
                if end.server_side:
                    assert end.getpeercert()["subject"] == ((("commonName", "grant"),),)
                else:
                    seen = x509.load_der_x509_certificate(end.getpeercert(binary_form=True))
            except ssl.SSLWantReadError:
                pass
    assert ends == []
    return seen.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def _of_another_key(state):
    key = ec.generate_private_key(ec.SECP384R1())
    return identity._certificate(key, INSTANCE)


def _ending(state, days):
    """As this key's own certificate, ending in ``days``."""
    key = serialization.load_pem_private_key(_file(state, "key").read_bytes(), None)
    old, now = _certificate(state), dt.datetime.now(dt.timezone.utc)
    return (x509.CertificateBuilder().subject_name(old.subject).issuer_name(old.subject).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=3650)).not_valid_after(now + dt.timedelta(days=days))
            .sign(key, hashes.SHA384()).public_bytes(serialization.Encoding.PEM))


def _bit_flipped(state):
    der = bytearray(_certificate(state).public_bytes(serialization.Encoding.DER))
    der[-5] ^= 1
    return ssl.DER_cert_to_PEM_cert(bytes(der)).encode()


OLD_CERTIFICATES = {"gone": None, "empty": lambda s: b"", "cut short": lambda s: _file(s, "crt").read_bytes()[:300],
                    "of another key": _of_another_key, "ended": lambda s: _ending(s, -1), "in its last year": lambda s: _ending(s, 100),
                    "damaged": _bit_flipped}


@pytest.mark.parametrize("case", OLD_CERTIFICATES)
def test_a_certificate_is_made_again_around_the_same_key_and_agents_go_on(state, case):
    made = _prepare(state)
    agent, path = _agent_certificate(state, made), made.certificate_file
    old_key, old_record = made.key_file.read_bytes(), (_folder(state) / "identity.json").read_bytes()
    if OLD_CERTIFICATES[case] is None:
        os.unlink(path)
    else:
        path.write_bytes(OLD_CERTIFICATES[case](state))
    before = path.read_bytes() if path.exists() else None
    assert _prepare(state) == made and path.read_bytes() != before
    assert made.key_file.read_bytes() == old_key and (_folder(state) / "identity.json").read_bytes() == old_record
    if hasattr(os, "getuid"):
        assert _mode(path) == 0o600
    assert fingerprint.matches(made.fingerprint, _handshake(made, agent), "AZS1"), "the agent's certificate of before still passes"


def test_another_instance_name_gives_another_certificate_and_the_same_key(state):
    made = _prepare(state)
    assert identity.prepare(_config(state), "f" * 32) == made
    assert _certificate(state).subject.rfc4514_string() == "CN=AnnZarro " + "f" * 32


# ---- a clock that is wrong ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("year", [1970, 2001, 2100, 9998])
def test_a_start_with_a_wrong_clock_makes_a_certificate_that_is_good_when_the_clock_is_put_right(state, monkeypatch, year):
    class Wrong(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(year, 1, 2, tzinfo=tz)
    with monkeypatch.context() as patched:
        patched.setattr(identity, "datetime", Wrong)
        made = _prepare(state)
    assert json.loads((_folder(state) / "identity.json").read_text(encoding="utf-8"))["made"].startswith(str(year)), "the clock was wrong"
    before = _contents(state)
    assert fingerprint.matches(made.fingerprint, _handshake(made, _agent_certificate(state, made)), "AZS1")
    assert _prepare(state) == made and _contents(state) == before, "nothing is made again when the clock moves"
    assert _certificate(state).not_valid_before_utc.year == 1970


# ---- without the library, and the command ---------------------------------------------------------------------------------------

def test_a_python_without_the_library_gets_a_sentence(state, monkeypatch):
    for name in [m for m in sys.modules if m.split(".")[0] == "cryptography"]:
        monkeypatch.setitem(sys.modules, name, None)
    assert "`cryptography` cannot be loaded" in _refused(state)
    assert not _folder(state).exists()


def _command(monkeypatch, capsys, state):
    monkeypatch.setattr("sys.argv", ["annzarro", "agent", "fingerprint", "--state-dir", str(state)])
    try:
        rc = cli.main()
    except SystemExit as end:
        rc = end.code
    return rc or 0, *capsys.readouterr()


def test_the_command_prints_the_fingerprint_and_nothing_else(state, monkeypatch, capsys):
    made, before = _prepare(state), _contents(state)
    rc, out, err = _command(monkeypatch, capsys, state)
    assert (rc, out, err) == (0, made.fingerprint + "\n", "") and _contents(state) == before


def test_the_command_says_why_there_is_none(state, monkeypatch, capsys):
    rc, out, err = _command(monkeypatch, capsys, state)
    assert (rc, out) == (1, "") and "has no key" in err and "Traceback" not in err and list(state.iterdir()) == []
    _prepare(state)
    _file(state, "key").write_bytes(b"")
    rc, out, err = _command(monkeypatch, capsys, state)
    assert (rc, out) == (1, "") and "cannot be read" in err and "Traceback" not in err


def test_a_record_of_a_later_version_is_not_read(state):
    _prepare(state)
    path = _folder(state) / "identity.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "version": 2}), encoding="utf-8")
    assert "identity.json" in _refused(state).reason


@pytest.mark.parametrize("old,new", [(b"\x2a\x86\x48\xce\x3d\x02\x01", b"\x2a\x86\x48\xce\x3d\x02\x03"),
                                     (b"\xa0\x03\x02\x01\x02", b"\xa0\x03\x02\x01\x03")], ids=["key type", "version"])
def test_a_damaged_certificate_of_any_kind_is_made_again(state, old, new):
    made = _prepare(state)
    der = _certificate(state).public_bytes(serialization.Encoding.DER)
    assert old in der
    made.certificate_file.write_bytes(ssl.DER_cert_to_PEM_cert(der.replace(old, new, 1)).encode())
    assert _prepare(state) == made and _certificate(state).not_valid_before_utc.year == 1970


def test_a_second_certificate_in_the_file_goes(state):
    made = _prepare(state)
    made.certificate_file.write_bytes(made.certificate_file.read_bytes() + _of_another_key(state))
    _prepare(state)
    assert made.certificate_file.read_bytes().count(b"BEGIN") == 1


@pytest.mark.parametrize("full", [0o755, 0o640], ids=["the folder", "a file"])
def test_one_command_closes_the_whole_folder(state, full):
    """After a copy that opened everything, the user is sent once and not once for each file."""
    _prepare(state)
    folder = _folder(state)
    if full == 0o755:
        os.chmod(folder, 0o755)
    for path in folder.iterdir():
        os.chmod(path, 0o640)
    command = _refused(state).fix
    assert command == f"chmod -R go-rwx {folder}"
    subprocess.run(command.split(), check=True)
    _prepare(state)


@pytest.mark.parametrize("version,good", [("45.0.7", False), ("3.4.8", False), ("46.0.0", True), ("100.0", True)])
def test_a_library_that_is_too_old_is_said_at_the_first_start(state, monkeypatch, caplog, version, good):
    import cryptography
    import cryptography.hazmat.bindings.openssl.binding  # noqa: F401  (loaded first: it compares this version with its binary's)
    monkeypatch.setattr(cryptography, "__version__", version)
    if good:
        assert _prepare(state)
        return
    assert _refused(state).reason == "the Python library `cryptography` cannot be loaded" and version in caplog.text
    assert not _folder(state).exists()


def test_the_oldest_library_is_the_one_the_package_asks_for():
    import tomllib
    from pathlib import Path
    project = tomllib.loads((Path(__file__).resolve().parents[3] / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert f"cryptography>={identity.OLDEST_LIBRARY}" in project["dependencies"]


def test_what_a_killed_write_left_goes_at_the_next_start(state):
    made = _prepare(state)
    folder = _folder(state)
    left = [folder / f".{made.key_file.name}_abc.tmp", folder / ".identity.json_x.tmp"]
    for path in left:
        path.write_bytes(_pem(keys.new_key()))
        path.chmod(0o600)
    others = [folder / "notes.tmp", folder / ".hidden"]
    for path in others:
        path.write_text("mine", encoding="utf-8")
    before = _contents(state)
    identity.read(_config(state))
    assert all(p.exists() for p in left), "a reader changes nothing"
    assert _prepare(state) == made
    assert not any(p.exists() for p in left) and all(p.exists() for p in others) and len(_contents(state)) == len(before) - 2


def test_an_empty_folder_in_the_place_of_the_library_gets_the_sentence(state, monkeypatch):
    """What an uninstall can leave: Python imports it as a module without a version."""
    import cryptography
    monkeypatch.delattr(cryptography, "__version__")
    for call in (_prepare, lambda s: identity.read(_config(s))):
        assert _refused(state, call).reason == "the Python library `cryptography` cannot be loaded"
    assert not _folder(state).exists()
