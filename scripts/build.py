#!/usr/bin/env python3
"""Draws the profile cards (assets/*.svg) and README.md from profile.json.

    pip install -r scripts/requirements.txt
    python scripts/build.py

No network, no secrets. The contribution graphs are drawn from scripts/contrib.json, which
scripts/fetch.py refreshes from the public contributions page. Every picture comes in light + dark, and a phone-width version of each
(GitHub swaps them with <picture> media queries), so text stays readable on small screens.
Fonts are subset and embedded in each SVG because GitHub does not load web fonts for <img>.
"""
import base64, io, json, math, os, sys
from datetime import date, timedelta
from collections import defaultdict
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "assets")

# ---------------------------------------------------------------- design tokens
LIGHT = dict(bg="#fbf6ee", card="#ffffff", text="#22201c", muted="#5f5a53", line="#22201c",
             yt="#ffd3cf", lx="#cfe6ff", rd="#ffe1b8", li="#d6f2dc", x="#e7defc", bd="#cdeff0",
             pop="#ff4f8b", on_pop="#22201c", go="#2fbf71", screen="#1e1f33",
             on_screen="#efedff", on_screen_muted="#b4b1d6")
DARK = dict(bg="#15172b", card="#1f2240", text="#f3f1ff", muted="#cac9e1", line="#0a0b18",
            yt="#7a2f3b", lx="#24477a", rd="#7a4b1c", li="#1f5a3a", x="#4a3a80", bd="#1b5560",
            pop="#ff7aa8", on_pop="#15172b", go="#4ade80", screen="#0f1022",
            on_screen="#efedff", on_screen_muted="#b4b1d6")
THEMES = {"light": LIGHT, "dark": DARK}
PASTELS = ["lx", "rd", "li", "x", "yt", "bd"]
# illustrations keep the light colours in both themes, so they stay visible on dark cards
ILL = dict(ink="#22201c", card="#ffffff", pop="#ff4f8b", lx="#cfe6ff", li="#d6f2dc", rd="#ffe1b8", x="#e7defc")

FONTS = {  # key: (family, weight, file)
    "f500": ("ZF", 500, "Fredoka-500.ttf"),
    "f600": ("ZF", 600, "Fredoka-600.ttf"),
    "f700": ("ZF", 700, "Fredoka-700.ttf"),
    "m400": ("ZM", 400, "DMMono-400.ttf"),
    "m500": ("ZM", 500, "DMMono-500.ttf"),
}
_tt = {k: TTFont(os.path.join(HERE, "fonts", f)) for k, (_, _, f) in FONTS.items()}


def text_width(s, font, size):
    tt = _tt[font]
    cmap, hmtx, upm = tt.getBestCmap(), tt["hmtx"], tt["head"].unitsPerEm
    w = 0
    for ch in s:
        g = cmap.get(ord(ch))
        if g is None:
            sys.exit(f"glyph {ch!r} (U+{ord(ch):04X}) is missing from {FONTS[font][2]}")
        w += hmtx[g][0]
    return w * size / upm


def wrap(s, font, size, maxw):
    lines, cur = [], ""
    for word in s.split(" "):
        t = (cur + " " + word).strip()
        if text_width(t, font, size) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _subset_b64(font_key, chars):
    f = TTFont(os.path.join(HERE, "fonts", FONTS[font_key][2]), recalcTimestamp=False)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga"]
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)) + " ")
    sub.subset(f)
    buf = io.BytesIO()
    f.flavor = "woff2"
    f.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


class Svg:
    def __init__(self, w, h, theme, label):
        self.w, self.h, self.theme, self.label = w, h, theme, label
        self.c = THEMES[theme]
        self.parts, self.defs = [], []
        self.used = defaultdict(set)
        self.bottom = 0          # lowest y drawn by content, used to size the canvas
        self.overflow = []       # text running past the right edge

    def col(self, k):
        return self.c.get(k, k)

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, font="f700", size=16, fill="text", anchor="start", extra=""):
        self.used[font].update(s)
        w = text_width(s, font, size)
        left = x - w if anchor == "end" else x - w / 2 if anchor == "middle" else x
        if left < -0.5 or left + w > self.w + 0.5:
            self.overflow.append(s)
        fam, wt, _ = FONTS[font]
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-weight="{wt}" font-size="{size}" '
                 f'fill="{self.col(fill)}" text-anchor="{anchor}" xml:space="preserve" {extra}>{escape(s)}</text>')
        return w

    def rect(self, x, y, w, h, fill="card", r=0, stroke=None, sw=2, extra=""):
        st = f' stroke="{self.col(stroke)}" stroke-width="{sw}"' if stroke else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" '
                 f'fill="{self.col(fill)}"{st} {extra}/>')

    def board(self):
        """Cream (or night) paper with a dot grid and an ink outline."""
        self.defs.append('<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse">'
                         f'<circle cx="11" cy="11" r="1.3" fill="{self.col("muted")}" '
                         f'opacity="{0.22 if self.theme == "light" else 0.16}"/></pattern>')
        self.rect(1, 1, self.w - 2, self.h - 2, "bg", 18, "line", 2)
        self.add(f'<rect x="2" y="2" width="{self.w - 4}" height="{self.h - 4}" rx="17" fill="url(#dots)"/>')

    def card(self, x, y, w, h, fill="card", r=14, shadow=4, sw=2):
        if shadow:
            self.rect(x + shadow, y + shadow, w, h, "line", r)
        self.rect(x, y, w, h, fill, r, "line", sw)
        self.bottom = max(self.bottom, y + h + shadow)

    def chip(self, x, y, label, fill, font="f700", size=14, h=30, pad=13, r=9, shadow=3, sw=2, tcol="text"):
        w = text_width(label, font, size) + pad * 2
        self.card(x, y, w, h, fill, r, shadow, sw)
        self.text(x + w / 2, y + h / 2 + size * 0.35, label, font, size, tcol, "middle")
        return w

    def flow(self, x, y, maxw, items, size, h, gap, start=0, **kw):
        """Chips left to right, wrapping at maxw. Returns the y just below the last row."""
        cx = x
        for i, label in enumerate(items):
            w = text_width(label, "f700", size) + kw.get("pad", 13) * 2
            if cx > x and cx + w > x + maxw:
                cx = x
                y += h + gap
            self.chip(cx, y, label, PASTELS[(i + start) % len(PASTELS)], size=size, h=h, **kw)
            cx += w + gap + 4
        return y + h

    def render(self):
        faces = "".join(
            f"@font-face{{font-family:{FONTS[k][0]};font-weight:{FONTS[k][1]};"
            f"src:url(data:font/woff2;base64,{_subset_b64(k, ch)}) format('woff2')}}"
            for k, ch in self.used.items())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(self.label)}">'
                f'<title>{escape(self.label)}</title><defs><style>{faces}</style>{"".join(self.defs)}</defs>'
                f'{"".join(self.parts)}</svg>')


def make(name, theme, phone, w, label, draw, pad=26, fixed_h=None):
    """Draw twice: once on a tall canvas to measure the content, then at its real height."""
    s = Svg(w, 2000, theme, label)
    draw(s)
    h = fixed_h or math.ceil(s.bottom + pad)
    s = Svg(w, h, theme, label)
    draw(s)
    if s.overflow:
        sys.exit(f"{name}: text runs past the edge: {s.overflow}")
    suffix = ("-phone" if phone else "") + f"-{theme}"
    with open(os.path.join(ASSETS, f"{name}{suffix}.svg"), "w", encoding="utf8") as f:
        f.write(s.render())


# ---------------------------------------------------------------- pieces
def mark(s, x, y, size, letters):
    """The ZK monogram, in light colours in both themes."""
    k = size / 88
    r = 22 * k
    s.add(f'<rect x="{x + 7 * k:.1f}" y="{y + 7 * k:.1f}" width="{size}" height="{size}" rx="{r:.1f}" fill="{ILL["pop"]}"/>')
    s.add(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{r:.1f}" fill="{LIGHT["bg"]}" '
          f'stroke="{ILL["ink"]}" stroke-width="{6 * k:.1f}"/>')
    s.used["f700"].update(letters)
    fs = 44 * k
    w = text_width(letters, "f700", fs)
    s.add(f'<text x="{x + size / 2:.1f}" y="{y + size / 2 + fs * 0.35:.1f}" font-family="ZF" font-weight="700" '
          f'font-size="{fs:.1f}" fill="{ILL["ink"]}" text-anchor="middle">{escape(letters)}</text>')
    s.bottom = max(s.bottom, y + size + 7 * k)
    return w


def hero(p, theme, phone):
    first = p["name"].split()[0]
    W = 440 if phone else 880

    def draw(s):
        s.board()
        if phone:
            mx, my, ms, ts, ty, tx = 26, 28, 64, 32, 78, 110
        else:
            mx, my, ms, ts, ty, tx = 44, 50, 92, 58, 112, 168
        mark(s, mx, my, ms, p["initials"])
        pre = "Hi, I'm "
        wpre = text_width(pre, "f700", ts)
        wname = text_width(first, "f700", ts)
        hp = 12 if not phone else 8
        s.rect(tx + wpre - hp, ty - ts * 0.88, wname + hp * 2, ts * 1.2, "yt", 14 if not phone else 10)
        s.text(tx, ty, pre, "f700", ts, "text")
        s.text(tx + wpre, ty, first, "f700", ts, "text")
        if phone:
            y = 140
            for ln in wrap(p["tagline"], "f500", 17, W - 52):
                s.text(26, y, ln, "f500", 17, "muted")
                y += 24
            s.flow(26, y + 8, W - 52, p["hero_chips"], 13, 28, 8, pad=11, r=8, shadow=3)
        else:
            y = ty + 40
            tw = W - tx - 40
            for ln in wrap(p["tagline"], "f500", 20, tw):
                s.text(tx, y, ln, "f500", 20, "muted")
                y += 28
            s.flow(tx, y + 6, tw, p["hero_chips"], 15, 32, 10, pad=14, shadow=3)
            # tilted tag, top right
            tag = p["hero_tag"]
            tw_ = text_width(tag, "f700", 18) + 34
            tx_, ty_ = W - 40 - tw_, 30
            s.add(f'<g transform="rotate(4 {tx_ + tw_ / 2:.1f} {ty_ + 20})">')
            s.card(tx_, ty_, tw_, 40, "pop", 10, 4, 2.5)
            s.text(tx_ + tw_ / 2, ty_ + 26.5, tag, "f700", 18, "on_pop", "middle")
            s.add("</g>")

    make("hero", theme, phone, W, f"Hi, I'm {first}. {p['tagline']}", draw, pad=30)


def whoami(p, theme, phone):
    W = 440 if phone else 880
    fs, lh = (13, 25) if phone else (18, 33)
    cw = text_width("m", "m400", fs)

    def draw(s):
        s.board()
        m = 22
        cx, cy, cwid = m, m, W - 2 * m
        # terminal window: height measured from its lines below, drawn after the lines are laid out
        lines = []
        lines.append(("cmd", "whoami"))
        lines.append(("run", [(p["whoami"]["handle"], "m500", "on_screen"), ("  ·  " + p["whoami"]["role"], "m400", "on_screen_muted")]))
        if phone:
            lines.append(("out", p["whoami"]["school"]))
        else:
            lines[-1][1].append(("  ·  " + p["whoami"]["school"], "m400", "on_screen_muted"))
        lines.append(("out", p["whoami"]["degree"] + "  ·  GPA " + p["gpa"]))
        lines.append(("gap", ""))
        lines.append(("cmd", "cat focus.txt"))
        for f in p["focus"]:
            lines.append(("arrow", f))
        lines.append(("gap", ""))
        lines.append(("cursor", ""))
        top = 56 if not phone else 46
        height = top + len(lines) * lh + 16
        s.card(cx, cy, cwid, height, "screen", 16, 5, 2.5)
        # title bar
        for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            s.add(f'<circle cx="{cx + 22 + i * 18}" cy="{cy + (22 if not phone else 19)}" r="{5.5 if not phone else 4.5}" fill="{c}"/>')
        s.text(cx + cwid / 2, cy + (27 if not phone else 23), p["whoami"]["title"], "m400", 12 if not phone else 10, "on_screen_muted", "middle")
        x0 = cx + 24
        y = cy + top + lh * 0.55
        for kind, val in lines:
            if kind == "cmd":
                s.text(x0, y, "$", "m500", fs, "pop")
                s.text(x0 + cw * 2, y, val, "m500", fs, "on_screen")
            elif kind == "run":
                xx = x0
                for t, f, c in val:
                    xx += s.text(xx, y, t, f, fs, c)
            elif kind == "out":
                s.text(x0, y, val, "m400", fs, "on_screen_muted")
            elif kind == "arrow":
                a = fs * 0.5
                ay = y - fs * 0.33
                s.add(f'<path d="M{x0:.1f} {ay:.1f}h{a * 1.5:.1f}m-{a * 0.55:.1f} -{a * 0.55:.1f}l{a * 0.55:.1f} {a * 0.55:.1f}l-{a * 0.55:.1f} {a * 0.55:.1f}" '
                      f'fill="none" stroke="{s.col("go")}" stroke-width="{2 if not phone else 1.6}" stroke-linecap="round" stroke-linejoin="round"/>')
                s.text(x0 + cw * 3, y, val, "m400", fs, "on_screen")
            elif kind == "cursor":
                s.text(x0, y, "$", "m500", fs, "pop")
                s.rect(x0 + cw * 2, y - fs * 0.95, cw, fs * 1.15, "pop", 1.5)
            y += lh
        s.bottom = cy + height + 5

    make("whoami", theme, phone, W, f"whoami: {p['whoami']['handle']}, {p['whoami']['role']}, {p['whoami']['school']}. "
         f"{p['whoami']['degree']}, GPA {p['gpa']}. Focus: {', '.join(p['focus'])}.", draw, pad=22)


def label(p, key, text, tint, theme, phone):
    W = 440 if phone else 880
    fs = 24 if phone else 32

    def draw(s):
        w = text_width(text, "f700", fs) + 44
        h = fs + 24
        s.card(6, 6, w, h, tint, 14, 4, 2.5)
        s.text(6 + w / 2, 6 + h / 2 + fs * 0.35, text, "f700", fs, "text", "middle")

    make(f"label-{key}", theme, phone, W, text, draw, pad=14)


def badge(p, key, text, fill, theme):
    def draw(s):
        w = text_width(text, "f700", 16) + 40
        s.card(3, 3, w, 36, fill, 10, 4, 2.5)
        s.text(3 + w / 2, 3 + 18 + 5.6, text, "f700", 16, "on_pop" if fill == "pop" else "text", "middle")
        s.w = math.ceil(w + 10)

    # width depends on the text, so measure first
    s = Svg(2000, 44, theme, text)
    draw(s)
    w = s.w
    s = Svg(w, 44, theme, text)
    draw(s)
    with open(os.path.join(ASSETS, f"badge-{key}-{theme}.svg"), "w", encoding="utf8") as f:
        f.write(s.render())


# ---- focus cards (2 x 2)
def icon(s, kind, x, y, size):
    k = size / 44
    ink, card = ILL["ink"], ILL["card"]
    sh = 3 * k
    s.add(f'<rect x="{x + sh:.1f}" y="{y + sh:.1f}" width="{size}" height="{size}" rx="{12 * k:.1f}" fill="{ink}"/>')
    s.add(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{12 * k:.1f}" fill="{card}" stroke="{ink}" stroke-width="2"/>')
    g = f'<g transform="translate({x:.1f} {y:.1f}) scale({k:.3f})" fill="none" stroke="{ink}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    if kind == "web":
        g += (f'<rect x="7" y="9" width="30" height="26" rx="5" fill="{ILL["lx"]}"/><path d="M7 17h30"/>'
              f'<circle cx="12" cy="13" r="1" fill="{ink}"/><circle cx="16.5" cy="13" r="1" fill="{ink}"/>'
              '<path d="M18 23.5l-3.5 3.5 3.5 3.5M26 23.5l3.5 3.5-3.5 3.5"/>')
    elif kind == "app":
        g += (f'<rect x="12" y="5" width="20" height="34" rx="5" fill="{ILL["li"]}"/><path d="M19 33.5h6"/>'
              f'<rect x="16" y="11" width="12" height="8" rx="2" fill="{ILL["pop"]}"/>')
    elif kind == "ml":
        pts_l, pts_m, pts_r = [(10, 12), (10, 22), (10, 32)], [(22, 17), (22, 27)], [(34, 22)]
        for a in pts_l:
            for b in pts_m:
                g += f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke-width="1.6"/>'
        for a in pts_m:
            g += f'<path d="M{a[0]} {a[1]}L34 22" stroke-width="1.6"/>'
        for px, py in pts_l + pts_m + pts_r:
            g += f'<circle cx="{px}" cy="{py}" r="3.6" fill="{ILL["rd"]}"/>'
    elif kind == "genai":
        g += (f'<path d="M20 6C21.5 15 27 20.5 36 22 27 23.5 21.5 29 20 38 18.5 29 13 23.5 4 22 13 20.5 18.5 15 20 6Z" fill="{ILL["x"]}"/>'
              f'<path d="M35 5v7M31.5 8.5h7" stroke-width="2"/><circle cx="35" cy="34" r="2.2" fill="{ILL["pop"]}" stroke-width="1.6"/>')
    g += "</g>"
    s.add(g)


def focus_cards(p, theme, phone):
    W = 220 if phone else 440
    ts, ds, cs, ch = (17, 13, 11, 22) if phone else (26, 16, 12.5, 26)
    isz = 36 if phone else 52
    pad = 14 if phone else 22
    tints = ["lx", "li", "rd", "x"]

    # equal heights across the four cards of a variant
    def layout(i, item, s=None):
        inner = W - 8 - pad * 2
        y = 4 + pad
        tx = 4 + pad + isz + (10 if phone else 14)
        if s:
            icon(s, item["icon"], 4 + pad, y, isz)
            if phone:
                s.text(tx, y + isz / 2 + 6, item["title"], "f700", ts, "text")
            else:
                s.text(tx, y + 24, item["title"], "f700", ts, "text")
                s.chip(tx, y + 34, "current focus", "go", "m500", 11, 20, 9, 7, 0, 1.5, "on_pop" if False else "#062b16")
        y += isz + (14 if phone else 16)
        dl = wrap(item["line"], "f500", ds, inner)
        for ln in dl:
            if s:
                s.text(4 + pad, y + ds, ln, "f500", ds, "text")
            y += ds + 6
        y += 10
        cyy = s.flow(4 + pad, y, inner, item["tech"], cs, ch, 6, start=i, pad=9, r=7, shadow=2, sw=1.5, ) if s else None
        return y if s is None else cyy

    def dry(i, item):
        t = Svg(W, 2000, theme, "")
        return layout(i, item, t)

    hmax = max(dry(i, it) for i, it in enumerate(p["focus_cards"])) + pad + 4
    for i, item in enumerate(p["focus_cards"]):
        def draw(s, i=i, item=item):
            tint = tints[i % 4]
            s.card(4, 4, W - 14, hmax - 14, tint, 18, 6, 2.5)
            # card() sets bottom; layout positions are relative to x=4,y=4
            layout(i, item, s)
            s.bottom = hmax

        make(f"focus-{item['id']}", theme, phone, W, f"{item['title']}: {item['line']}", draw, fixed_h=hmax)


# ---- project cards (2 per row)
def project_cards(p, theme, phone):
    W = 220 if phone else 440
    ts, ds, cs, ch = (17, 13, 11, 22) if phone else (26, 16, 12.5, 26)
    pad = 14 if phone else 22

    def layout(i, item, s):
        inner = W - 8 - pad * 2
        x, y = 4 + pad, 4 + pad
        s.text(x, y + ts * 0.8, item["title"], "f700", ts, "text")
        y += ts + (10 if phone else 14)
        for ln in wrap(item["line"], "f500", ds, inner):
            s.text(x, y + ds, ln, "f500", ds, "text")
            y += ds + 6
        y += 10
        return s.flow(x, y, inner, item["tech"], cs, ch, 6, start=i + 1, pad=9, r=7, shadow=2, sw=1.5)

    # equal heights across all the cards of a variant
    hmax = max(layout(i, it, Svg(W, 2000, theme, "")) for i, it in enumerate(p["projects"])) + pad + 4
    for i, item in enumerate(p["projects"]):
        def draw(s, i=i, item=item):
            s.card(4, 4, W - 14, hmax - 14, PASTELS[i % len(PASTELS)], 18, 6, 2.5)
            layout(i, item, s)
            s.bottom = hmax

        make(f"project-{item['id']}", theme, phone, W, f"{item['title']}: {item['line']}", draw, fixed_h=hmax)


# ---- tech stack
def stack(p, theme, phone):
    W = 440 if phone else 880

    def draw(s):
        s.board()
        y = 30
        for gi, (name, items) in enumerate(p["stack"]):
            if phone:
                s.text(26, y + 12, name.lower(), "m500", 12, "muted")
                y = s.flow(26, y + 22, W - 52, items, 13, 28, 8, start=gi * 2, pad=11, r=8) + 24
            else:
                s.text(44, y + 21, name.lower(), "m500", 15, "muted")
                y = s.flow(250, y, W - 250 - 40, items, 15, 32, 10, start=gi * 2, pad=14) + 26
        s.bottom = y

    make("stack", theme, phone, W, "Tech stack. " + " ".join(f"{n}: {', '.join(i)}." for n, i in p["stack"]), draw, pad=4)


# ---------------------------------------------------------------- contribution graphs
# Drawn like GitHub's graph (weeks as columns, Sunday on top) with the day's count printed in every cell.
# "6m" is the last 26 weeks; "12m" is the whole saved calendar, cut into stacked rows. On a phone the
# 6-month graph turns on its side (a week per row) so every count stays big enough to read.
def mix(a, b, t):
    """t of colour a over colour b (both #rrggbb), like CSS color-mix."""
    a = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * t + y * (1 - t)):02x}" for x, y in zip(a, b))


def _lum(hexc):
    c = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ink_on(fill):
    """The dark ink or the white card colour, whichever reads better on `fill`."""
    def contrast(a):
        la, lb = sorted((_lum(a), _lum(fill)), reverse=True)
        return (la + 0.05) / (lb + 0.05)
    return max((LIGHT["line"], LIGHT["card"]), key=contrast)


def sunday_of(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)


def level_of(count, top):
    if count <= 0 or top <= 0:
        return 0
    return min(4, max(1, math.ceil(4 * count / top)))


def count_text(count, maxw, size):
    """(text, size) for a day's count that fits `maxw`: shrink a long number a little, then use 1.2k."""
    txt = f"{count / 1000:.1f}k" if count >= 1000 else str(count)
    while text_width(txt, "m500", size) > maxw and size > 7:
        size -= 0.5
    return txt, size


class Dim:
    """Sizes of one layout. px/py: the pitch of a column and a row; cw/ch: the cell; rows: stacked blocks;
    num: the font size of the count inside a cell; side: weeks run down the page."""
    def __init__(self, W, cx, card_w, px, py, cw, ch, rx, label, head, rows=1, num=0, side=False):
        self.W, self.cx, self.card_w = W, cx, card_w
        self.px, self.py, self.cw, self.ch, self.rx = px, py, cw, ch, rx
        self.label, self.head, self.rows, self.num, self.side = label, head, rows, num, side


GRAPH_DIMS = {  # (kind, phone)
    ("6m", False): Dim(880, 28, 824, 30.5, 32, 28, 28, 6, 16, 24, num=13),            # 26 columns
    ("12m", False): Dim(880, 32, 816, 29, 29, 26, 26, 5, 15, 22, rows=2, num=12),     # two rows of 27 columns
    ("6m", True): Dim(440, 26, 388, 44, 42, 40, 36, 8, 16, 30, num=19, side=True),
    ("12m", True): Dim(440, 26, 388, 25.2, 25.2, 23, 23, 4, 15, 30, rows=4, num=12),  # four rows of 14 columns
}
SIDE_LABELS = 46          # width of the month column of a sideways graph
BLOCK_GAP = 14            # between stacked blocks


def graph_cells(contrib, kind):
    """([(date, count)], heading words) for "6m" or "12m". Today is the last day in the saved calendar."""
    days = {date.fromisoformat(k): v for k, v in contrib["days"].items()}
    today = max(days)
    start, words = (sunday_of(today) - timedelta(weeks=25), "in the last 6 months") if kind == "6m" else (min(days), "in the last 12 months")
    cells = [(start + timedelta(days=i), days.get(start + timedelta(days=i), 0)) for i in range((today - start).days + 1)]
    return cells, words


def graph_title(contrib, kind):
    cells, words = graph_cells(contrib, kind)
    total = sum(c for _, c in cells)
    return total, f"{total:,} contribution{'' if total == 1 else 's'} {words}"


def graph(contrib, kind, theme, phone):
    dim = GRAPH_DIMS[(kind, phone)]
    cells, _ = graph_cells(contrib, kind)
    total, title = graph_title(contrib, kind)
    start = cells[0][0]
    base = sunday_of(start)
    ncols = (cells[-1][0] - base).days // 7 + 1
    per = math.ceil(ncols / dim.rows)
    bh = dim.label + 8 + (per if dim.side else 7) * dim.py
    head_h = dim.head + (24 if phone else 0)          # on a phone the words go on a second line
    inner = 16 + head_h + 14 + dim.rows * bh + (dim.rows - 1) * BLOCK_GAP + 12 + 24 + 14
    s = Svg(dim.W, int(inner + 2 * 28), theme, title)
    s.board()
    x, y = dim.cx, 28
    s.rect(x + 4, y + 4, dim.card_w, inner, "line", 16)
    s.rect(x, y, dim.card_w, inner, "card", 16, "line", 2)
    nw = s.text(x + 16, y + 16 + dim.head, f"{total:,}", "f700", dim.head)
    words = title[len(f"{total:,}") + 1:]
    if phone:
        s.text(x + 16, y + 16 + dim.head + 24, words, "m400", 16)
    else:
        s.text(x + 16 + nw + 8, y + 16 + dim.head, words, "m400", dim.label + 1)

    top = max(c for _, c in cells)
    lv = [mix(s.col("muted"), s.col("card"), 0.14), s.col("li"), mix(s.col("go"), s.col("li"), 0.5), s.col("go"),
          mix(s.col("go"), s.col("line"), 0.7)]
    by = y + 16 + head_h + 14
    for r in range(dim.rows):
        c0 = r * per
        n = min(ncols, c0 + per) - c0
        gx = x + 16 + (SIDE_LABELS if dim.side else 0)
        gy = by + dim.label + 8
        if dim.side:
            for k, letter in enumerate("SMTWTFS"):
                s.text(gx + k * dim.px + dim.cw / 2, by + dim.label - 2, letter, "m400", dim.label, "muted", "middle")
        last_end, prev_month = -99, None
        for col in range(c0, c0 + n):                    # month names, one per month, never crowding
            mid = min(max(base + timedelta(days=7 * col + 3), start), cells[-1][0])
            if mid.month == prev_month:
                continue
            if dim.side:
                ly = gy + (col - c0) * dim.py + dim.ch / 2 + dim.label * 0.35
                if ly > last_end + 20:
                    s.text(x + 16, ly, mid.strftime("%b"), "m400", dim.label, "muted")
                    last_end, prev_month = ly, mid.month
            else:
                lx = gx + (col - c0) * dim.px
                if lx > last_end + 6:
                    s.text(lx, by + dim.label, mid.strftime("%b"), "m400", dim.label, "muted")
                    last_end, prev_month = lx + text_width("Mar", "m400", dim.label), mid.month
        for d, cnt in cells:                             # every day prints its count, a quiet 0 on an empty one
            col, row = (d - base).days // 7, (d.weekday() + 1) % 7
            if not c0 <= col < c0 + n:
                continue
            cx = gx + (row if dim.side else col - c0) * dim.px
            cy = gy + ((col - c0) if dim.side else row) * dim.py
            fill = lv[level_of(cnt, top)]
            s.rect(cx, cy, dim.cw, dim.ch, fill, dim.rx)
            txt, size = count_text(cnt, dim.cw - 4, dim.num)
            ink = mix(s.col("muted"), fill, 0.6) if cnt == 0 else ink_on(fill)
            s.text(cx + dim.cw / 2, cy + dim.ch / 2 + size * 0.35, txt, "m400" if cnt == 0 else "m500", size,
                   ink, "middle", extra=f'data-count="{cnt}"')
        by += bh + BLOCK_GAP
    ly = by - BLOCK_GAP + 12
    lw = text_width("Less", "m400", 15) + 8 + 5 * 18 + 5 + text_width("More", "m400", 15)
    lx = x + dim.card_w - 16 - lw
    lx += s.text(lx, ly + 16, "Less", "m400", 15, "muted") + 8
    for k in range(5):
        s.rect(lx + k * 18, ly + 2, 15, 15, lv[k], 3)
    s.text(lx + 5 * 18 + 5, ly + 16, "More", "m400", 15, "muted")
    s.text(x + 16, ly + 16, "per day" if phone else "contributions per day", "m400", 15, "muted")
    if s.overflow:
        sys.exit(f"graph-{kind}: text runs past the edge: {s.overflow}")
    suffix = ("-phone" if phone else "") + f"-{theme}"
    with open(os.path.join(ASSETS, f"graph-{kind}{suffix}.svg"), "w", encoding="utf8") as f:
        f.write(s.render())


# ---------------------------------------------------------------- README
def picture(name, alt, width="100%", height=None, phone=True):
    src = []
    if phone:
        src.append(f'<source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="assets/{name}-phone-dark.svg">')
        src.append(f'<source media="(max-width: 600px)" srcset="assets/{name}-phone-light.svg">')
    src.append(f'<source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">')
    dim = f'height="{height}"' if height else f'width="{width}"'
    return f'<picture>{"".join(src)}<img src="assets/{name}-light.svg" {dim} alt="{escape(alt, {chr(34): "&quot;"})}"></picture>'


def readme(p, contrib):
    L = p["links"]
    first = p["name"].split()[0]
    out = []
    out.append(f'<a href="{L["portfolio"]["url"]}">' + picture("hero", f"Hi, I'm {first}. {p['tagline']}") + "</a>\n")
    out.append('<p align="center">')
    for key in ("portfolio", "blog", "linkedin", "email"):
        out.append(f'<a href="{L[key]["url"]}">' + picture(f"badge-{key}", L[key]["label"], height=44, phone=False) + "</a>")
    out.append("</p>\n")
    out.append(picture("label-snake", "My contribution graph") + "\n")
    base = f"https://raw.githubusercontent.com/{p['user']}/{p['user']}/output"
    out.append(f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="{base}/github-contribution-grid-snake-dark.svg">\n'
               f'  <source media="(prefers-color-scheme: light)" srcset="{base}/github-contribution-grid-snake.svg">\n'
               f'  <img alt="github contribution grid snake animation" src="{base}/github-contribution-grid-snake.svg" width="100%">\n</picture>\n')
    wh = p["whoami"]
    out.append(picture("whoami", f"whoami: {wh['handle']}, {wh['role']}, {wh['school']}. {wh['degree']}, GPA {p['gpa']}. "
                       f"Focus: {', '.join(p['focus'])}.") + "\n")
    out.append(picture("label-focus", "What I'm focused on") + "\n")
    out.append('<p align="center">')
    for item in p["focus_cards"]:
        out.append(f'<a href="{L["portfolio"]["url"]}">' + picture(f"focus-{item['id']}", f"{item['title']}: {item['line']}", "49%") + "</a>")
    out.append("</p>\n")
    out.append(picture("label-projects", "Projects") + "\n")
    out.append('<p align="center">')
    for item in p["projects"]:
        out.append(f'<a href="https://github.com/{p["user"]}/{item["repo"]}">'
                   + picture(f"project-{item['id']}", f"{item['title']}: {item['line']}", "49%") + "</a>")
    out.append("</p>\n")
    out.append(picture("label-stack", "Tech stack") + "\n")
    out.append(picture("stack", "Tech stack. " + " ".join(f"{n}: {', '.join(i)}." for n, i in p["stack"])) + "\n")
    out.append(picture("graph-6m", graph_title(contrib, "6m")[1]) + "\n")
    total, title = graph_title(contrib, "12m")
    out.append(f"<details><summary>Last 12 months: {total:,} contribution{'' if total == 1 else 's'}</summary>\n")
    out.append(picture("graph-12m", title) + "\n")
    out.append("</details>\n")
    with open(os.path.join(ROOT, "README.md"), "w", encoding="utf8") as f:
        f.write("\n".join(out))


def main():
    p = json.load(open(os.path.join(ROOT, "profile.json"), encoding="utf8"))
    contrib = json.load(open(os.path.join(HERE, "contrib.json"), encoding="utf8"))
    os.makedirs(ASSETS, exist_ok=True)
    for f in os.listdir(ASSETS):
        if f.endswith(".svg"):
            os.remove(os.path.join(ASSETS, f))
    for theme in THEMES:
        for phone in (False, True):
            hero(p, theme, phone)
            whoami(p, theme, phone)
            stack(p, theme, phone)
            focus_cards(p, theme, phone)
            project_cards(p, theme, phone)
            graph(contrib, "6m", theme, phone)
            graph(contrib, "12m", theme, phone)
            label(p, "focus", "What I'm focused on", "lx", theme, phone)
            label(p, "stack", "Tech stack", "li", theme, phone)
            label(p, "snake", "Contribution graph", "rd", theme, phone)
            label(p, "projects", "Projects", "x", theme, phone)
        badge(p, "portfolio", "Portfolio", "pop", theme)
        badge(p, "blog", "Blog", "lx", theme)
        badge(p, "linkedin", "LinkedIn", "li", theme)
        badge(p, "email", "Email", "rd", theme)
    readme(p, contrib)
    print("built", len(os.listdir(ASSETS)), "images and README.md")


if __name__ == "__main__":
    main()
