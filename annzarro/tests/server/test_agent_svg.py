"""An agent's SVG drawing is kept only when everything in it is on a list (server/agent/svg_check.py, M2 contract 3h L13).

The cases are ways out that a blocklist over the file's bytes let through, and ways to say more in the one style sheet the export writes.
That the real export is accepted is held by tests/browser/test_agent_svg_export.py.
"""
import base64
import re
from pathlib import Path

import pytest

from annzarro.server.agent import render_images, svg_check

FONTS_JS = Path(__file__).resolve().parents[3] / "static" / "js" / "utils" / "fonts.js"
B64 = base64.b64encode(b"not really a font").decode()


def font_face(data=B64, family="Open Sans"):
    return (f'@font-face{{font-family:"{family}";font-style:normal;font-weight:400 700;'
            f'src:url(data:font/woff2;base64,{data}) format("woff2");}}')


def svg(body="", head='xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'):
    return f'<svg {head} width="10" height="12">{body}<rect width="5" height="5"/></svg>'.encode()


def style(text):
    return svg(f'<defs><style type="text/css">{text}</style></defs>')


def accepted(data):
    return render_images.sniff(data) is not None


def test_a_figure_of_the_shapes_the_export_writes_is_accepted():
    body = (f'<defs><style type="text/css">{font_face()}</style><clipPath id="c"><rect width="9" height="9"/></clipPath>'
            '<linearGradient id="g"><stop offset="0%" stop-color="rgb(1,2,3)" stop-opacity="1"/></linearGradient></defs>'
            '<metadata id="annzarro-recipe"><annzarro:recipe xmlns:annzarro="https://annzarro.readthedocs.io/recipe">'
            '{"title": "url(https://x) is only text here"}</annzarro:recipe></metadata>'
            '<g class="layer" transform="translate(1,2)" clip-path="url(#c)" data-unformatted="a">'
            '<text style="font-family: \'Open Sans\', verdana, sans-serif; font-size: 12px; fill: rgb(1, 2, 3); white-space: pre;" '
            'text-anchor="middle" xml:space="preserve">Genes @ x<tspan dy="1em">y</tspan></text>'
            '<path d="M0,0L1,1" style="vector-effect: none; stroke: rgb(0,0,0); stroke-width: 1px;"/><use xlink:href="#c"/>'
            '<image xlink:href="data:image/png;base64,AAAA" preserveAspectRatio="none"/></g>')
    assert render_images.sniff(svg(body)) == ("svg", 10, 12)


@pytest.mark.parametrize("data", [
    style('@import "https://evil.example/a.css";'),
    style('@&#105;mport "https://evil.example/a.css";'),
    style('@imp<!---->ort "https://evil.example/a.css";'),
    svg('<rect fill="url(https://evil.example/x.svg#p)"/>'),
    svg('<rect fill="u&#114;l(https://evil.example/x.svg#p)"/>'),
    svg('<rect style="fill:u&#114;l(https://evil.example/x.svg#p)"/>'),
    svg('<style><![CDATA[rect{fill:u]]><![CDATA[rl(https://evil.example/x#p)}]]></style>'),
], ids=["import", "import-by-reference", "import-split", "fill-url", "fill-url-reference", "style-url-reference", "cdata-style"])
def test_the_ways_out_are_refused(data):
    assert not accepted(data)


@pytest.mark.parametrize("data", [
    style(font_face() + font_face()),
    style('@import url(data:text/css,x);' + font_face()),
    style(font_face() + "rect{fill:red}"),
    style(font_face().replace(f"data:font/woff2;base64,{B64}", "http://evil.example/f.woff2")),
    style(font_face(data="ab*cd")),
    style(font_face(data='x) format("woff2");}rect{fill:url(')),
    style(font_face(family="Arial")),
    style("/* c */" + font_face()),
    style(f"<![CDATA[{font_face()}]]>"),
    style(font_face().replace("Open Sans", "Open<!---->Sans")),
    style(""),
    svg(f"<style>{font_face()}</style>"),
    svg(f"<g><defs><style>{font_face()}</style></defs><style>{font_face()}</style></g>"),
    svg(f"<defs><style>{font_face()}</style><style>{font_face()}</style></defs>"),
    svg(f'<defs><style media="x">{font_face()}</style></defs>'),
    svg('<rect style="fill: url(https://evil.example/x#p)"/>'),
], ids=["two-rules", "import-first", "rule-after", "http-url", "not-base64", "closes-early", "family", "comment", "cdata",
        "comment-inside", "empty", "outside-defs", "second-outside-defs", "two-sheets", "attribute", "style-attribute-url"])
def test_the_style_sheet_is_the_export_s_font_and_nothing_else(data):
    assert not accepted(data)


@pytest.mark.parametrize("data", [
    b'<!DOCTYPE svg><svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
    b'<!DOCTYPE svg [<!ENTITY a "x">]><svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><text>&a;</text></svg>',
    b'<?xml-stylesheet href="https://evil.example/a.css"?><svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
    b'<?xml version="1.0" encoding="utf-16"?><svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
    '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'.encode("utf-16"),
    svg(head='xmlns="http://www.w3.org/1999/xhtml"'),
    svg('<g xmlns="http://www.w3.org/1999/xhtml"/>'),
    svg('<g xmlns:h="http://www.w3.org/1999/xhtml"/>'),
    svg('<script>x()</script>'), svg('<a href="https://evil.example/"/>'), svg('<foreignObject/>'), svg('<animate attributeName="href"/>'),
    svg('<rect onload="x()"/>'), svg('<use xlink:href="https://evil.example/a#b"/>'), svg('<image xlink:href="https://evil.example/a.png"/>'),
    svg('<image xlink:href="data:image/svg+xml;base64,AAAA"/>'), svg('<rect filter="url(#f)"/>'),
    svg('<rect style="fill:u\\72l(https://evil.example/x)"/>'), svg('<rect style="fill:image-set(\'https://evil.example/x\' 1x)"/>'),
    svg('<rect style="behavior:x"/>'), svg('<metadata><script>x()</script></metadata>'), svg('<rect>') ,
    b"<html><svg width='3' height='3'/></html>",
], ids=lambda data: re.sub(rb"[^A-Za-z]+", b"-", data[-70:]).decode())
def test_anything_not_on_the_list_is_refused(data):
    assert not accepted(data)


def test_a_colour_bar_s_local_reference_in_a_style_is_accepted():
    """Plotly writes a colour bar's gradient into the style attribute; only a reference to an element of the file is let through."""
    there = '<linearGradient id="g1"/>'
    for written in ("url('#g1')", "url(#g1)", "url(&quot;#g1&quot;)"):
        assert accepted(svg(there + f'<rect style="fill: {written};"/>')), written


@pytest.mark.parametrize("body", [
    '<rect style="fill:url(#gone)"/>', '<rect fill="url(#gone)"/>', '<g clip-path="url(#gone)"/>',
    '<g id="a.b"/><rect style="fill:url(#a.b)"/>', """<g id="a"/><rect style="fill:url('#a&quot;)"/>""",
], ids=["style", "attribute", "clip-path", "odd-id", "unbalanced-quote"])
def test_a_reference_names_an_element_of_the_file(body):
    assert not accepted(svg(body))


HIDDEN = ("font-family:'a{0};cursor:url(https://evil.example/c.png),auto;"
          "fill:url(https://evil.example/p.svg#g) blue;font-family:'")


@pytest.mark.parametrize("character", ["&#10;", "&#13;", "\n", "\r", "&#9;", "\t", "&#127;"],
                         ids=["lf", "cr", "literal-lf", "literal-cr", "tab", "literal-tab", "del"])
def test_no_attribute_value_holds_a_control_character(character):
    """CSS ends a string at a newline: what a quote seems to hold is then read as declarations, and the browser asks for both URLs."""
    assert not accepted(svg(f'<rect style="{HIDDEN.format(character)}"/>'))
    for name in ("font-family", "data-unformatted", "class"):
        assert not accepted(svg(f'<g {name}="a{character}b"/>')), name


def test_newlines_between_attributes_and_in_text_are_not_values():
    assert accepted(svg('<rect\n  x="1"\r\n\ty="2"/><text>a\nb</text>'))


def test_an_escaped_quote_does_not_open_a_string():
    """``\\'`` outside a string is a character to CSS and would open a string here: what follows would be hidden from the check."""
    assert not accepted(svg("""<rect style="font-family:a\\';fill:url(https://evil.example/p.svg#g) blue;font-family:\\'"/>"""))


def test_the_font_rule_is_the_one_fonts_js_writes():
    """fonts.js builds the rule from a template string: the server's pattern is held to it, so a change there fails here."""
    source = FONTS_JS.read_text(encoding="utf-8")
    template = re.search(r"_face = `([^`]+)`;", source).group(1)
    assert template.count("${") == 1, "the data is the one part that varies"
    written = re.sub(r"\$\{[^}]+\)\}", B64, template)
    assert "${" not in written and svg_check.FONT_FACE.fullmatch(written), written
    assert re.search(r"replace\(/\(<svg\\b\[\^>\]\*>\)/, `\$1<defs><style type=\"text/css\">\$\{css\}</style></defs>`\)", source), \
        "embedFonts puts it in <defs><style type=\"text/css\">"
