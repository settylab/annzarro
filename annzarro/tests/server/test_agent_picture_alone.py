"""An image an agent gets holds the picture alone, whatever the format and whatever the agent may read (server/agent/render_images.py, svg_check.py).

The page writes a recipe into each figure so that the user can make it again; the user's own copy keeps it.
"""
import base64
import io
import json
import struct

import pytest

from annzarro.headless.recipe import png_text
from annzarro.server.agent import render_images, render_tools, renders
from annzarro.tests.server.agent_helpers import Page, kept, make_world
from annzarro.tests.server.test_agent_renders import CLAIM, Env, document, png, uri

NOTE = b"cell_0042 row 41"
RECIPE = json.dumps({"annzarro_recipe": 1, "panel_set": {"view": {"constants": {"focusedCell": "cell_0042", "focusedGene": "CD8A", "cellRows": {"cell_0042": 41}}}}})
NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'
METADATA = ('<metadata id="annzarro-recipe"><annzarro:recipe xmlns:annzarro="https://annzarro.readthedocs.io/recipe">' + RECIPE.replace("&", "&amp;")
            + "</annzarro:recipe></metadata>")


def with_text(data, keyword=b"annzarro-recipe", text=RECIPE.encode()):
    import zlib
    body = b"tEXt" + keyword + b"\0" + text
    return data[:33] + struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body)) + data[33:]


def picture():
    from PIL import Image
    image = Image.new("RGB", (40, 30), (250, 250, 250))
    for x in range(40):
        image.putpixel((x, x * 29 // 39), (200, 30, x * 6))
    return image


def saved(fmt, image=None, **options):
    out = io.BytesIO()
    (image or picture()).save(out, fmt, **options)
    return out.getvalue()


def pixels(data):
    from PIL import Image
    return Image.open(io.BytesIO(data)).convert("RGBA").tobytes()


@pytest.fixture
def world(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=False)
    env = Env(app, Page(app))
    monkeypatch.setattr(renders, "clock", lambda: env.now)
    with app.app_context():
        yield env


def drawn(world, images, values=False, purpose="figure", formats=None):
    """A drawing of the agent's own set, which names no cell and no gene in focus; ``images`` as the page uploads them."""
    gid = world.agent(values=values)
    made = renders.create(world.app.config, world.user, world.grant(gid), dataset=kept(world.app, "a.zarr"), document=document("cell-plot-a"), purpose=purpose, panels=None,
                          formats=formats, width=None, height=None, scale=None, reason="r")
    world.page.post(f"renders/{made['id']}/consent")
    _, token = world.claim(made["id"])
    panels = ("cell-plot-a", "layout") if purpose == "check" else ("cell-plot-a",)
    for panel in panels:
        body = {"ok": True, "state": "ready", "images": {f: uri(d, render_images.MIME[f]) for f, d in images.items()}, "seconds": 1.0}
        assert world.put(made["id"], token, panel, body).status_code == 200, panel
    world.page.post(f"renders/{made['id']}/done", {}, headers={CLAIM: token})
    return gid, made["id"], render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])


@pytest.mark.parametrize("values", [False, True], ids=["without values", "with values"])
def test_what_the_user_has_in_focus_is_in_no_image_an_agent_reads(world, values):
    formats = {"png": with_text(png()), "jpeg": saved("JPEG", comment=NOTE)}
    if values:
        formats["svg"] = f'<svg {NS} width="64" height="48">{METADATA}<rect width="3" height="3"/></svg>'.encode()
    gid, rid, got = drawn(world, formats, values, formats=list(formats))
    images = got["results"][0]["images"]
    assert sorted(i["format"] for i in images) == sorted(formats), got
    for image in images:
        _, data = render_tools.read_resource(world.app.config, world.user, world.grant(gid), image["uri"])
        assert b"cell_0042" not in data and b"CD8A" not in data, (image["format"], data[:300])
        assert image["bytes"] == len(data), "the size told is the size read"
    owners = world.page.get(f"renders/{rid}/panels/cell-plot-a/png")
    assert json.loads(png_text(owners.data)) == json.loads(RECIPE), "the user makes the figure again from their copy"


@pytest.mark.parametrize("values", [False, True], ids=["without values", "with values"])
def test_the_images_of_a_check_and_its_layout_are_the_pictures_alone(world, values):
    gid, rid, got = drawn(world, {"png": with_text(png())}, values, purpose="check")
    assert [i["panel"] for i in got["_inline"]] == ["layout", "cell-plot-a"]
    for item in got["_inline"]:
        shown = render_tools.inline_image(world.app.config, world.user, world.grant(gid), item)
        assert base64.b64decode(shown["data"]) == png(), item


def test_the_command_an_agent_is_told_reads_the_set_and_names_this_plot_alone():
    from annzarro.server.agent import render_linkage
    def cli(panel, *others, **size):
        req = {"dataset": "/data/a.zarr", "set_name": "story", "sha256": "0", "agent": "x", "panels": [{"id": panel, "title": "One"}, *others], **size}
        return render_linkage.of_panel(req, panel, {"images": {"svg": {}}}, agent=True).get("cli")
    assert cli("plot-1", width=300) == "annzarro export a.zarr --panel-set story.json --panels plot-1 --format svg --width 300 --out figures"
    for panel in ("plot,2", "plot*", "plot?", "plot[1]", "all", "open"):
        assert cli(panel) is None, panel
    assert cli("plot-1", {"id": "plot-2", "title": "Plot-1"}) is None, "--panels reads titles too"


@pytest.mark.parametrize("options", [{}, {"progressive": True}, {"quality": 95, "subsampling": 0}, {"optimize": True}], ids=["plain", "progressive", "fine", "optimized"])
def test_a_jpeg_is_the_same_picture_without_what_stands_beside_it(options):
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\0" + NOTE
    data = saved("JPEG", exif=exif, comment=NOTE, icc_profile=NOTE * 9, **options) + NOTE
    assert NOTE in data
    alone = render_images.without_recipe("jpeg", data)
    assert NOTE not in alone and pixels(alone) == pixels(data) and render_images.sniff(alone) == ("jpeg", 40, 30)


def test_a_jpeg_of_four_colours_keeps_the_mark_that_says_how_they_are_coded():
    data = saved("JPEG", picture().convert("CMYK"))
    assert pixels(render_images.without_recipe("jpeg", data)) == pixels(data)


@pytest.mark.parametrize("options", [{}, {"lossless": True}], ids=["lossy", "lossless"])
@pytest.mark.parametrize("transparent", [False, True], ids=["opaque", "transparent"])
def test_a_webp_is_the_same_picture_without_what_stands_beside_it(options, transparent):
    image = picture()
    if transparent:
        image.putalpha(120)
    data = saved("WEBP", image, exif=b"Exif\0\0" + NOTE, xmp=NOTE, icc_profile=NOTE * 9, **options)
    assert NOTE in data
    alone = render_images.without_recipe("webp", data + NOTE)
    assert NOTE not in alone and pixels(alone) == pixels(data) and render_images.sniff(alone) == ("webp", 40, 30)


def test_an_svg_is_what_a_browser_draws_and_nothing_beside_it():
    inner = base64.b64encode(with_text(png())).decode()
    data = (f'<svg {NS} width="64" height="48">{METADATA}<title>cell_0042</title><desc>cell_0042</desc><!-- cell_0042 -->'
            '<defs><clipPath id="clip"><rect width="9" height="9"/></clipPath></defs>'
            '<g class="cell_0042" id="cell_0042" data-unformatted="cell_0042" clip-path="url(#clip)">'
            f'<image xlink:href="data:image/png;base64,{inner}" width="5" height="5"/>'
            '<text x="1" y="2">A &lt;b&gt; &amp; "c"<tspan dy="1em">annzarro-recipe</tspan></text></g></svg>').encode()
    assert render_images.sniff(data) == ("svg", 64, 48), "control: the page may upload it"
    alone = render_images.without_recipe("svg", data)
    assert b"cell_0042" not in alone and render_images.sniff(alone) == ("svg", 64, 48)
    assert alone == (f'<svg {NS} width="64" height="48"><defs><clipPath id="clip"><rect width="9" height="9"/></clipPath></defs>'
                     f'<g clip-path="url(#clip)"><image xlink:href="data:image/png;base64,{base64.b64encode(png()).decode()}" width="5" height="5"/>'
                     '<text x="1" y="2">A &lt;b&gt; &amp; "c"<tspan dy="1em">annzarro-recipe</tspan></text></g></svg>').encode(), alone
    assert render_images.without_recipe("svg", alone) == alone


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp", "svg"])
@pytest.mark.parametrize("data", [b"", b"GIF89a" + NOTE, b"\xff\xd8" + NOTE, b"RIFF\x20\0\0\0WEBPEXIF\x10\0\0\0" + NOTE, b"<svg>" + NOTE], ids=["empty", "gif", "jpeg", "webp", "svg"])
def test_what_is_no_image_is_not_handed_on(fmt, data):
    assert render_images.without_recipe(fmt, data) is None


def test_the_picture_alone_is_made_once_and_goes_with_the_drawing(world, monkeypatch):
    made = []
    cut = render_images.without_recipe
    monkeypatch.setattr(render_images, "without_recipe", lambda fmt, data: made.append(fmt) or cut(fmt, data))
    gid, rid, answer = drawn(world, {"png": with_text(png())}, values=True)
    config, grant = world.app.config, world.grant(gid)
    image = answer["results"][0]["images"][0]
    for _ in range(3):
        again = render_tools.get_render(config, world.user, grant, rid)["results"][0]["images"][0]
        _, data = render_tools.read_resource(config, world.user, grant, image["uri"])
        assert again["bytes"] == image["bytes"] == len(data) and data == cut("png", with_text(png()))
    assert made == ["png"]
    folder = renders.root_dir(config) / rid
    assert len(list(folder.glob("*.alone"))) == 1 and not [p for p in folder.iterdir() if ".alone." in p.name]
    renders._forget_results(config, renders.find(renders.read(config), world.user, rid))
    assert not list(folder.glob("*.alone*")), "gone with the image it was made of"


def test_a_picture_that_cannot_be_kept_is_still_handed_out(world, monkeypatch):
    write = renders._write

    def full(path, content):
        if ".alone" in path.name:
            raise OSError("no room")
        write(path, content)
    monkeypatch.setattr(renders, "_write", full)
    gid, rid, answer = drawn(world, {"png": with_text(png())}, values=True)
    image = answer["results"][0]["images"][0]
    _, data = render_tools.read_resource(world.app.config, world.user, world.grant(gid), image["uri"])
    assert len(data) == image["bytes"] > 0 and png_text(data) is None
    assert not list((renders.root_dir(world.app.config) / rid).glob("*.alone*"))


@pytest.mark.parametrize("values", [False, True], ids=["without values", "with values"])
def test_the_page_is_told_whether_a_drawing_may_name_a_cell(world, values):
    gid = world.agent(values=values)
    made = renders.create(world.app.config, world.user, world.grant(gid), dataset=kept(world.app, "a.zarr"), document=document("cell-plot-a"), purpose="figure", panels=None,
                          formats=["png"], width=None, height=None, scale=None, reason="r")
    world.page.post(f"renders/{made['id']}/consent")
    assert world.page.post(f"renders/{made['id']}/claim", {"kind": "same"}).get_json()["name_cells"] is values
