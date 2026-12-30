"""
Convert a portrait image (source-prepped.png) into a monochrome ASCII-art SVG
that types in row-by-row like a terminal and holds.

Uses Pillow when available, and falls back to macOS `sips` + stdlib BMP parsing
so the script runs on a clean macOS Python install without extra dependencies.
"""
import html
import os
import re
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PREPPED = os.path.join(HERE, "..", "source-prepped.png")
DEFAULT_RAW = os.path.join(HERE, "..", "source-photo.png")
SRC = sys.argv[1] if len(sys.argv) > 1 else (
    DEFAULT_PREPPED if os.path.exists(DEFAULT_PREPPED) else DEFAULT_RAW
)
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "vivek-ascii.svg")

COLS = int(os.environ.get("COLS", 180))
ART_W_TARGET = 800
CELL_W = ART_W_TARGET / COLS
CELL_H = CELL_W * 15 / 8
ROWS = round(COLS * 8 / 15)
RAMP = " .`:-=+*cs#%@"

CONTRAST = 1.05
BRIGHTNESS = 1.0
GAMMA = 1.18
WHITE_FLOOR = 0.80

PAD = 20
TITLEBAR_H = 30
STATUS_H = 30
ART_W = COLS * CELL_W
ART_H = ROWS * CELL_H
CANVAS_W = ART_W + PAD * 2
CANVAS_H = TITLEBAR_H + ART_H + STATUS_H + PAD

BG = "#0d1117"
BG2 = "#111722"
FRAME = "#30363d"
TITLE_TEXT = "#7d8590"
INK = "#c9d1d9"
CURSOR = "#c9d1d9"

ROW_DUR = 5.8 / ROWS
STAGGER = ROW_DUR


def sample_grayscale_grid(path: str, cols: int, rows: int) -> list[list[float]]:
    """Return a rows x cols matrix of grayscale luminance values in [0, 255], padded square onto white."""
    try:
        from PIL import Image, ImageEnhance, ImageOps

        im = Image.open(path).convert("L")
        im = ImageEnhance.Brightness(im).enhance(BRIGHTNESS)
        im = ImageEnhance.Contrast(im).enhance(CONTRAST)
        side = max(im.size)
        im = ImageOps.pad(im, (side, side), method=Image.LANCZOS, color=255)
        im = im.resize((cols, rows), Image.LANCZOS)
        px = im.load()
        return [[float(px[x, y]) for x in range(cols)] for y in range(rows)]
    except ImportError:
        return _sample_via_sips_bmp(path, cols, rows)


def _sample_via_sips_bmp(path: str, cols: int, rows: int) -> list[list[float]]:
    """Resample image via macOS `sips` preserving aspect ratio on a white square canvas."""
    out_meta = subprocess.check_output(
        ["sips", "-g", "pixelWidth", "-g", "pixelHeight", path],
        text=True,
        stderr=subprocess.DEVNULL,
    )
    src_w = int(re.search(r"pixelWidth:\s*(\d+)", out_meta).group(1))
    src_h = int(re.search(r"pixelHeight:\s*(\d+)", out_meta).group(1))
    if src_w >= src_h:
        fit_w = cols
        fit_h = max(1, round(rows * src_h / src_w))
    else:
        fit_h = rows
        fit_w = max(1, round(cols * src_w / src_h))

    with tempfile.NamedTemporaryFile(suffix=".bmp", delete=False) as tmp:
        bmp_path = tmp.name
    try:
        subprocess.run(
            ["sips", "-z", str(fit_h), str(fit_w), "-s", "format", "bmp", path, "--out", bmp_path],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with open(bmp_path, "rb") as fh:
            raw = fh.read()
    finally:
        if os.path.exists(bmp_path):
            os.remove(bmp_path)

    data_offset = struct.unpack_from("<I", raw, 10)[0]
    width, height = struct.unpack_from("<ii", raw, 18)
    bpp = struct.unpack_from("<H", raw, 28)[0]
    if bpp not in (24, 32):
        raise ValueError(f"unsupported BMP bit depth: {bpp}")
    channels = bpp // 8
    stride = ((width * channels + 3) // 4) * 4
    top_down = height < 0
    abs_h = abs(height)

    grid: list[list[float]] = [[255.0] * cols for _ in range(rows)]
    x_off = (cols - fit_w) // 2
    y_off = (rows - fit_h) // 2
    for y in range(fit_h):
        src_row = y if top_down else (abs_h - 1 - y)
        row_start = data_offset + src_row * stride
        for x in range(fit_w):
            off = row_start + x * channels
            b, g, r = raw[off], raw[off + 1], raw[off + 2]
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            grid[y_off + y][x_off + x] = lum
    return grid


def render_ascii_svg(src_path: str = SRC, out_path: str = OUT, static: bool = False) -> str:
    """Build and write the animated terminal ASCII portrait SVG."""
    grid = sample_grayscale_grid(src_path, COLS, ROWS)
    rows_txt = []
    for y in range(ROWS):
        chars = []
        for x in range(COLS):
            lum = pow(max(0.0, min(1.0, grid[y][x] / 255.0)), GAMMA)
            if lum >= WHITE_FLOOR:
                chars.append(" ")
                continue
            idx = int((1.0 - lum) * (len(RAMP) - 1) + 0.5)
            idx = max(0, min(len(RAMP) - 1, idx))
            chars.append(RAMP[idx])
        rows_txt.append("".join(chars))

    art_top = TITLEBAR_H + PAD * 0.35
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W}" height="{CANVAS_H}" '
        f'viewBox="0 0 {CANVAS_W} {CANVAS_H}" font-family="ui-monospace, SFMono-Regular, '
        f'Menlo, Consolas, monospace">',
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{BG2}"/><stop offset="1" stop-color="{BG}"/>'
        f'</linearGradient></defs>',
        f'<rect width="{CANVAS_W}" height="{CANVAS_H}" rx="12" fill="url(#bg)"/>',
        f'<rect x="0.5" y="0.5" width="{CANVAS_W-1}" height="{CANVAS_H-1}" rx="12" '
        f'fill="none" stroke="{FRAME}" stroke-width="1"/>',
        f'<line x1="0" y1="{TITLEBAR_H}" x2="{CANVAS_W}" y2="{TITLEBAR_H}" stroke="{FRAME}"/>',
    ]
    for i, dotcol in enumerate(["#ff5f56", "#ffbd2e", "#27c93f"]):
        parts.append(f'<circle cx="{PAD + i*16}" cy="{TITLEBAR_H/2}" r="5" fill="{dotcol}"/>')
    parts.append(
        f'<text x="{CANVAS_W/2}" y="{TITLEBAR_H/2 + 4}" fill="{TITLE_TEXT}" font-size="12" '
        f'text-anchor="middle">vivek@github: ~$ ./portrait.sh</text>'
    )

    font_size = CELL_H * 0.86
    for ry, line in enumerate(rows_txt):
        y = art_top + ry * CELL_H + CELL_H * 0.74
        row_y = art_top + ry * CELL_H
        delay = ry * STAGGER
        safe = html.escape(line)
        text = (
            f'<text xml:space="preserve" x="{PAD}" y="{y:.1f}" fill="{INK}" '
            f'font-size="{font_size:.1f}" textLength="{ART_W}" lengthAdjust="spacing">{safe}</text>'
        )
        if static:
            parts.append(text)
            continue

        parts.append(
            f'<clipPath id="r{ry}"><rect x="{PAD}" y="{row_y:.1f}" height="{CELL_H}" width="0">'
            f'<animate attributeName="width" from="0" to="{ART_W}" begin="{delay:.3f}s" '
            f'dur="{ROW_DUR:.2f}s" fill="freeze"/></rect></clipPath>'
        )
        parts.append(f'<g clip-path="url(#r{ry})">{text}</g>')
        parts.append(
            f'<rect y="{row_y+1:.1f}" width="{CELL_W}" height="{CELL_H-2}" fill="{CURSOR}" opacity="0">'
            f'<animate attributeName="x" from="{PAD}" to="{PAD+ART_W}" begin="{delay:.3f}s" '
            f'dur="{ROW_DUR:.2f}s" fill="freeze"/>'
            f'<set attributeName="opacity" to="0.85" begin="{delay:.3f}s"/>'
            f'<set attributeName="opacity" to="0" begin="{delay+ROW_DUR:.3f}s"/></rect>'
        )

    status_line_y = TITLEBAR_H + ART_H + PAD * 0.35
    status_y = status_line_y + 19
    status_prefix = "vivek@github:~$ whoami "
    status_name = "Vivek Bharadwaj"
    parts.append(f'<line x1="0" y1="{status_line_y:.1f}" x2="{CANVAS_W}" y2="{status_line_y:.1f}" stroke="{FRAME}"/>')
    parts.append(
        f'<text x="{PAD}" y="{status_y:.1f}" fill="{TITLE_TEXT}" font-size="13">'
        f'{status_prefix}<tspan fill="{INK}">{status_name}</tspan></text>'
    )
    status_chars = len(status_prefix + status_name + " ")
    parts.append(
        f'<rect x="{PAD + status_chars * 13 * 0.6:.1f}" y="{status_y-12:.1f}" width="8" height="14" fill="{INK}">'
        f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;0.5;0.51;1" '
        f'dur="1s" repeatCount="indefinite"/></rect>'
    )
    parts.append("</svg>")

    svg = "".join(parts)
    with open(out_path, "w") as f:
        f.write(svg)
    return svg


if __name__ == "__main__":
    svg = render_ascii_svg(SRC, OUT, static=bool(os.environ.get("STATIC")))
    print("wrote", OUT, len(svg), "bytes;", CANVAS_W, "x", CANVAS_H)
