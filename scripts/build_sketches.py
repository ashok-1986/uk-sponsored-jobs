# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow"]
# ///
"""Turns the sketch masters into the served images. Run: uv run scripts/build_sketches.py

For each master in static/images/sketches/src: white paper, grey ink, one yellow (#ffc83c), trimmed and
padded to a square, then WebP at 480 and 960 px inside the size limits.
"""

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "static" / "images" / "sketches"
YELLOW = np.array([255, 200, 60], dtype=np.float32)
SIZES = {480: 25_000, 960: 60_000}  # width: most bytes
PAPER = 0.93  # anything this close to the local paper tone becomes white
MARGIN = 0.04


def paper_level(value):
    """The paper brightness around each pixel, so shading towards the corners is removed too."""
    small = Image.fromarray(value).resize((value.shape[1] // 8, value.shape[0] // 8), Image.BILINEAR)
    small = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(8))
    level = np.asarray(small.resize((value.shape[1], value.shape[0]), Image.BILINEAR), dtype=np.float32)
    return np.maximum(level, 1)


def clean(image):
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    hsv = np.asarray(image.convert("HSV"), dtype=np.float32)
    hue, saturation, value = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2]
    luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    grey = np.clip(luma / paper_level(luma.astype(np.uint8)) / PAPER, 0, 1)
    out = np.repeat(grey[..., None] * 255, 3, axis=2)

    # Marker pixels only: the hue band leaves brown wood and warm paper alone.
    weight = np.clip((saturation - 0.2) / 0.2, 0, 1) * ((hue > 47) & (hue < 85) & (value > 90))
    shade = np.clip(value / paper_level(value.astype(np.uint8)) / PAPER, 0, 1)
    out += weight[..., None] * (shade[..., None] * YELLOW - out)
    return Image.fromarray(out.round().astype(np.uint8))


def square(image):
    ink = image.convert("L").point(lambda v: 255 if v < 235 else 0)
    # Specks of paper grain must not stretch the box.
    box = ink.filter(ImageFilter.MinFilter(3)).getbbox()
    image = image.crop(box)
    side = round(max(image.size) * (1 + 2 * MARGIN))
    canvas = Image.new("RGB", (side, side), "white")
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


def webp(image, limit):
    for quality in range(82, 9, -4):
        buffer = io.BytesIO()
        image.save(buffer, "WEBP", quality=quality, method=6)
        if buffer.tell() <= limit:
            return buffer.getvalue(), quality
    raise SystemExit(f"cannot get under {limit} bytes")


def main():
    for master in sorted((OUT / "src").glob("*.[jp][pn]g")):
        image = square(clean(Image.open(master)))
        for width, limit in SIZES.items():
            data, quality = webp(image.resize((width, width), Image.LANCZOS), limit)
            (OUT / f"{master.stem}-{width}.webp").write_bytes(data)
            print(f"{master.stem}-{width}: {len(data):,} bytes, quality {quality}")


if __name__ == "__main__":
    main()
