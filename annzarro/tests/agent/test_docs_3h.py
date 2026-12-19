"""M2-CONTRACT 3h, the docs' items (L23, items 3 and 8, L1, L18): each sentence the contract names is in the docs, and the docs say what the commands print."""
import re
from pathlib import Path

from annzarro import cli
from annzarro.agent.bridge import connect, local

ROOT = Path(__file__).resolve().parents[3]
AGENTS = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
CHECKLIST = (ROOT / "docs" / "deployment" / "hosting-checklist.md").read_text(encoding="utf-8")
CLI_DOC = (ROOT / "docs" / "reference" / "cli.md").read_text(encoding="utf-8")


def flat(text):
    return re.sub(r"\s+", " ", text)


def test_the_agents_page_has_the_unlock_and_tunnel_sentences_the_command_prints(capsys, tmp_path):
    for sentence in ("This AnnZarro listens on port 41523 of <machine>. Paste the key only into a page that reaches that port.",
                     "Through an SSH tunnel: the tunnel must end at 127.0.0.1:41523; after a restart of AnnZarro, make the tunnel again first."):
        assert sentence in flat(AGENTS), sentence
    from annzarro.agent.bridge import command
    class Args:  # the command's own text, with a stub answer
        state_dir, instance = str(tmp_path), None
    import annzarro.agent.bridge.connect as c
    real = c.unlock
    c.unlock = lambda *a, **k: {"key": "K" * 32, "port": 41523, "machine": "<machine>"}
    try:
        assert command.cmd_unlock(Args()) == 0
    finally:
        c.unlock = real
    printed = flat(capsys.readouterr().out)
    assert "This AnnZarro listens on port 41523 of <machine>. Paste the key only into a page that reaches that port." in printed
    assert "Through an SSH tunnel: the tunnel must end at 127.0.0.1:41523; after a restart of AnnZarro, make the tunnel again first." in printed


def test_the_agents_page_names_the_three_ways_pairing_local_certificates_and_the_limit():
    text = flat(AGENTS)
    for fragment in ("**signs in**", "desktop app", "**unlocks** the page", "pairing code", "`annzarro agent connect --local`", "Allow only after your agent says it is waiting for you",
                     "the certificate is the proof", "`--cert-sha256`", "There is no option that turns the check off", "can read the run file, unlock a page for itself and allow itself"):
        assert fragment in text, fragment


def test_the_agents_page_says_what_the_bridge_trusts_in_the_run_file_in_the_bridges_words():
    assert local.NOT_TRUSTED.format(url="<url>") in flat(AGENTS)
    assert "`http` only to a loopback IP address" in flat(AGENTS) and "never a substitute address" in flat(AGENTS)
    assert connect.LOCAL_INSTEAD.startswith("Use `annzarro agent connect --local`")


def test_the_hosting_checklist_has_the_proxy_header_the_shared_storage_and_the_no_sign_in_lines():
    text = flat(CHECKLIST)
    assert "a front that speaks plain HTTP must add `X-Forwarded-For` and be counted in `server.proxy_count`" in text            # L1
    assert "Pages that share an origin share page storage" in text                                                               # L18
    assert "A server without sign-in is not for a shared machine" in text and "make the tunnel again first" in text               # item 3 (e)


def test_one_docs_address_in_the_command_line_and_the_page():
    facts = (ROOT / "static" / "js" / "agents" / "facts.js").read_text(encoding="utf-8")
    assert re.search(r"DOCS_URL = '([^']+)'", facts).group(1) == cli.AGENTS_PAGE


def test_the_cli_reference_says_the_started_server_has_its_own_port_and_a_redirect_file():
    text = flat(CLI_DOC)
    assert "on a free port the system chooses" in text and "small private file (mode 0600)" in text


def test_no_page_or_changelog_names_the_removed_code_option_as_a_way_in():
    """M2-CONTRACT 3k: ``--code`` is gone; a text that still shows it sends an agent to a command that refuses."""
    pages = [ROOT / "CHANGELOG.md", *sorted((ROOT / "changelog.d").glob("*.md")), *sorted((ROOT / "docs").rglob("*.md"))]
    for page in pages:
        assert not re.search(r"--code(?![\w-])[ =]+(CODE\b|[A-Z2-9]{4}-)", page.read_text(encoding="utf-8")), page.name
