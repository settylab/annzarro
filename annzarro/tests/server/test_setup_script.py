"""The administrator that setup_production.sh makes: the command that adds the user asks for the password itself."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "server" / "setup_production.sh"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="a shell script for Linux")


def _run(tmp_path, code, options=""):
    """The part of the script that makes the user, with a command in place of AnnZarro's that writes down what it is given."""
    text = SCRIPT.read_text(encoding="utf-8")
    part = text[text.index("# Create admin user"):text.index("# Final instructions")]
    command = tmp_path / "venv" / "bin" / "annzarro"
    command.parent.mkdir(parents=True)
    command.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > "{tmp_path}/given"\nexit {code}\n')
    command.chmod(0o755)
    head = f'INSTALL_DIR="{tmp_path}"; CONFIG_FILE=site.yaml; STATE_DIR="{tmp_path}"; USER_FILE="{tmp_path}/users.json"; USERNAME=x\nchown() {{ :; }}\n'
    done = subprocess.run(["bash", "-c", options + head + part], input="ann\nword-one\nword-one\n", capture_output=True, text=True, timeout=60)
    return done, (tmp_path / "given").read_text().split("\n")


def test_the_command_is_given_the_name_alone(tmp_path):
    done, given = _run(tmp_path, 0)
    assert "word-one" not in given and given[given.index("--username") + 1] == "ann" and "--admin" in given
    assert done.returncode == 0 and "created successfully" in done.stdout


@pytest.mark.parametrize("options", ["", "set -e\n"], ids=["as it is", "ending at the first failure"])
def test_a_user_that_was_not_made_is_not_said_to_be(tmp_path, options):
    done, _given = _run(tmp_path, 1, options)
    assert done.returncode == 1 and "created successfully" not in done.stdout and "was not created" in done.stdout
