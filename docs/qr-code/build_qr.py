"""Draws the QR code of the links page: frontend/public/links/qr-wmarket.svg and .png (and logo.webp, the small logo of the page).

Run once; only needed again to change the look. The code only holds URL: do NOT change it, it is printed on the packaging.
    pip install segno pillow
    python docs/qr-code/build_qr.py
"""
from pathlib import Path

import segno
from PIL import Image, ImageDraw

URL = "https://www.wmarket.tn/links?qr"  # « ?qr » tells a scan from a direct visit in the statistics
INK, PAPER = "#12100d", "#fbf6ec"  # contrast above 17:1
QUIET = 4  # modules of margin asked by the standard
OUT = Path(__file__).parents[2] / "frontend" / "public"
# The W of the logo, traced on logo-512.png
W = [[(77, 118), (137.3, 118), (170, 169.6), (200.8, 118), (260, 118), (170.4, 267)],
     [(285.1, 118), (347.9, 118), (213.3, 341.2), (181.4, 290.5)],
     [(373.1, 118), (433.8, 118), (298.2, 340.7), (268.5, 292)]]
W_BOX = (77, 118, 433.8, 341.2)

matrix = [list(row) for row in segno.make(URL, error="h", micro=False, boost_error=False).matrix]
n = len(matrix)
size = n + 2 * QUIET
mid, plate, disc = size / 2, 4.5, 3.9  # centre, half side of the clear square, radius of the logo (in modules)
# Level H repairs 30 % of the code; the clear square hides 9 x 9 modules, 7 %
dark = [(x + QUIET, y + QUIET) for y, row in enumerate(matrix) for x, v in enumerate(row)
        if v and not (abs(x + QUIET + .5 - mid) < plate and abs(y + QUIET + .5 - mid) < plate)]
k = disc * 1.36 / (W_BOX[2] - W_BOX[0])
mark = [[(mid + (x - (W_BOX[0] + W_BOX[2]) / 2) * k, mid + (y - (W_BOX[1] + W_BOX[3]) / 2) * k + disc * .08) for x, y in p] for p in W]


def runs():
    """Neighbouring modules of a row as one rectangle: no hairline between them in print."""
    todo = set(dark)
    for x, y in dark:
        if (x - 1, y) not in todo:
            w = 1
            while (x + w, y) in todo:
                w += 1
            yield x, y, w


def svg() -> str:
    code = "".join(f"M{x} {y}h{w}v1h-{w}z" for x, y, w in runs())
    logo = "".join("M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in p) + "z" for p in mark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="100mm" height="100mm"><title>{URL}</title>'
            f'<path fill="{PAPER}" d="M0 0h{size}v{size}H0z"/><path fill="{INK}" shape-rendering="crispEdges" d="{code}"/>'
            f'<circle cx="{mid:g}" cy="{mid:g}" r="{disc}" fill="{INK}"/><path fill="{PAPER}" d="{logo}"/></svg>\n')


def png(scale: int = 72) -> Image.Image:
    im = Image.new("RGB", (size * scale, size * scale), PAPER)
    draw = ImageDraw.Draw(im)
    for x, y, w in runs():
        draw.rectangle((x * scale, y * scale, (x + w) * scale - 1, (y + 1) * scale - 1), fill=INK)
    # The logo is drawn four times larger, then reduced: smooth edges
    a, side = int((mid - plate) * scale), int(2 * plate * scale)
    big = Image.new("RGB", (side * 4, side * 4), PAPER)
    d = ImageDraw.Draw(big)
    at = lambda v: (v * scale - a) * 4  # noqa: E731
    d.ellipse([at(mid - disc), at(mid - disc), at(mid + disc), at(mid + disc)], fill=INK)
    for p in mark:
        d.polygon([(at(x), at(y)) for x, y in p], fill=PAPER)
    im.paste(big.resize((side, side), Image.LANCZOS), (a, a))
    return im


if __name__ == "__main__":
    folder = OUT / "links"
    folder.mkdir(exist_ok=True)
    (folder / "qr-wmarket.svg").write_text(svg(), encoding="utf-8", newline="\n")
    image = png()
    # 20 cm wide at 300 dpi or more; few colours: a light file
    image.quantize(32).save(folder / "qr-wmarket.png", optimize=True, dpi=(300, 300))
    Image.open(OUT / "logo.png").convert("RGBA").resize((256, 256), Image.LANCZOS).save(folder / "logo.webp", quality=82, method=6)
    print(URL, f"{n} x {n} modules, PNG {image.width} px")
