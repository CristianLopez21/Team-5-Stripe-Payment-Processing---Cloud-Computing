"""Tiny matplotlib renderer for architecture diagrams that use the official AWS Architecture Icons.

The icons in ./icons come from the AWS Architecture Icons set, redistributed in the Apache-2.0
package aws-prototyping-sdk.aws-arch (see icons/README.md). Groups follow the AWS diagram
conventions: AWS Cloud, Region (teal, dashed), Availability Zone (blue, dashed), VPC (purple),
public subnet (green) and private subnet (teal).

Coordinates are in diagram units; one unit is UNIT inches on the page.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

ICONS = Path(__file__).resolve().parent / "icons"
UNIT = 0.5            # inches per diagram unit
ICON = 0.62           # default icon size, in units
FONT = 7.2            # label font size (pt)
SMALL = 6.2           # edge label / detail font size (pt)
INK = "#191919"
MUTED = "#545B64"     # AWS "squid ink" gray for arrows
HIGHLIGHT = "#f47230"  # marks the changes introduced by Delivery 4
LINE_H = FONT * 1.25 / 72 / UNIT  # height of one label line, in units

GROUPS = {
    # kind: (border color, fill, dashed, header icon)
    "aws_cloud": ("#232F3E", "none", False, "grp_aws_cloud"),
    "region": ("#00A4A6", "none", True, "grp_region"),
    "az": ("#147EBA", "none", True, None),
    "vpc": ("#8C4FFF", "none", False, "grp_vpc"),
    "public": ("#7AA116", "#F2F6E8", False, "grp_subnet_public"),
    "private": ("#00A4A6", "#E6F6F7", False, "grp_subnet_private"),
    "datacenter": ("#7D8998", "none", False, "grp_data_center"),
    "generic": ("#7D8998", "none", True, None),
    "plain": ("#7D8998", "#F7F8F8", False, None),
}

_icon_cache: dict[str, object] = {}


def icon_image(name: str):
    if name not in _icon_cache:
        _icon_cache[name] = mpimg.imread(ICONS / f"{name}.png")
    return _icon_cache[name]


@dataclass
class Node:
    x: float
    y: float
    icon: str
    label: str
    size: float = ICON
    lines: int = field(init=False)

    def __post_init__(self):
        self.lines = self.label.count("\n") + 1 if self.label else 0

    @property
    def top(self):
        return self.y + self.size / 2

    @property
    def bottom(self):  # below the label
        return self.y - self.size / 2 - 0.06 - self.lines * LINE_H

    def anchor(self, side: str, pad: float = 0.07):
        side, _, off = side.partition("+")
        off = float(off) if off else 0.0
        if side.endswith("-"):
            side, off = side[:-1], -off
        h = self.size / 2 + pad
        return {
            "n": (self.x + off, self.y + h),
            "s": (self.x + off, self.bottom - pad),
            "e": (self.x + h, self.y + off),
            "w": (self.x - h, self.y + off),
        }[side]

    def clip(self, toward, pad: float = 0.07):
        """Point where the ray from the icon center toward `toward` leaves the node box."""
        dx, dy = toward[0] - self.x, toward[1] - self.y
        if dx == 0 and dy == 0:
            return (self.x, self.y)
        hw = self.size / 2 + pad
        top, bot = self.y + hw, self.bottom - pad
        ts = []
        if dx:
            ts.append(hw / abs(dx))
        if dy > 0:
            ts.append((top - self.y) / dy)
        elif dy < 0:
            ts.append((self.y - bot) / -dy)
        t = min(ts)
        return (self.x + dx * t, self.y + dy * t)


class Diagram:
    def __init__(self, width: float, height: float, title: str | None = None, bottom: float = 0.0):
        self.w, self.h = width, height
        self.fig = plt.figure(figsize=(width * UNIT, (height - bottom) * UNIT))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, width)
        self.ax.set_ylim(bottom, height)
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        self.nodes: dict[str, Node] = {}
        if title:
            self.ax.text(0.15, height - 0.15, title, ha="left", va="top", fontsize=FONT + 2,
                         fontweight="bold", color=INK)

    # ---------------------------------------------------------------- groups
    def group(self, x0, y0, x1, y1, kind, label, highlight=False):
        color, fill, dashed, hicon = GROUPS[kind]
        if highlight:
            color = HIGHLIGHT
        self.ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, facecolor=fill, edgecolor=color,
                                    linewidth=1.1, linestyle=(0, (4, 3)) if dashed else "-", zorder=1))
        tx = x0 + 0.12
        if hicon:
            s = 0.36
            self.ax.imshow(icon_image(hicon), extent=(x0, x0 + s, y1 - s, y1), zorder=2)
            tx = x0 + s + 0.1
        self.ax.text(tx, y1 - 0.18, label, ha="left", va="center", fontsize=FONT,
                     color=color if kind not in ("aws_cloud", "datacenter", "plain") else INK,
                     fontweight="bold", zorder=9,
                     bbox=dict(boxstyle="square,pad=0.08", facecolor="white" if fill == "none" else fill,
                               edgecolor="none"))

    # ----------------------------------------------------------------- nodes
    def node(self, key, x, y, icon, label="", size=ICON, highlight=False, bold_first=True):
        n = Node(x, y, icon, label, size)
        self.nodes[key] = n
        s = size / 2
        self.ax.imshow(icon_image(icon), extent=(x - s, x + s, y - s, y + s), zorder=5)
        if label:
            first, _, rest = label.partition("\n")
            ytxt = y - s - 0.06
            self.ax.text(x, ytxt, first, ha="center", va="top", fontsize=FONT, color=INK,
                         fontweight="bold" if bold_first else "normal", zorder=6)
            if rest:
                self.ax.text(x, ytxt - LINE_H, rest, ha="center", va="top", fontsize=FONT - 0.6,
                             color="#444444", linespacing=1.15, zorder=6)
        if highlight:
            wide = max(len(line) for line in label.split("\n")) * FONT * 0.6 / 72 / UNIT if label else size
            hw = max(size, wide) / 2 + 0.14
            self.ax.add_patch(FancyBboxPatch((x - hw, n.bottom - 0.05), 2 * hw, n.top - n.bottom + 0.17,
                                             boxstyle="round,pad=0.02,rounding_size=0.12",
                                             facecolor="#FEF1EA", edgecolor=HIGHLIGHT, linewidth=1.2,
                                             zorder=4))
        return n

    def note(self, x, y, text, ha="left", box=True, size=SMALL, color=INK, va="center", zorder=7):
        kw = dict(boxstyle="round,pad=0.35,rounding_size=0.15", facecolor="white",
                  edgecolor="#BFC4CA", linewidth=0.8) if box else None
        self.ax.text(x, y, text, ha=ha, va=va, fontsize=size, color=color, bbox=kw,
                     linespacing=1.25, zorder=zorder)

    def legend_highlight(self, x, y, text):
        self.ax.add_patch(FancyBboxPatch((x, y - 0.13), 0.45, 0.26, boxstyle="round,pad=0.02,rounding_size=0.08",
                                         facecolor="#FEF1EA", edgecolor=HIGHLIGHT, linewidth=1.2, zorder=4))
        self.ax.text(x + 0.6, y, text, ha="left", va="center", fontsize=SMALL + 0.4, color=INK)

    def legend_line(self, x, y, text, dashed=False):
        self.ax.add_patch(FancyArrowPatch((x, y), (x + 0.6, y), arrowstyle="-|>", mutation_scale=9,
                                          linestyle=(0, (4, 2.5)) if dashed else "-", color=MUTED, lw=1.1))
        self.ax.text(x + 0.75, y, text, ha="left", va="center", fontsize=SMALL + 0.4, color=INK)

    # ----------------------------------------------------------------- edges
    def _end(self, spec, toward):
        if isinstance(spec, tuple):
            return spec
        key, _, side = spec.partition(":")
        n = self.nodes[key]
        return n.anchor(side) if side else n.clip(toward)

    def edge(self, a, b, via=(), label=None, dashed=False, color=MUTED, label_at=None,
             label_side="above", both=False, lw=1.1, label_dx=0.0, label_dy=0.0):
        via = list(via)
        first_target = via[0] if via else self._center(b)
        last_source = via[-1] if via else self._center(a)
        p0 = self._end(a, first_target)
        p1 = self._end(b, last_source)
        pts = [p0, *via, p1]
        style = (0, (4, 2.5)) if dashed else "-"
        xs, ys = zip(*pts)
        if len(pts) > 2:
            self.ax.plot(xs[:-1], ys[:-1], color=color, lw=lw, linestyle=style, zorder=3,
                         solid_capstyle="butt")
        self.ax.add_patch(FancyArrowPatch(pts[-2], pts[-1], arrowstyle="<|-|>" if both and len(pts) == 2 else "-|>",
                                          mutation_scale=10, color=color, lw=lw, linestyle=style,
                                          shrinkA=0, shrinkB=0, zorder=3))
        if both and len(pts) > 2:
            self.ax.add_patch(FancyArrowPatch(pts[1], pts[0], arrowstyle="-|>", mutation_scale=10,
                                              color=color, lw=lw, shrinkA=0, shrinkB=0, zorder=3))
        if label:
            if label_at is None:
                seg = max(range(len(pts) - 1), key=lambda i: math.dist(pts[i], pts[i + 1]))
                (xa, ya), (xb, yb) = pts[seg], pts[seg + 1]
                lx, ly = (xa + xb) / 2, (ya + yb) / 2
            else:
                lx, ly = label_at
            self.ax.text(lx + label_dx, ly + label_dy, label, ha="center", va="center", fontsize=SMALL,
                         color="#333333", linespacing=1.15, zorder=8,
                         bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none", alpha=0.92))
        return pts

    def _center(self, spec):
        if isinstance(spec, tuple):
            return spec
        key, _, side = spec.partition(":")
        n = self.nodes[key]
        return n.anchor(side) if side else (n.x, n.y)

    def save(self, path, dpi=220):
        path = Path(path)
        self.fig.savefig(path, dpi=dpi, facecolor="white")
        plt.close(self.fig)
        return path


# ------------------------------------------------------------------ sequence diagrams
class Sequence:
    """Sequence diagram with AWS icons as participant headers.

    steps: ("m", a, b, text[, dashed]) | ("note", a, b, text) | ("alt", [(cond, steps), ...])
    """

    ROW = 0.5
    GAP = 2.25

    def __init__(self, participants, steps, number=True):
        self.parts = participants  # [(key, icon, label)]
        self.steps = steps
        self.number = number
        self.xs = {k: 1.2 + i * self.GAP for i, (k, _, _) in enumerate(participants)}

    def _height(self, steps):
        h = 0.0
        for s in steps:
            if s[0] == "alt":
                h += sum(self._height(sub) + self.ROW * 0.9 for _, sub in s[1]) + 0.25
            elif s[0] == "note":
                h += self.ROW * (1 + s[3].count("\n") * 0.6) + 0.1
            else:
                h += self.ROW
        return h

    def render(self, path):
        width = 1.2 * 2 + (len(self.parts) - 1) * self.GAP
        head = 1.55
        body = self._height(self.steps) + 0.4
        d = Diagram(width, head + body)
        self.d, self.ax = d, d.ax
        top = head + body
        for key, icon, label in self.parts:
            x = self.xs[key]
            d.node(key, x, top - 0.5, icon, label, size=0.56)
            self.ax.plot([x, x], [d.nodes[key].bottom - 0.05, 0.15], color="#BFC4CA", lw=0.9,
                         linestyle=(0, (3, 3)), zorder=1)
        self.y = top - head
        self.n = 0
        self._draw(self.steps)
        return d.save(path)

    def _draw(self, steps):
        for s in steps:
            kind = s[0]
            if kind == "m":
                _, a, b, text, *rest = s
                dashed = bool(rest and rest[0])
                self.y -= self.ROW
                xa, xb = self.xs[a], self.xs[b]
                y = self.y + 0.12
                self.ax.add_patch(FancyArrowPatch((xa, y), (xb, y), arrowstyle="-|>", mutation_scale=9,
                                                  color=MUTED, lw=1.0, linestyle=(0, (4, 2.5)) if dashed else "-",
                                                  shrinkA=0, shrinkB=0, zorder=4))
                self.n += 1
                label = f"{self.n}. {text}" if self.number else text
                lo = min(xa, xb)
                self.ax.text(lo + 0.08 if xa != xb else xa, y + 0.07, label, ha="left", va="bottom",
                             fontsize=SMALL, color=INK, zorder=6,
                             bbox=dict(boxstyle="square,pad=0.05", facecolor="white", edgecolor="none", alpha=0.85))
            elif kind == "note":
                _, a, b, text = s
                lines = text.count("\n") + 1
                h = self.ROW * (1 + (lines - 1) * 0.6)
                self.y -= h + 0.1
                x0, x1 = self._note_span(a, b, text)
                self.ax.add_patch(Rectangle((x0, self.y + 0.08), x1 - x0, h - 0.06, facecolor="#FFF7DB",
                                            edgecolor="#D9B54A", lw=0.8, zorder=5))
                self.ax.text((x0 + x1) / 2, self.y + 0.05 + h / 2, text, ha="center", va="center",
                             fontsize=SMALL, color=INK, zorder=6, linespacing=1.2)
            elif kind == "alt":
                branches = s[1]
                x0, x1 = self._span(branches)
                ytop = self.y - 0.1
                self.y = ytop
                for i, (cond, sub) in enumerate(branches):
                    self.y -= self.ROW * 0.9
                    if i == 0:
                        self.ax.add_patch(Rectangle((x0, self.y + 0.12), 0.48, self.ROW * 0.9 - 0.12,
                                                    facecolor="#E9EBED", edgecolor="#7D8998", lw=0.8, zorder=5))
                        self.ax.text(x0 + 0.24, self.y + 0.06 + self.ROW * 0.45, "alt", ha="center", va="center",
                                     fontsize=SMALL, fontweight="bold", zorder=6)
                    else:
                        self.ax.plot([x0, x1], [self.y + self.ROW * 0.9, self.y + self.ROW * 0.9], color="#7D8998",
                                     lw=0.8, linestyle=(0, (4, 3)), zorder=5)
                    self.ax.text(x0 + 0.6, self.y + 0.06 + self.ROW * 0.45, f"[{cond}]", ha="left",
                                 va="center", fontsize=SMALL, color="#333333", style="italic", zorder=6)
                    self._draw(sub)
                self.y -= 0.15
                self.ax.add_patch(Rectangle((x0, self.y), x1 - x0, ytop - self.y, facecolor="none",
                                            edgecolor="#7D8998", lw=0.9, zorder=5))

    def _note_span(self, a, b, text):
        xa, xb = sorted((self.xs[a], self.xs[b]))
        need = max(len(t) for t in text.split("\n")) * SMALL * 0.6 / 72 / UNIT + 0.5
        half = max((xb - xa) / 2 + 0.7, need / 2)
        mid = (xa + xb) / 2
        return mid - half, mid + half

    def _span(self, branches):
        keys = self._keys(branches)
        x0 = min(self.xs[k] for k in keys) - 0.95
        x1 = max(self.xs[k] for k in keys) + 0.95
        for _, sub in branches:
            for st in sub:
                if st[0] == "note":
                    n0, n1 = self._note_span(st[1], st[2], st[3])
                    x0, x1 = min(x0, n0 - 0.15), max(x1, n1 + 0.15)
        return x0, x1

    def _keys(self, branches):
        keys = set()
        for _, sub in branches:
            for s in sub:
                if s[0] in ("m", "note"):
                    keys.update((s[1], s[2]))
                elif s[0] == "alt":
                    keys.update(self._keys(s[1]))
        return keys
