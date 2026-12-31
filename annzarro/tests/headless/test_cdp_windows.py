"""The Windows launch line (checked anywhere) and a launch of a stand-in browser (Windows only)."""
import os
import sys

import pytest

from annzarro.headless import cdp, cdp_windows


def test_the_launch_line_ends_with_the_two_handles_and_keeps_the_callers_arguments():
    line = cdp_windows.launch_line(r"C:\p\msedge.exe", ["--remote-debugging-pipe", "--headless=new"], 412, 508)
    assert line[0] == r"C:\p\msedge.exe"
    assert line[1:3] == ["--remote-debugging-pipe", "--headless=new"]
    assert line[-1] == "--remote-debugging-io-pipes=412,508"


def test_a_stale_pipe_flag_in_the_arguments_is_replaced_not_doubled():
    line = cdp_windows.launch_line("c", ["--remote-debugging-io-pipes=1,2", "--x"], 7, 8)
    assert [a for a in line if a.startswith("--remote-debugging-io-pipes")] == ["--remote-debugging-io-pipes=7,8"]


def test_the_chrome_flags_use_the_pipe_on_every_platform():
    assert "--remote-debugging-pipe" in cdp.chrome_args("C:/p")


STAND_IN = r'''
import json, msvcrt, os, sys
flag = [a for a in sys.argv if a.startswith("--remote-debugging-io-pipes=")][0]
r, w = (int(x) for x in flag.split("=", 1)[1].split(","))
rfd = msvcrt.open_osfhandle(r, os.O_RDONLY)
wfd = msvcrt.open_osfhandle(w, 0)
buf = b""
while True:
    chunk = os.read(rfd, 65536)
    if not chunk:
        break
    buf += chunk
    while b"\0" in buf:
        raw, buf = buf.split(b"\0", 1)
        m = json.loads(raw)
        result = {"product": "FakeChrome/999.0.0.0"} if m["method"] == "Browser.getVersion" else {}
        os.write(wfd, json.dumps({"id": m["id"], "result": result}).encode() + b"\0")
        if m["method"] == "Browser.close":
            sys.exit(0)
'''


@pytest.mark.skipif(sys.platform != "win32", reason="Windows handles")
def test_a_stand_in_browser_answers_over_inherited_handles(tmp_path):
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN, encoding="utf-8")
    browser = cdp.launch(sys.executable, [str(script), "--remote-debugging-pipe"], deadline=60)
    try:
        assert browser.version()["product"] == "FakeChrome/999.0.0.0"
    finally:
        browser.close()
    assert browser.proc.poll() is not None
