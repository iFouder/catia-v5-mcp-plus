"""BMP -> PNG and contact-sheet helpers."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFont


def convert_bmp_to_png(bmp: Path, png: Path) -> Path:
    """Losslessly convert a CATIA BMP capture to PNG, compositing alpha on white."""
    with Image.open(bmp) as source:
        image = source.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        flattened = Image.alpha_composite(background, image).convert("RGB")
        png.parent.mkdir(parents=True, exist_ok=True)
        flattened.save(png, format="PNG", optimize=True)
    return png


def nonwhite_bbox(path: Path, threshold: int = 16) -> tuple[int, int, int, int] | None:
    """Bounding box of pixels differing from near-white; None for a blank image."""
    with Image.open(path) as source:
        image = source.convert("RGB")
        if image.width <= 0 or image.height <= 0:
            return None
        background = Image.new("RGB", image.size, (255, 255, 255))
        diff = ImageChops.difference(image, background)
        # Use the largest channel, not luminance (a pure red edge would otherwise
        # look dark in greyscale).
        max_channel = ImageChops.lighter(
            ImageChops.lighter(diff.getchannel(0), diff.getchannel(1)),
            diff.getchannel(2),
        )
        mask = max_channel.point(lambda value: 255 if value > threshold else 0)
        return mask.getbbox()


def _font(size: int) -> ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def make_contact_sheet(
    items: Sequence[dict[str, Any]],
    out_path: Path,
    title: str,
    *,
    columns: int = 2,
    thumb_width: int = 900,
    thumb_height: int = 560,
    header_height: int = 96,
    footer_height: int = 54,
) -> Path:
    """Compose a labeled 2x4 contact sheet on a white background."""
    if not items:
        raise ValueError("contact sheet needs at least one item")

    label_font = _font(28)
    small_font = _font(20)
    header_font = _font(38)
    footer_font = _font(20)

    cell_w = thumb_width + 40
    cell_h = thumb_height + 112
    rows = (len(items) + columns - 1) // columns
    width = max(cell_w, 900) * columns
    height = header_height + rows * cell_h + footer_height

    sheet = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)

    draw.text((24, 18), title[:180], font=header_font, fill=(20, 20, 20))
    draw.text(
        (24, 18 + header_height - 58),
        "CATIA 7 views  ·  white background  ·  orthographic  ·  PNG",
        font=small_font,
        fill=(80, 80, 80),
    )

    for index, item in enumerate(items):
        row, col = divmod(index, columns)
        x0 = 20 + col * (cell_w + 10)
        y0 = header_height + 10 + row * (cell_h + 10)
        # Image cell
        image_path = Path(item["path"])
        with Image.open(image_path) as source:
            image = source.convert("RGB")
            image.thumbnail((thumb_width, thumb_height), Image.Resampling.LANCZOS)
        cell = Image.new("RGB", (thumb_width, thumb_height), (248, 248, 248))
        offset = ((thumb_width - image.width) // 2, (thumb_height - image.height) // 2)
        cell.paste(image, offset)
        sheet.paste(cell, (x0 + 20, y0 + 30))
        draw.rectangle([x0 + 20, y0 + 30, x0 + 20 + thumb_width, y0 + 30 + thumb_height], outline=(210, 210, 210))

        label = item.get("label", item.get("key", ""))
        draw.text((x0 + 20, y0 + 30 + thumb_height + 10), label, font=label_font, fill=(20, 20, 20))
        draw.text(
            (x0 + 20, y0 + 30 + thumb_height + 48),
            item.get("filename", ""),
            font=small_font,
            fill=(90, 90, 90),
        )

    # Footer / summary cell when there is a spare slot.
    spare = columns * rows - len(items)
    if spare:
        row, col = divmod(len(items), columns)
        x0 = 20 + col * (cell_w + 10)
        y0 = header_height + 10 + row * (cell_h + 10)
        draw.text(
            (x0 + 20, y0 + 80),
            f"{len(items)} views\nWhite background\nOrthographic projection\nPNG / lossless",
            font=label_font,
            fill=(50, 50, 50),
        )

    footer_y = height - footer_height + 12
    draw.text(
        (24, footer_y),
        f"Generated {__import__('datetime').datetime.now().isoformat(timespec='seconds')}",
        font=footer_font,
        fill=(100, 100, 100),
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    return out_path


__all__ = ["convert_bmp_to_png", "make_contact_sheet", "nonwhite_bbox"]
