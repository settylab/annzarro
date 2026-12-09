"""The AnnZarro logo (2026-12-09): favicons, the touch icon, the About mark, and the desktop icon files.

The old mark (clusters of discs) is retired; these tests pin that every place that carries the logo
serves the new files and says so in its markup, so a template or build change cannot drop one.
"""
import os
import re
import struct

import pytest

from annzarro.server.core import create_app

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ICONS = os.path.join(REPO, "annzarro", "desktop", "electron", "icons")
PAGES = ["/", "/site/about"]


@pytest.fixture
def client(tmp_path):
    return create_app({"auth_enabled": False, "data_dir": str(tmp_path)}).test_client()


def png_size(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return struct.unpack(">II", data[16:24])


def ico_sizes(data):
    count = struct.unpack("<H", data[4:6])[0]
    return [data[6 + 16 * i] or 256 for i in range(count)]


def read(*parts):
    with open(os.path.join(REPO, *parts), "rb") as f:
        return f.read()


def test_the_pages_link_every_icon_and_the_files_are_served(client):
    html = client.get("/").get_data(as_text=True)
    for rel, name in [("icon", "favicon.ico"), ("icon", "favicon.png"), ("apple-touch-icon", "apple-touch-icon.png")]:
        m = re.search(rf'<link rel="{rel}"[^>]*href="([^"]*{re.escape(name)}[^"]*)"', html)
        assert m, f"index.html has no <link rel={rel}> for {name}"
        resp = client.get(m.group(1))
        assert resp.status_code == 200 and len(resp.get_data()) > 100, m.group(1)


def test_favicon_files_are_the_new_mark_at_their_sizes():
    assert ico_sizes(read("static", "favicon.ico")) == [16, 32, 48]
    assert png_size(read("static", "favicon.png")) == (32, 32)
    assert png_size(read("static", "apple-touch-icon.png")) == (180, 180)


@pytest.mark.parametrize("name", ["index", "login", "admin", "account", "site_page", "logout"])
def test_every_page_template_names_the_touch_icon(name):
    assert "apple-touch-icon.png" in read("templates", name + ".html").decode()


@pytest.mark.parametrize("path", PAGES)
def test_about_carries_the_logo_with_alt_text(client, path):
    html = client.get(path).get_data(as_text=True)
    if path == "/":
        html = html[html.index('id="about-modal"'):html.index('id="session-modal"')]
    assert 'role="img" aria-label="AnnZarro logo"' in html
    assert html.index("about-mark") < html.index("about-version"), "the mark sits with the version line"


def test_desktop_icons_are_the_new_mark():
    assert png_size(read("annzarro", "desktop", "electron", "icons", "icon.png")) == (512, 512)
    assert ico_sizes(read("annzarro", "desktop", "electron", "icons", "icon.ico")) == [16, 24, 32, 48, 64, 128, 256]
    assert read("annzarro", "desktop", "electron", "icons", "icon.icns")[:4] == b"icns"
    for n in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        assert png_size(read("annzarro", "desktop", "electron", "icons", f"{n}x{n}.png")) == (n, n)
    for name, n in [("icon_16x16", 16), ("icon_16x16@2x", 32), ("icon_32x32", 32), ("icon_32x32@2x", 64),
                    ("icon_128x128", 128), ("icon_128x128@2x", 256), ("icon_256x256", 256),
                    ("icon_256x256@2x", 512), ("icon_512x512", 512), ("icon_512x512@2x", 1024)]:
        assert png_size(read("annzarro", "desktop", "electron", "icons", "icon.iconset", name + ".png")) == (n, n)
