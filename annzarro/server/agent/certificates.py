"""The certificates of agents (contract 0.10.0, 5.3). AnnZarro issues them with its own key, because Python's ``ssl`` takes no client
certificate whose issuer it was not given.

**Nothing is decided by a certificate.** It brings the agent's key through the handshake; the grant store says, by the key alone and at every
request, what it may do (:mod:`.key_check`). So none is kept here, and a lost one is issued again."""
from __future__ import annotations

from datetime import datetime, timezone

from annzarro.agent import keys

from . import identity
from .key_grants import Key, key_of

#: A fixed day long past: a certificate of a server whose clock was set back must not be "not valid yet".
BEGIN = datetime(2020, 1, 1, tzinfo=timezone.utc)


def issue(config, key: Key, grant_id: str, ends_ts: float) -> str:
    """The certificate of ``key`` (PEM), valid to the end of its grant. Raises ``identity.IdentityError`` where AnnZarro's key cannot be used."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    certificate, own_key = identity.with_standing(config, lambda folder, now: (
        identity._certificate_file(folder, now.current).read_bytes(), identity._key(folder, now.current)))
    issuer = x509.load_pem_x509_certificate(certificate)
    # which of two keys of AnnZarro signed it: both carry one name while a key changes
    signed_by = issuer.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
    made = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, grant_id)]))
            .issuer_name(issuer.subject).public_key(keys.from_spki(key.spki)).serial_number(x509.random_serial_number())
            .not_valid_before(BEGIN).not_valid_after(datetime.fromtimestamp(int(ends_ts), timezone.utc))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(signed_by), critical=False)
            .sign(own_key, hashes.SHA384()))
    return made.public_bytes(serialization.Encoding.PEM).decode("ascii")


def key_in(certificate: bytes):
    """The :class:`Key` in a certificate (DER) that came through the handshake, or None for one that holds no key of ours."""
    try:
        return key_of(keys.spki_of(certificate))
    except ValueError:
        return None
