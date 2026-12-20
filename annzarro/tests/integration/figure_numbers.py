"""The numbers IN an exported SVG: bars, slices, texts, the colours of points and of heatmap cells, the place of a density, read from the file alone.

A value comes from the geometry against the axis' own ticks, or from a colour against the colour bar's own gradient and ticks; a group from the legend's
entry of that colour. Nothing here asks the page, the server or the recipe in the file.
"""
import base64
import io
import math
import re
import xml.etree.ElementTree as ET

import numpy as np

SVG, HREF = "{http://www.w3.org/2000/svg}", "{http://www.w3.org/1999/xlink}href"


def _number(text):
    try:
        return float(text.replace("\u2212", "-").replace(",", ""))
    except ValueError:
        return None


def _colour(text):
    found = re.search(r"rgba?\(([^)]*)\)", text or "")
    return tuple(int(float(c)) for c in found.group(1).split(",")[:3]) if found else None


def _style(node, name):
    found = re.search(rf"(?:^|;)\s*{name}:\s*([^;]+)", node.get("style") or "")
    return found.group(1) if found else None


def _move(node):
    found = re.search(r"translate\(([-\d.]+)(?:,\s*([-\d.]+))?", node.get("transform") or "")
    return (float(found.group(1)), float(found.group(2) or 0)) if found else (0.0, 0.0)


class Figure:
    def __init__(self, text):
        self.root = ET.fromstring(re.sub(r'<metadata id="annzarro-recipe">.*?</metadata>', "", text, flags=re.S))
        self.up = {child: parent for parent in self.root.iter() for child in parent}

    def _of(self, cls, under=None):
        return [n for n in (self.root if under is None else under).iter() if cls in (n.get("class") or "").split()]

    def _at(self, node):
        """Where the origin of ``node`` is in the picture (its own move included)."""
        x = y = 0.0
        while node is not None:
            dx, dy = _move(node)
            x, y, node = x + dx, y + dy, self.up.get(node)
        return x, y

    def texts(self):
        return ["".join(t.itertext()) for t in self.root.iter(SVG + "text")]

    # --- axes and legend

    def ticks(self, axis="x"):
        """[(pixel, text)] of an axis: 'x', 'y', 'x2'..."""
        out = []
        for g in self._of(axis + "tick"):
            for t in g.iter(SVG + "text"):
                out.append((self._at(t)["xy".index(axis[0])], "".join(t.itertext())))
        return sorted(out)

    def scale(self, axis="x"):
        """(value -> pixel, pixel -> value) of a number axis."""
        at = [(p, _number(t)) for p, t in self.ticks(axis)]
        a, b = np.polyfit([v for _, v in at], [p for p, _ in at], 1)
        return (lambda v: a * np.asarray(v, dtype=float) + b), (lambda p: (np.asarray(p, dtype=float) - b) / a)

    def legend(self):
        """{colour: name}."""
        out = {}
        for entry in self._of("traces"):
            name = "".join("".join(t.itertext()) for t in self._of("legendtext", entry))
            for shape in entry.iter(SVG + "path"):
                for key in ("fill", "stroke"):
                    colour = _colour(_style(shape, key))
                    if colour and _style(shape, key + "-opacity") != "0" and colour not in ((68, 68, 68), (255, 255, 255)):
                        out.setdefault(colour, name)
        return out

    def named(self, colour, names=None):
        """The legend's name for a colour (the nearest entry, within the rounding of a raster), or None."""
        names = names or self.legend()
        best = min(names, key=lambda c: sum((a - b) ** 2 for a, b in zip(c, colour)), default=None)
        return names[best] if best is not None and max(abs(a - b) for a, b in zip(best, colour)) <= 24 else None

    # --- marks

    def bars(self, numbers=False):
        """{(group or None, label or bin centre): value} of the bars that are drawn with a height; the label is the nearest x tick."""
        ticks, names, (_, value) = self.ticks("x"), self.legend(), self.scale("y")
        middle = self.scale("x")[1] if numbers else None
        out = {}
        for trace in self._of("bars"):
            for point in self._of("point", trace):
                path = point.find(SVG + "path")
                found = re.match(r"M([-\d.]+),([-\d.]+)V([-\d.]+)H([-\d.]+)", path.get("d") or "")
                if not found:
                    continue                                     # M0,0Z: a bar of nothing
                x0, base, top, x1 = map(float, found.groups())
                dx, dy = self._at(path)
                x, height = (x0 + x1) / 2 + dx, float(value(top + dy) - value(base + dy))
                label = round(float(middle(x)), 3) if numbers else min(ticks, key=lambda t: abs(t[0] - x))[1]
                key = (self.named(_colour(_style(path, "fill")), names) if names else None, label)
                out[key] = out.get(key, 0.0) + height
        return out

    def slices(self):
        """{group: fraction of the circle}."""
        names, out = self.legend(), {}
        for g in self._of("slice"):
            path = next(p for p in g.iter(SVG + "path") if "surface" in (p.get("class") or ""))
            n = r"([-\d.e]+)"
            found = re.search(rf"l{n},{n}a[-\d.e]+,[-\d.e]+ 0 (\d) \d {n},{n}Z", path.get("d"))
            if not found:                                        # one group only: the whole circle, two half arcs
                assert len(self._of("slice")) == 1, path.get("d")
                return {self.named(_colour(_style(path, "fill")), names): 1.0}
            x, y, large, dx, dy = map(float, found.groups())
            turn = (math.atan2(y + dy, x + dx) - math.atan2(y, x)) % (2 * math.pi)
            assert (turn > math.pi) == bool(large)
            out[self.named(_colour(_style(path, "fill")), names)] = turn / (2 * math.pi)
        return out

    def pictures(self):
        """[(x, y, width, height, RGBA array)] of the images in the file, in the order they are laid over each other."""
        from PIL import Image
        out = []
        for image in self.root.iter(SVG + "image"):
            data = base64.b64decode(image.get(HREF).split(",", 1)[1])
            dx, dy = self._at(image)
            w, h = (float(image.get(k).replace("px", "")) for k in ("width", "height"))
            out.append((float(image.get("x")) + dx, float(image.get("y")) + dy, w, h, np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))))
        return out

    def seen(self, x, y):
        """The colour and the opacity (0 to 1) of the pictures at the pixels ``x``, ``y``: arrays (n, 3) and (n,)."""
        x, y = np.atleast_1d(x), np.atleast_1d(y)
        colour, opacity = np.full((x.size, 3), 255.0), np.zeros(x.size)
        for px, py, w, h, rgba in self.pictures():
            col, row = np.floor((x - px) / w * rgba.shape[1]).astype(int), np.floor((y - py) / h * rgba.shape[0]).astype(int)
            inside = (col >= 0) & (row >= 0) & (col < rgba.shape[1]) & (row < rgba.shape[0])
            got = rgba[np.clip(row, 0, rgba.shape[0] - 1), np.clip(col, 0, rgba.shape[1] - 1)].astype(float)
            a = np.where(inside, got[:, 3] / 255, 0)[:, None]
            colour = got[:, :3] * a + colour * (1 - a)
            opacity = 1 - (1 - opacity) * (1 - a[:, 0])
        return colour, opacity

    def points(self, x, y):
        """The colours of the points at the data positions ``x``, ``y``, as ``seen``."""
        return self.seen(self.scale("x")[0](x), self.scale("y")[0](y))

    def groups_at(self, x, y):
        """The legend's name of each point at ``x``, ``y``; None where there is no point or a colour the legend does not have."""
        names = self.legend()
        colour, opacity = self.points(x, y)
        return np.array([self.named(tuple(c), names) if o > 0.5 else None for c, o in zip(colour, opacity)], dtype=object)

    def values_of(self, colours):
        """The numbers that colours stand for, by the colour bar: the nearest place on its gradient, read against its ticks. Also how far off the colour is."""
        fill = next(n for n in self._of("cbfill"))
        gradient = re.search(r"#([\w-]+)", _style(fill, "fill")).group(1)
        stops = next(g for g in self.root.iter(SVG + "linearGradient") if g.get("id") == gradient)
        at = [(float(s.get("offset").rstrip("%")) / 100, _colour(s.get("stop-color"))) for s in stops]
        t = np.linspace(0, 1, 2001)
        ramp = np.stack([np.interp(t, [o for o, _ in at], [c[k] for _, c in at]) for k in range(3)], axis=1)
        top = self._at(fill)[1] + float(fill.get("y"))
        height = float(fill.get("height"))
        axis = next(n for n in self._of("cbaxis"))
        ticks = [(self._at(x)[1], _number("".join(x.itertext()))) for x in axis.iter(SVG + "text")]
        a, b = np.polyfit([p for p, _ in ticks], [v for _, v in ticks], 1)
        far = ((np.asarray(colours, dtype=float)[:, None, :] - ramp[None]) ** 2).sum(axis=2)
        best = far.argmin(axis=1)
        return a * (top + (1 - t[best]) * height) + b, np.sqrt(far.min(axis=1))

    def heat(self):
        """{(x label, y label): value} of a heatmap: each cell's colour by the colour bar."""
        cells = [(a, b) for a in self.ticks("x") for b in self.ticks("y")]
        colour, _ = self.seen(np.array([a[0] for a, _ in cells]), np.array([b[0] for _, b in cells]))
        values, off = self.values_of(colour)
        assert off.max() < 12, "a heatmap cell has a colour that its colour bar does not have"
        return {(a[1], b[1]): float(v) for (a, b), v in zip(cells, values)}

    def dots(self):
        """{(x label, y label): value} of a dot plot: each dot's colour by the colour bar. The dots of the size legend stand outside the ticks."""
        xs, ys, at = self.ticks("x"), self.ticks("y"), {}
        for point in self._of("point"):
            colour = _colour(_style(point, "fill"))
            x, y = self._at(point)
            a, b = min(xs, key=lambda t: abs(t[0] - x)), min(ys, key=lambda t: abs(t[0] - y))
            if colour and abs(a[0] - x) < 2 and abs(b[0] - y) < 2:
                at[a[1], b[1]] = colour
        values, _ = self.values_of(list(at.values()))
        return {k: float(v) for k, v in zip(at, values)}

    def radii(self):
        """{(x label, y label): radius} of the dots of a dot plot, in pixels."""
        xs, ys, out = self.ticks("x"), self.ticks("y"), {}
        for point in self._of("point"):
            found = re.match(r"M([\d.]+),0A", point.get("d") or "")
            x, y = self._at(point)
            a, b = min(xs, key=lambda t: abs(t[0] - x)), min(ys, key=lambda t: abs(t[0] - y))
            if found and abs(a[0] - x) < 2 and abs(b[0] - y) < 2:
                out[a[1], b[1]] = float(found.group(1))
        return out

    def size_legend(self):
        """[(radius in the plot's own pixels, the number beside it)] of the dots that a dot plot explains its sizes with."""
        times = next((int(m.group(1)) for m in (re.search(r"legend scaled 1:(\d+)", t) for t in self.texts()) if m), 1)
        right, texts, out = max(p for p, _ in self.ticks("x")) + 20, self._placed_texts(), []
        for point in self._of("point"):
            found, (x, y) = re.match(r"M([\d.]+),0A", point.get("d") or ""), self._at(point)
            beside = [(abs(ty - y), _number(t)) for tx, ty, t in texts if 0 < tx - x < 30 and abs(ty - y) < 8 and _number(t) is not None]
            if found and x > right and beside:
                out.append((float(found.group(1)) * times, min(beside)[1]))
        return out

    def _placed_texts(self, under=None):
        """[(x, y, text)]: where each text stands."""
        out = []
        for t in (self.root if under is None else under).iter(SVG + "text"):
            x, y = self._at(t)
            out.append((x + float(t.get("x") or 0), y + float(t.get("y") or 0), "".join(t.itertext())))
        return out

    def circles(self):
        """[(x, y, radius)] of the circles of a Venn, in the order of its sets."""
        out = []
        for layer in self._of("shapelayer"):
            for path in layer.iter(SVG + "path"):
                found = re.match(r"M([-\d.]+),([-\d.]+)A([\d.]+),", path.get("d") or "")
                if found:
                    right, y, r = map(float, found.groups())
                    dx, dy = self._at(path)
                    out.append((right - r + dx, y + dy, r))
        return out

    def venn(self):
        """({the circles a count stands in: its text}, {circle: the name that stands nearest to it})."""
        circles, regions, names = self.circles(), {}, {}
        for x, y, text in self._placed_texts():
            if re.match(r"[A-Z] \u00b7 ", text):
                names[min(range(len(circles)), key=lambda i: math.hypot(circles[i][0] - x, circles[i][1] - y))] = text
            elif re.fullmatch(r"[\d,]+\.?\d*", text):
                inside = frozenset(i for i, (cx, cy, r) in enumerate(circles) if math.hypot(cx - x, cy - y) < r)
                if inside:
                    regions[inside] = text
        return regions, names

    def upset(self):
        """{the names of the sets whose dots are dark in a column: the number over its bar}."""
        rows = self.ticks("y2")
        dots = []
        for point in self._of("point"):
            x, y = self._at(point)
            near = min(rows, key=lambda t: abs(t[0] - y))
            colour = _colour(_style(point, "fill"))
            if colour and re.match(r"M[\d.]+,0A", point.get("d") or "") and abs(near[0] - y) < 8:
                dots.append((x, near[1], sum(colour)))
        dark = min(d[2] for d in dots) + 60
        numbers = [(x, text) for x, _, text in (t for n in self._of("bartext") for t in [(self._at(n)[0] + float(n.get("x") or 0), 0, "".join(n.itertext()))])]
        out = {}
        for x in sorted({round(d[0], 1) for d in dots}):
            inside = frozenset(name for at, name, c in dots if abs(at - x) < 1 and c <= dark)
            out[inside] = min(numbers, key=lambda n: abs(n[0] - x))[1]
        return out

    def isolines(self):
        """[(group, x, y)] of the lines of equal density: the group by the line's colour, its points as arrays in the axes' numbers."""
        names, (_, vx), (_, vy), out = self.legend(), self.scale("x"), self.scale("y"), []
        for path in (p for trace in self._of("contour") for p in trace.iter(SVG + "path") if _style(p, "fill") == "none" and _colour(_style(p, "stroke"))):
            at = np.array([[float(a), float(b)] for a, b in re.findall(r"([-\d.]+),([-\d.]+)", path.get("d") or "")])
            if len(at):
                dx, dy = self._at(path)
                out.append((self.named(_colour(_style(path, "stroke")), names), vx(at[:, 0] + dx), vy(at[:, 1] + dy)))
        return out

    def peaks(self):
        """{group: (x, y)} of a density: the middle of the innermost contours of each colour."""
        names, (_, vx), (_, vy) = self.legend(), self.scale("x"), self.scale("y")
        found = {}
        for trace in self._of("contour"):
            for path in trace.iter(SVG + "path"):
                group = next((self.named(c, names) for c in (_colour(_style(path, k)) for k in ("stroke", "fill")) if c and self.named(c, names)), None)
                at = np.array([[float(n) for n in pair.split(",")] for pair in re.findall(r"[-\d.]+,[-\d.]+", path.get("d") or "")])
                if group is None or len(at) < 8:
                    continue
                dx, dy = self._at(path)
                size = np.ptp(at[:, 0]) * np.ptp(at[:, 1])
                if group not in found or size < found[group][0]:
                    found[group] = (size, float(vx(at[:, 0].mean() + dx)), float(vy(at[:, 1].mean() + dy)))
        return {k: v[1:] for k, v in found.items()}
