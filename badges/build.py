#!/usr/bin/env nix
#! nix shell --impure --expr ``with (builtins.getFlake "nixpkgs").legacyPackages.${builtins.currentSystem}; python3.withPackages (p: [ p.fonttools p.uharfbuzz ])``
#! nix --command python3
"""Draw the badges, and write the lines that put them in a README: ./build.py

A row of badges reads as one line, cut at 60 degrees, with a rule at each end:

    ------ with Zig v0.17 / with Nix flake / LLM assisted 4 ------

Every badge brings its own background, so it looks the same on a light and a
dark page. The lettering is outlined, because an SVG shown through <img> can
only use fonts the reader already has.
"""
import math, pathlib, re, subprocess
import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = pathlib.Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com/withre/about/main/badges"

###========================================
##   What there is
#==========================================
# To add a badge, add it here and run this again. A new language also needs its logo in logo/.

# directory, file, logo, name, value, link. Each reads "with NAME VALUE", and the logo goes by the name.
BADGES = [
    ("lang", "zig-0.17", "zig", "Zig", "v0.17", "https://ziglang.org"),
    ("lang", "zig-any", "zig", "Zig", "any build", "https://ziglang.org"),
    ("lang", "nix-flake", "nix", "Nix", "flake", "https://nixos.org"),
    ("lang", "rust-2024", "rust", "Rust", "2024", "https://rust-lang.org"),
    ("license", "mit", None, "MIT", "license", "LICENSE"),
]

# Height in px, and the artwork's own bounds where the official file has margins around it.
LOGOS = {
    "zig": (11.8, None),
    "nix": (13.2, (-1154, -1000, 2308, 2000)),
    "rust": (13.2, (18.7, 18.6, 104.7, 104.7)),
}

# Level 0 to 4: marker colour, tooltip.
LEVELS = [
    ("#878d93", "no LLM was used"),
    ("#039e93", "a person has reviewed every line"),
    ("#367ad1", "some parts may not have been thoroughly reviewed by a person"),
    ("#a550be", "around half of the code has not been reviewed by a person"),
    ("#d6356f", "almost no code has been reviewed by a person"),
]

###========================================
##   Drawing
#==========================================
GREY, INK, PAPER = "#b4bfca", "#29313b", "#e1e7ed"     # behind "with", behind the name, behind the value
LIGHT, MUTED = "#f1f4f7", "#98a4b0"                    # lettering on ink; on grey and paper it is ink
RULE = "#9aa6b2"

SHOWN = 20                              # how tall a badge is on the page, in px; change this to resize them all
# The numbers below are for a drawing 22 tall, which is scaled to SHOWN as a whole, lettering included.
HEIGHT, SIZE, BASELINE = 22, 13.4, 15.7
SLOPE = math.tan(math.radians(60))      # every diagonal rises at 60 degrees
LEAN = HEIGHT / SLOPE                   # so an edge moves this far from bottom to top
GAP, LOGO_GAP = 3.9, 3.5                # between words, and between a logo and its name
END, CUT = 8.4, 7                       # from the middle of a slanted edge to the lettering: outer edges, and cuts
MARKER = 10                             # the side of a level's triangle


def font(weight, _dir=[]):
    if not _dir:
        store = subprocess.run(["nix", "build", "--no-link", "--print-out-paths", "nixpkgs#route159"],
                               check=True, capture_output=True, text=True).stdout.strip()
        _dir.append(f"{store}/share/fonts/opentype")
    return f"{_dir[0]}/Route159-{weight}.otf"


def outline(text, weight, size=SIZE):
    """Path data with the baseline at y=0, the advance width, and the ink's (left, top, right, bottom)."""
    tt = TTFont(font(weight))
    glyphs, k = tt.getGlyphSet(), size / tt["head"].unitsPerEm
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb.Font(hb.Face(hb.Blob.from_file_path(font(weight)))), buf, {"kern": True, "liga": False, "lnum": True})
    path = SVGPathPen(glyphs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip(".") or "0")
    ink, x = BoundsPen(glyphs), 0.0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        glyph, at = glyphs[tt.getGlyphName(info.codepoint)], (k, 0, 0, -k, x + pos.x_offset * k, -pos.y_offset * k)
        glyph.draw(TransformPen(path, at))
        glyph.draw(TransformPen(ink, at))
        x += pos.x_advance * k + 0.1
    return path.getCommands(), x - 0.1, ink.bounds


def word(x, text, colour, weight="Regular"):
    """One word from x, and where it ends."""
    d, width, _ = outline(text, weight)
    return f'<path fill="{colour}" transform="translate({x:.2f} {BASELINE})" d="{d}"/>\n', x + width


def logo(x, name):
    """The official artwork from x, only scaled, and where it ends. One without colours of its own takes the lettering's."""
    height, box = LOGOS[name]
    source = (HERE / "logo" / f"{name}.svg").read_text()
    box = box or [float(v) for v in re.search(r'viewBox="([^"]+)"', source)[1].split()]
    art = re.search(r"<svg[^>]*>(.*)</svg>", source, re.S)[1]
    art = re.sub(r'\s*shape-rendering="[^"]*"', "", re.sub(r"\n\s*", "", art))
    # Whole numbers are precise enough at this size. Only inside points: a colour such as #77b6e1 also looks like a number.
    art = re.sub(r'points="[^"]*"', lambda m: re.sub(r"-?\d+\.\d+(e-?\d+)?", lambda v: f"{float(v[0]):.0f}", m[0]), art)
    k = height / box[3]
    fill = "" if "fill=" in art else f' fill="{LIGHT}"'
    return (f'<g{fill} transform="translate({x:.2f} {(HEIGHT - height) / 2:.2f}) scale({k:.5f}) translate({-box[0]:g} {-box[1]:g})">{art}</g>\n',
            x + box[2] * k)


def polygon(fill, *corners):
    """A filled shape from (x, y, ease) corners. Ease rounds a corner by that length; 0 keeps it sharp."""
    d = ""
    for i, (x, y, ease) in enumerate(corners):
        ends = []
        for px, py, _ in (corners[i - 1], corners[(i + 1) % len(corners)]):
            reach = ease / math.hypot(px - x, py - y)
            ends.append(f"{x + (px - x) * reach:.2f} {y + (py - y) * reach:.2f}")
        d += f"{'L' if d else 'M'}{ends[0]}" + (f"Q{x:.2f} {y:.2f} {ends[1]}" if ease else "")
    return f'<path fill="{fill}" d="{d}z"/>\n'


def value(x, text, level=None, first=False, top=0, scale=1.0):
    """The last slice, whose bottom edge starts at x, and where it ends.

    A level gets a marker: an equilateral triangle in the top right corner, rounded as that
    corner is, and the only thing whose colour depends on the level. `first` rounds the left
    side too, for a level shown on its own."""
    marked = level is not None
    d, width, (left, cap, right, foot) = outline(text, "Bold" if marked else "SemiBold", SIZE * scale)
    height, lean = HEIGHT * scale, LEAN * scale
    bottom = max(width + 2 * CUT * scale, 19 * scale)
    end = x + bottom + lean
    corner = (end, top, 4 * scale)
    edge = lambda side: ((end - side, top, 0), (end - side / 2, top + side * SLOPE / 2, 0))
    # The paper stops just inside the marker, so no light rim shows around the coloured corner.
    out = polygon(PAPER, (x, top + height, 4 * scale * first), (x + lean, top, 1.6 * scale * first),
                  *(edge(MARKER * scale - 0.6) if marked else [corner]), (x + bottom, top + height, 1.6 * scale))
    if marked:
        above, below = edge(MARKER * scale)
        out += polygon(LEVELS[level][0], above, corner, below)
    y = top + height / 2 - (cap + foot) / 2 if scale != 1 else BASELINE
    return out + f'<path fill="{INK}" transform="translate({(x + end - left - right) / 2 - marked * scale:.2f} {y:.2f})" d="{d}"/>\n', end


def badge(slices, text, level=None):
    """Slices of words and logos, left to right, then the value. Returns the drawing and its width."""
    shapes, lettering, start, pad = "", "", 0, END
    for fill, pieces in slices:
        x = start + LEAN / 2 + pad
        for draw, *what in pieces:
            art, x = draw(x, *what)
            lettering, x = lettering + art, x + (LOGO_GAP if draw is logo else GAP)
        cut, first = x - GAP + CUT - LEAN / 2, start == 0
        # Each slice runs half a pixel under the next one, so no seam shows between them.
        shapes += polygon(fill, (start, HEIGHT, 4 * first), (start + LEAN, 0, 1.6 * first), (cut + LEAN + 0.5, 0, 0), (cut + 0.5, HEIGHT, 0))
        start, pad = cut, CUT
    end, width = value(start, text, level)
    return shapes + end + lettering, width


DRAWN = {}      # name: (width, height) on the page, for the tags that show it


def write(name, width, body, label="", tooltip="", height=HEIGHT, shown=SHOWN):
    path = HERE / f"{name}.svg"
    path.parent.mkdir(exist_ok=True)
    named = f'role="img" aria-label="{label}"' if label else 'aria-hidden="true"'
    title = f"<title>{tooltip or label}</title>\n" if label else ""
    across = math.ceil(width * shown / height)     # whole pixels, so the next badge in a row starts on one
    DRAWN[name] = across, shown
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{across}" height="{shown}" viewBox="0 0 {across * height / shown:g} {height}" {named}>\n'
                    f"{title}{body}</svg>\n")


###========================================
##   Writing
#==========================================
LINE = 24       # a line of README text on GitHub, in px


def space(name):
    """The attributes that keep an image's place while it loads, so nothing on the page moves.

    A badge is shorter than its line of text, so with align="absmiddle" the width is enough. Leaving the
    height out matters when an image fails to load: GitHub turns a height into a max-height, which cuts
    the bottom off the alt text, and browsers draw a rule that has both sizes as an empty box."""
    across, tall = DRAWN[name]
    return f'width="{across}"' + (f' height="{tall}"' if tall > LINE else "")


def image(name, alt="", tooltip=""):
    return f'<img align="absmiddle" src="{RAW}/{name}.svg" {space(name)} alt="{alt}"' + (f' title="{tooltip}"' if tooltip else "") + ">"


def fit(path, prefix=""):
    """Put the right size on the badge images in a hand-written file. Nothing else in it changes."""
    def tag(m):
        bare = re.sub(r' (?:width|height)="\d*"', "", m[0])
        return re.sub(r'(src="[^"]*")', rf'\1 {space(m[1])}', bare)
    names = "|".join(map(re.escape, DRAWN))
    path.write_text(re.sub(rf'<img [^>]*src="{prefix}({names})\.svg"[^>]*>', tag, path.read_text()))


def main():
    for side, outer, inner in (("left", 0, 1), ("right", 1, 0)):   # fades out away from the badges
        write(f"separator/{side}", 60, f'<linearGradient id="fade" x1="{outer}" x2="{inner}"><stop offset="0" stop-color="{RULE}" stop-opacity="0"/><stop offset=".6" stop-color="{RULE}"/></linearGradient>\n'
                                       f'<path fill="url(#fade)" d="M0 {HEIGHT / 2 - 0.5}h60v1H0z"/>\n')
    lines = {"left": image("separator/left")}
    for directory, name, mark, title, text, link in BADGES:
        named = ([(logo, mark)] if mark else []) + [(word, title, LIGHT, "SemiBold")]
        body, width = badge([(GREY, [(word, "with", INK)]), (INK, named)], text)
        write(f"{directory}/{name}", width, body, f"with {title} {text}")
        lines[name] = f'<a href="{link}">{image(f"{directory}/{name}", f"with {title} {text}")}</a>'
    for n, (_, meaning) in enumerate(LEVELS):
        label = f"LLM assisted, level {n} of 4"
        body, width = badge([(INK, [(word, "LLM", LIGHT, "SemiBold"), (word, "assisted", MUTED)])], str(n), n)
        write(f"llm/{n}", width, body, label, f"{label}: {meaning}")
        lines[f"llm-{n}"] = f'<a href="https://github.com/withre/about#llm-assisted">{image(f"llm/{n}", f"LLM assisted {n}", f"{label}: {meaning}")}</a>'
        # The number on its own, for the list of levels in the main README: 48px is two lines of its text.
        body, width = value(0, str(n), n, first=True, top=4, scale=40 / HEIGHT)
        write(f"llm/tile-{n}", width, body, f"Level {n}", height=48, shown=48)
    lines["right"] = image("separator/right")

    note = "Written by build.py. README.org here says how to use these lines. Keep examples of ref markers out of this file: one that does not parse stops ref from reading any of it."
    org = [f"#+title: Badge lines for Org\n# {note}\n"] + [f"# ref:anchor {k}\n#+html:{v}\n# ref:end\n" for k, v in lines.items()]
    md = [f"<!-- {note} -->\n"] + [f"<!-- ref:anchor {k} -->\n{v}\n<!-- ref:end -->\n" for k, v in lines.items()]
    (HERE / "badges.org").write_text("\n".join(org))
    (HERE / "badges.md").write_text("\n".join(md))
    fit(HERE.parent / "README.md", "badges/")
    fit(HERE / "README.org")


if __name__ == "__main__":
    main()
