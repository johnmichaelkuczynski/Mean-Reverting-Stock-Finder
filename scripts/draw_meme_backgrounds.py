"""Draws the two Meme Maker backgrounds that are original artwork (dedicated CC0)."""
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parents[1] / "components" / "meme_maker" / "backgrounds"
FONT = str(OUT.parent / "Anton-Regular.ttf")


def heatmap():
    """A squarified-looking market map with invented tickers, all deep in the red."""
    rng = random.Random(29)
    image = Image.new("RGB", (1280, 854), (20, 8, 10))
    draw = ImageDraw.Draw(image)
    reds = [(96, 14, 20), (128, 18, 26), (163, 24, 32), (196, 30, 40), (224, 45, 52)]
    names = iter(rng.sample(
        [a + b + c for a in "BCDFGKLMNPRSTVZ" for b in "AEIOU" for c in "BDKLMNRSTXZ"], 400))

    def split(x, y, w, h, depth):
        if depth == 0 or (w * h < 16000 and rng.random() < 0.75) or min(w, h) < 70:
            level = rng.randrange(5)
            draw.rectangle([x + 1, y + 1, x + w - 2, y + h - 2], fill=reds[level])
            size = int(min(w / 3.4, h / 3.2, 72))
            if size >= 13:
                big = ImageFont.truetype(FONT, size)
                small = ImageFont.truetype(FONT, max(11, int(size * 0.6)))
                drop = 1.2 + level * 2.1 + rng.random() * 2
                draw.text((x + w / 2, y + h / 2 - size * 0.3), next(names), font=big,
                          fill="white", anchor="mm")
                draw.text((x + w / 2, y + h / 2 + size * 0.6), f"-{drop:.2f}%", font=small,
                          fill="white", anchor="mm")
            return
        ratio = rng.uniform(0.34, 0.66)
        if w > h:
            cut = int(w * ratio)
            split(x, y, cut, h, depth - 1)
            split(x + cut, y, w - cut, h, depth - 1)
        else:
            cut = int(h * ratio)
            split(x, y, w, cut, depth - 1)
            split(x, y + cut, w, h - cut, depth - 1)

    split(0, 0, 1280, 854, 7)
    image.save(OUT / "red-market-heatmap.jpg", quality=90)


def podium():
    """An empty lectern with two microphones in front of a blue curtain."""
    image = Image.new("RGB", (1280, 854), (16, 34, 84))
    draw = ImageDraw.Draw(image)
    for x in range(1280):
        fold = abs(((x % 110) / 110) - 0.5) * 2
        draw.line([(x, 0), (x, 720)], fill=(int(12 + 16 * fold), int(28 + 30 * fold), int(72 + 62 * fold)))
    light = Image.new("L", image.size, 0)
    ImageDraw.Draw(light).ellipse([290, -140, 990, 640], fill=70)
    image = Image.composite(Image.new("RGB", image.size, (150, 180, 240)), image,
                            light.filter(ImageFilter.GaussianBlur(120)))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 720, 1280, 854], fill=(54, 40, 34))
    draw.polygon([(470, 560), (810, 560), (760, 815), (520, 815)], fill=(112, 66, 34))
    draw.polygon([(505, 585), (775, 585), (742, 790), (538, 790)], fill=(135, 82, 43))
    draw.rectangle([440, 525, 840, 565], fill=(82, 47, 26))
    draw.rectangle([495, 805, 785, 835], fill=(70, 40, 22))
    for start, end in (((590, 525), (615, 440)), ((690, 525), (665, 440))):
        draw.line([start, end], fill=(20, 20, 22), width=7)
        draw.ellipse([end[0] - 14, end[1] - 24, end[0] + 14, end[1] + 10], fill=(28, 28, 30))
    draw.ellipse([605, 645, 675, 715], outline=(214, 178, 92), width=7)
    image.save(OUT / "podium.jpg", quality=90)


if __name__ == "__main__":
    heatmap()
    podium()
