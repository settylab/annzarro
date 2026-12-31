"""The AnnZarro logo (2026-12-09): favicons, the touch icon, the About mark, and the desktop icon files.

The old mark (clusters of discs) is retired; these tests pin that every place that carries the logo
serves the new files and says so in its markup, so a template or build change cannot drop one.
"""
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys

import pytest
from PIL import Image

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
    for name, n in [("icon_32x32@2x", 64),
                    ("icon_128x128", 128), ("icon_128x128@2x", 256), ("icon_256x256", 256),
                    ("icon_256x256@2x", 512), ("icon_512x512", 512), ("icon_512x512@2x", 1024)]:
        assert png_size(read("annzarro", "desktop", "electron", "icons", "icon.iconset", name + ".png")) == (n, n)


def icns_pngs(data):
    """The PNG entries of an .icns file as {pixel size: decoded RGBA image}."""
    assert data[:4] == b"icns"
    out, pos = {}, 8
    while pos < len(data):
        kind, length = struct.unpack(">4sI", data[pos:pos + 8])
        body = data[pos + 8:pos + length]
        if body[:8] == b"\x89PNG\r\n\x1a\n":
            img = Image.open(io.BytesIO(body)).convert("RGBA")
            out[img.width] = img
        pos += length
    return out


def ico_pngs(data):
    count = struct.unpack("<H", data[4:6])[0]
    out = {}
    for i in range(count):
        size, offset = struct.unpack("<II", data[14 + 16 * i:22 + 16 * i])
        img = Image.open(io.BytesIO(data[offset:offset + size])).convert("RGBA")
        out[img.width] = img
    return out


def crack_pixels(opaque, see_through):
    """How many pixels the see-through picture leaves clear but the other one fills."""
    a, b = opaque.tobytes()[3::4], see_through.tobytes()[3::4]
    return sum(1 for x, y in zip(a, b) if x == 255 and y == 0)


def test_macos_icon_has_no_16_or_32_px_drawing():
    """macOS 26 draws a light tile round our small drawings (a white outline in Finder's list
    view); with no 16 or 32 px entry it scales the 64 px one down and draws none."""
    sizes = sorted(icns_pngs(read("annzarro", "desktop", "electron", "icons", "icon.icns")))
    assert not {16, 32} & set(sizes), sizes
    assert sizes == [64, 128, 256, 512, 1024]
    names = os.listdir(os.path.join(ICONS, "icon.iconset"))
    assert not [n for n in names if n.startswith(("icon_16x16", "icon_32x32."))], names


def test_the_crack_is_filled_in_the_icns_and_clear_in_the_ico():
    """A see-through crack in the .icns puts the whole icon on a grey tile, so the macOS icon
    keeps it white; Windows and Linux draw the transparent mark."""
    icns = icns_pngs(read("annzarro", "desktop", "electron", "icons", "icon.icns"))
    ico = ico_pngs(read("annzarro", "desktop", "electron", "icons", "icon.ico"))
    src = os.path.join(REPO, "annzarro", "desktop", "icon-src")
    for n in (64, 128, 256):
        assert crack_pixels(icns[n], ico[n]) > 0, f"{n}px: the icns crack is not filled, or the ico crack is"
        clear = Image.open(os.path.join(src, f"icon-{n}.png")).convert("RGBA")
        assert ico[n].tobytes() == clear.tobytes(), f"{n}px: the ico is not the transparent drawing"
    for n in (512, 1024):
        clear = Image.open(os.path.join(src, f"icon-{n}.png")).convert("RGBA")
        assert crack_pixels(icns[n], clear) > 0, f"{n}px: the icns crack is not filled"


ELECTRON = os.path.join(REPO, "annzarro", "desktop", "electron")
ICON_SOURCE = os.path.join(REPO, "annzarro", "desktop", "icon-src", "AnnZarro.icon")


def mac_build():
    with open(os.path.join(ELECTRON, "package.json")) as f:
        return json.load(f)["build"]["mac"]


def test_the_macos_app_ships_the_icon_catalogue_with_its_icon_name():
    """macOS 26 draws a bevel inside an icon given only as .icns; an Icon Composer icon with the
    layer's glass off in Assets.car (named by CFBundleIconName) is drawn without it."""
    mac = mac_build()
    assert {"from": "icons/Assets.car", "to": "Assets.car"} in mac["extraResources"]
    assert mac["extendInfo"]["CFBundleIconName"] == "AnnZarro"
    assert mac["icon"] == "icons/icon.icns", "the .icns stays the fallback (CFBundleIconFile)"
    car = read("annzarro", "desktop", "electron", "icons", "Assets.car")
    assert car[:8] == b"BOMStore" and b"AnnZarro" in car


def test_the_icon_source_has_the_glass_off():
    with open(os.path.join(ICON_SOURCE, "icon.json")) as f:
        spec = json.load(f)
    layers = [layer for group in spec["groups"] for layer in group["layers"]]
    assert layers and all(layer["glass"] is False for layer in layers)
    for layer in layers:
        assert os.path.exists(os.path.join(ICON_SOURCE, "Assets", layer["image-name"]))


def test_assets_car_is_not_stale_against_its_source():
    """Assets.car is a built file (actool needs Xcode 26, CI has none), so the hash of the source it
    was built from is recorded beside it. After editing AnnZarro.icon rebuild Assets.car as the
    README in icon-src says, then run ``python -m annzarro.desktop.hash_icon_source --write``."""
    from annzarro.desktop.hash_icon_source import source_hash
    recorded = read("annzarro", "desktop", "electron", "icons", "Assets.car.source-sha256").decode().strip()
    assert recorded == source_hash(), "AnnZarro.icon changed: rebuild Assets.car and re-record the hash"


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xcrun"), reason="needs macOS with Xcode tools")
def test_the_catalogue_holds_an_icon_named_annzarro():
    out = subprocess.run(["xcrun", "assetutil", "--info", os.path.join(ICONS, "Assets.car")],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    icon_groups = [e for e in json.loads(out) if e.get("AssetType") == "IconGroup"]
    assert icon_groups and all(e["Name"].split("/")[0] == "AnnZarro" for e in icon_groups if "/" in e["Name"])
