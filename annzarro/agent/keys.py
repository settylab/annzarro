"""The keys of version 1 (P-384), made, written and read in one place for both sides.

``cryptography`` is imported inside the functions: loading it takes a third of a second, and a server without agents never needs it.
"""
from __future__ import annotations

import base64


def new_key():
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.generate_private_key(ec.SECP384R1())


def to_pem(key) -> bytes:
    """The private key as PKCS#8 PEM, not encrypted: for a file only its owner reads."""
    from cryptography.hazmat.primitives import serialization as s
    return key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption())


def from_pem(data: bytes):
    """The private key of :func:`to_pem`. ValueError for anything else, without a word of what ``data`` held."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    try:
        key = load_pem_private_key(data, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):     # TypeError: it is encrypted
        key = None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP384R1):
        raise ValueError("Not a P-384 private key.") from None
    return key


def spki_of(certificate: bytes) -> bytes:
    """:func:`spki` of the key in a certificate (DER). ValueError for what is no certificate with a key that can be read."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.x509 import load_der_x509_certificate
    from cryptography.x509.base import InvalidVersion
    try:
        return spki(load_der_x509_certificate(certificate).public_key())
    except (ValueError, TypeError, UnsupportedAlgorithm, InvalidVersion):
        raise ValueError("Not a certificate with a key that can be read.") from None


def spki(public_key) -> bytes:
    """The SubjectPublicKeyInfo (DER) of a public key: what a fingerprint is taken of."""
    from cryptography.hazmat.primitives import serialization as s
    return public_key.public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo)


def from_spki(data: bytes):
    """The public key of :func:`spki`. ValueError for another kind of key, and for another way to write this one: a key has one name."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    try:
        key = load_der_public_key(data)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        key = None
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP384R1) or spki(key) != data:
        raise ValueError("Not a P-384 public key.") from None
    return key


def sign(key, message: bytes) -> str:
    """ECDSA with SHA-384, DER, as base64."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    return base64.b64encode(key.sign(message, ec.ECDSA(hashes.SHA384()))).decode("ascii")


def verified(public_key, message: bytes, signature) -> bool:
    """Whether ``signature`` is :func:`sign`'s over ``message`` by the key of ``public_key``."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        public_key.verify(base64.b64decode(signature, validate=True), message, ec.ECDSA(hashes.SHA384()))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True
