"""Render the README banner with Pillow and a local sans-serif font."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (1120, 280)
GRAPH = (
    ((780, 201), (827, 156), (887, 179), (952, 118), (990, 130), (1061, 62)),
    ((827, 156), (873, 91), (952, 118), (1030, 196), (1090, 159)),
    ((887, 179), (942, 223), (1030, 196), (1061, 62)),
)


def frame(phase, regular, bold):
    page = Image.new("RGB", SIZE, "#152742")
    draw = ImageDraw.Draw(page)
    for x in range(720, SIZE[0], 21):
        draw.line((x, 0, x, SIZE[1]), fill="#1c3251")
    for y in range(0, SIZE[1], 21):
        draw.line((720, y, SIZE[0], y), fill="#1c3251")
    draw.line((0, 0, 0, SIZE[1]), fill="#e0b361", width=7)
    draw.rounded_rectangle((46, 41, 93, 87), 10, fill="#253d61", outline="#516782")
    draw.line(
        [(69, 50), (82, 56), (80, 72), (69, 79), (58, 72), (56, 56), (69, 50)],
        fill="#edc77d",
        width=2,
        joint="curve",
    )
    draw.line([(63, 64), (68, 69), (76, 59)], fill="#edc77d", width=2)
    draw.text((46, 100), "FinShield AI", font=ImageFont.truetype(bold, 54), fill="#f5f8ff")
    draw.text(
        (48, 174),
        "Financial Risk Intelligence",
        font=ImageFont.truetype(regular, 27),
        fill="#d2deef",
    )
    draw.text(
        (49, 224),
        "FRAUD  /  CYBER  /  COMPLIANCE  /  REGULATION",
        font=ImageFont.truetype(bold, 14),
        fill="#e6c27d",
    )
    for path in GRAPH:
        draw.line(path, fill="#42689b", width=2)
        for x, y in path:
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill="#6d99d3")
    for row, path in enumerate(GRAPH):
        progress = ((phase + row * 0.29) % 1) * (len(path) - 1)
        first = int(progress)
        fraction = progress - first
        x, y = (
            round(a + (b - a) * fraction) for a, b in zip(path[first], path[first + 1], strict=True)
        )
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), outline="#bd9657", width=1)
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill="#ffdc9b")
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regular", required=True)
    parser.add_argument("--bold", required=True)
    args = parser.parse_args()
    destination = Path("docs/assets")
    destination.mkdir(parents=True, exist_ok=True)
    frames = [frame(i / 27, args.regular, args.bold) for i in range(27)]
    frames[0].save(destination / "hero.png", optimize=True)
    frames[0].save(
        destination / "hero.gif",
        save_all=True,
        append_images=frames[1:],
        optimize=True,
        loop=0,
        duration=110,
    )


if __name__ == "__main__":
    main()
