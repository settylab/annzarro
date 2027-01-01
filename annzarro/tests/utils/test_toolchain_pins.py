"""constraints/test-toolchain.txt: the test toolchain is pinned exactly, CI installs with it, and the gate says when it drifts."""
import importlib.util
import re
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
FILE = REPO / "constraints" / "test-toolchain.txt"


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("gate_for_pins", REPO / "scripts" / "gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pins_of(text):
    return [ln.split("#")[0].strip() for ln in text.splitlines() if ln.split("#")[0].strip()]


def test_every_pin_is_exact_and_the_toolchain_is_covered():
    if not FILE.exists():
        pytest.skip("constraints/ is not part of this tree")
    lines = pins_of(FILE.read_text())
    assert lines and all(re.match(r"^[A-Za-z0-9_.\-]+==\d+(\.\d+)*(\.post\d+)?(; python_version [<>=]+ \"\d+\.\d+\")?$", ln) for ln in lines), lines
    names = {ln.split("==")[0].lower() for ln in lines}
    assert {"pytest", "pytest-xdist", "playwright", "pluggy", "execnet"} <= names


def test_ci_installs_with_the_constraints():
    if not FILE.exists():
        pytest.skip("constraints/ is not part of this tree")
    action = (REPO / ".github" / "actions" / "setup-annzarro" / "action.yml").read_text()
    assert action.count("-c constraints/test-toolchain.txt") >= 2          # the package and playwright
    assert "constraints/test-toolchain.txt" in action.split("cache-dependency-path")[1].split("- name")[0]
    testmap = (REPO / ".github" / "workflows" / "testmap.yml").read_text()
    installs = [ln for ln in testmap.splitlines() if "pip install" in ln]
    assert installs and all("-c constraints/test-toolchain.txt" in ln for ln in installs), installs


def test_pins_apply_by_python_version(gate, tmp_path):
    (tmp_path / "constraints").mkdir()
    (tmp_path / "constraints" / "test-toolchain.txt").write_text(
        "pytest==9.1.1; python_version >= \"3.10\"\npytest==8.4.2; python_version < \"3.10\"\npytest-xdist==3.8.0  # always\n")
    assert gate.read_pins(str(tmp_path), (3, 13)) == {"pytest": "9.1.1", "pytest-xdist": "3.8.0"}
    assert gate.read_pins(str(tmp_path), (3, 9)) == {"pytest": "8.4.2", "pytest-xdist": "3.8.0"}
    assert gate.read_pins(str(tmp_path), (3, 10))["pytest"] == "9.1.1"


def test_the_gate_names_a_drift_and_ignores_a_package_that_is_absent(gate, tmp_path):
    (tmp_path / "constraints").mkdir()
    (tmp_path / "constraints" / "test-toolchain.txt").write_text("pytest==9.1.1\npytest-xdist==3.8.0\nplaywright==1.64.0\n")
    diffs = gate.toolchain_diffs(str(tmp_path), installed={"pytest": "9.2.0", "pytest-xdist": "3.8.0"}, python=(3, 13))
    assert diffs == [("pytest", "9.2.0", "9.1.1")]
    assert gate.toolchain_diffs(str(tmp_path), installed={"pytest": "9.1.1", "pytest-xdist": "3.8.0"}, python=(3, 13)) == []


def test_this_interpreter_matches_the_pins_when_it_is_the_gate_venv(gate):
    """Informative: the gate venv is meant to equal the pins. Another environment (a developer's) may differ, so this only
    fails when pytest itself differs from the pin on a tree that has the file and the interpreter is the gate venv."""
    if not FILE.exists():
        pytest.skip("constraints/ is not part of this tree")
    drift = gate.toolchain_diffs(str(REPO))
    if "v050-gate-venv" not in __import__("sys").executable:
        pytest.skip("not the gate venv: %s" % drift)
    assert drift == []


def test_the_source_installer_asks_for_the_versions_the_package_asks_for():
    project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
    extras = project["optional-dependencies"]

    def by_name(lines):
        return {re.match(r"[\w-]+", ln)[0].lower(): ln for ln in lines}

    needed = by_name(project["dependencies"])
    required, more = (by_name(pins_of((REPO / "annzarro" / "server" / name).read_text())) for name in ("requirements.txt", "requirements-extras.txt"))
    assert "zarr" in needed and {name: required.get(name) for name in needed} == needed
    optional, listed = by_name(extras["server"] + extras["remote"]), {**more, **required}
    assert {name: listed.get(name) for name in optional} == optional
