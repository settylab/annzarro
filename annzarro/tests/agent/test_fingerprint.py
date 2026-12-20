"""The fingerprint of a key (annzarro/agent/fingerprint.py): it says whose key it is, is read however it was copied, and any changed
character makes it another one. The expected text is worked out here a second way."""
import hashlib
import subprocess
import sys

import pytest

from annzarro.agent import fingerprint, wire

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SPKI = b"any bytes stand for a key here"
SERVER, AGENT = "AZS1", "AZA1"


def _first(data, count):
    number = int.from_bytes(hashlib.sha384(data).digest(), "big") >> (384 - 5 * count)
    letters = ""
    for _ in range(count):
        number, rest = divmod(number, 32)
        letters = ALPHABET[rest] + letters
    return letters


def _check(letters):
    """The whole number at once; the code keeps a running remainder."""
    rest = int("".join(format(ALPHABET.index(letter), "05b") for letter in letters), 2) % 1021
    return ALPHABET[rest >> 5] + ALPHABET[rest & 31]


def _by_hand(spki, prefix):
    letters = _first(spki, 40)
    letters += _check(letters)
    return prefix + "".join("-" + letters[i:i + 4] for i in range(0, 42, 4))


@pytest.mark.parametrize("prefix", [SERVER, AGENT])
def test_it_is_a_prefix_that_says_whose_it_is_200_bits_of_sha384_and_two_check_characters(prefix):
    for spki in (SPKI, b"", *(bytes([n]) * 120 for n in range(50))):
        text = fingerprint.of(spki, prefix)
        assert text == _by_hand(spki, prefix)
        assert len(text) == 57 and text.startswith(prefix + "-") and fingerprint.read(text) == text


@pytest.mark.parametrize("text", ["ABCD-CG", "AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV",
                                  "AZA1-3R2D-ZG3B-9E67-MV38-RBPH-V47C-EXM4-FFN6-99A6-KEXC-JK", "4Z6Q-Q4KH-L6CY-WH27-A8"],
                         ids=["by hand", "AnnZarro's key", "a request code", "an invitation"])
def test_the_worked_examples_that_the_page_and_the_agents_side_share(text):
    plain = text.replace("-", "")
    letters = plain[4:] if plain.startswith("AZ") else plain
    assert fingerprint.check_characters(letters[:-2]) == letters[-2:]
    if plain.startswith("AZ"):
        assert fingerprint.read(text) == text


def test_the_examples_are_the_keys_they_are_made_from():
    assert fingerprint.of(b"annzarro example server key", SERVER) == "AZS1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-EV"
    assert fingerprint.of(b"annzarro example request", AGENT) == "AZA1-3R2D-ZG3B-9E67-MV38-RBPH-V47C-EXM4-FFN6-99A6-KEXC-JK"


def test_only_the_two_kinds_of_key_have_one():
    with pytest.raises(ValueError):
        fingerprint.of(SPKI, "AZX1")


@pytest.mark.parametrize("change", [str.lower, lambda t: t.replace("-", ""), lambda t: t.replace("-", " "), lambda t: f"  {t}\r\n",
                                    lambda t: t.replace("-", "-\n  "), lambda t: t[:20].lower() + "--" + t[20:]],
                         ids=["lower case", "no hyphens", "spaces", "ends of a line", "wrapped", "mixed"])
def test_it_is_read_however_it_was_copied(change):
    text = fingerprint.of(SPKI, SERVER)
    assert change(text) != text
    assert fingerprint.read(change(text)) == text and fingerprint.matches(change(text), SPKI, SERVER)


@pytest.mark.parametrize("prefix", [SERVER, AGENT])
def test_every_changed_character_is_refused(prefix):
    """Each of the 46 characters with every other one, left out and twice: none is taken for the key."""
    text = fingerprint.of(SPKI, prefix)
    tried = 0
    for at, old in enumerate(text):
        if old == "-":
            continue
        for new in sorted(set(ALPHABET + "01IO8!é") - {old}):
            tried += 1
            assert not fingerprint.matches(text[:at] + new + text[at + 1:], SPKI, prefix), (at, new)
        for wrong in (text[:at] + text[at + 1:], text[:at] + old + text[at:]):
            with pytest.raises(ValueError):
                fingerprint.read(wrong)
    assert tried > 46 * 34


def test_every_character_is_compared_also_where_the_check_characters_fit():
    """Texts somebody made on purpose: one character is another and the check is worked out anew."""
    plain = fingerprint.of(SPKI, SERVER).replace("-", "")
    for at in range(4, 44):
        letters = plain[:at] + ("A" if plain[at] != "A" else "B") + plain[at + 1:44]
        made = letters + _check(letters[4:])
        assert fingerprint.read(made).replace("-", "") == made
        assert not fingerprint.matches(made, SPKI, SERVER), at


def test_a_mistake_in_copying_is_told_from_another_key():
    """Every single wrong character and every two neighbours that changed places, the check characters included: all are said to be
    mistakes, none reads as another key."""
    tried = 0
    for text in (fingerprint.of(bytes([n]), SERVER).replace("-", "") for n in range(20)):
        changed = [text[:at] + new + text[at + 1:] for at in range(4, 46) for new in ALPHABET if new != text[at]]
        changed += [text[:at] + text[at + 1] + text[at] + text[at + 2:] for at in range(4, 45) if text[at] != text[at + 1]]
        for one in changed:
            tried += 1
            with pytest.raises(fingerprint.NotCopiedRight):
                fingerprint.read(one)
    assert tried > 26000


def test_the_prefix_is_compared_as_text_and_is_not_in_the_check():
    """Another prefix makes it the other kind, which the caller refuses with its own sentence."""
    for prefix, other in ((SERVER, AGENT), (AGENT, SERVER)):
        text = fingerprint.of(SPKI, prefix)
        changed = text.replace(prefix, other)
        assert fingerprint.read(changed) == changed
        assert not fingerprint.matches(changed, SPKI, prefix)


def test_a_key_of_the_other_kind_is_refused():
    assert not fingerprint.matches(fingerprint.of(SPKI, AGENT), SPKI, SERVER)
    assert not fingerprint.matches(fingerprint.of(SPKI, SERVER), SPKI, AGENT)
    assert not fingerprint.matches(fingerprint.of(SPKI, SERVER), SPKI + b"x", SERVER)


@pytest.mark.parametrize("text", ["", "AZS1", "AZS1-", "AZS2" + "A" * 42, "AZS1" + "A" * 41, "AZS1" + "A" * 43, "AZS1" + "0" * 42,
                                  "A" * 46, "AZſ1" + "A" * 42, None, 5, b"AZS1" + b"A" * 42, "hunter2"])
def test_what_is_no_fingerprint_is_refused_without_repeating_it(text):
    with pytest.raises(ValueError) as error:
        fingerprint.read(text)
    assert str(error.value) == "Not a key or a request code."
    assert fingerprint.matches(text, SPKI, SERVER) is False


def test_the_agents_side_reads_one_without_loading_cryptography():
    code = ("import sys; from annzarro.agent import fingerprint, keys; fingerprint.of(b'x', 'AZS1'); "
            "print([m for m in sys.modules if m.split('.')[0] == 'cryptography'])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "[]", out.stderr


def test_the_parts_are_the_wires():
    assert (wire.SERVER_KEY_PREFIX, wire.AGENT_KEY_PREFIX, wire.FINGERPRINT_LENGTH) == (SERVER, AGENT, 40)
