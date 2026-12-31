"""The messages of the signed way (``annzarro/agent/messages.py``): the list both sides read, and what may be in a message."""
import os
import re

import pytest

from annzarro.agent import messages, wire

#: typed here on purpose: the fields, in their order, that both ends agreed on
ORACLE = {
    "annzarro hello v1": ["challenge", "path", "status", "body-hash"],
    "annzarro request v1": ["door", "way", "grant", "method", "path", "nonce", "versions", "content-type", "body-hash"],
    "annzarro answer v1": ["nonce", "status", "content-type", "next-nonces", "next-key", "versions", "body-hash", "request-hash"]}
CONTRACT = "ANNZARRO_CONNECTION_CONTRACT"


def test_the_fields_and_their_order():
    assert {label: [field.name for field in fields] for label, fields in messages.FIELDS.items()} == ORACLE
    assert {field.signed_by for field in messages.FIELDS[messages.REQUEST]} == {"agent"}
    assert {field.signed_by for label in (messages.HELLO, messages.ANSWER) for field in messages.FIELDS[label]} == {"AnnZarro"}
    assert messages.HEADERS == {messages.HELLO: {}, messages.REQUEST: {
        "grant": "X-AnnZarro-Grant", "nonce": "X-AnnZarro-Nonce", "versions": "X-AnnZarro-Versions", "content-type": "Content-Type"}, messages.ANSWER: {
        "content-type": "Content-Type", "next-nonces": "X-AnnZarro-Next-Nonce", "next-key": "X-AnnZarro-Next-Key", "versions": "X-AnnZarro-Versions"}}


@pytest.mark.skipif(CONTRACT not in os.environ, reason=f"{CONTRACT} names no file")
def test_the_list_is_the_contracts_word_for_word():
    with open(os.environ[CONTRACT], encoding="utf-8") as handle:
        block, = re.findall(r"```signed\n(.*?)```", handle.read(), re.S)
    assert messages.SIGNED.strip() == block.strip()


def test_a_message_is_its_fields_joined_by_one_nul():
    values = {name: str(i) for i, name in enumerate(ORACLE[messages.HELLO])}
    assert messages.signed(messages.HELLO, values) == b"annzarro hello v1\x000\x001\x002\x003"
    assert messages.digest(b"").startswith("38b060a751ac9638") and len(messages.digest(b"")) == 96


@pytest.mark.parametrize("change", [{"more": "x"}, {"path": None}, {"path": 1}, {"path": "a\0b"}, {"path": "\u00e9"}])
def test_what_is_no_message_is_refused(change):
    values = {name: "" for name in ORACLE[messages.HELLO]}
    with pytest.raises(ValueError):
        messages.signed(messages.HELLO, {**values, **change})
    del values["status"]
    with pytest.raises(ValueError):
        messages.signed(messages.HELLO, values)
    assert wire.FIELD_SEP == "\0"
