"""A stand-in for PhotoCraft without a window (tests/programs.py): `run <picture> --cmd <name>
--params <json> … --out <picture>`, with the few commands Aether uses, done plainly."""

import json
import sys

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageStat

told = sys.argv[1:]
source, target = told[1], told[told.index("--out") + 1]
names = [told[n + 1] for n, one in enumerate(told) if one == "--cmd"]
params = [json.loads(told[n + 1]) for n, one in enumerate(told) if one == "--params"]
with Image.open(source) as opened:
    mode, clear = opened.mode, opened.getchannel("A") if opened.mode == "RGBA" else None
    image = opened.convert("RGB")
chosen: Image.Image | None = None


def raw(how: dict[str, float]) -> Image.Image:
    out = ImageEnhance.Brightness(image).enhance(2 ** (how.get("exposure", 0) / 2.2))
    out = ImageEnhance.Contrast(out).enhance(1 + how.get("contrast", 0) / 200)
    color = how.get("saturation", 0) / 100 + how.get("vibrance", 0) / 300
    return ImageEnhance.Color(out).enhance(max(0.0, 1 + color))


def levels(how: dict[str, int]) -> Image.Image:
    black, white = how["inBlack"], how["inWhite"]
    return image.point(lambda v: round(max(0, min(1, (v - black) / (white - black))) * 255))


def around() -> tuple[int, ...]:
    """What's beside the chosen place, for filling it."""
    assert chosen is not None
    ring = ImageChops.subtract(chosen.filter(ImageFilter.MaxFilter(9)), chosen)
    return tuple(round(one) for one in ImageStat.Stat(image, ring).mean)


for name, how in zip(names, params, strict=True):
    if name == "select.rect":
        x, y = how["x"], how["y"]
        chosen = Image.new("L", image.size, 0)
        chosen.paste(255, (x, y, x + how["width"], y + how["height"]))
        if how.get("feather"):
            chosen = chosen.filter(ImageFilter.GaussianBlur(how["feather"] / 2))
        continue
    if name == "select.deselect":
        chosen = None
        continue
    if name == "layer.removeBackground":  # What isn't like its corners is in front.
        corner = Image.new("RGB", image.size, image.getpixel((0, 0)))
        away = ImageChops.difference(image, corner).convert("L")
        clear, mode = away.point(lambda v: 255 if v > 40 else 0), "RGBA"
        continue
    if name == "filter.cameraRaw":
        done = raw(how)
    elif name == "image.adjustments.levels":
        done = levels(how)
    elif name == "image.adjustments.blackWhite":
        done = image.convert("L").convert("RGB")
    elif name == "filter.sharpen.unsharpMask":
        done = image.filter(ImageFilter.UnsharpMask(how["radius"], how["amount"], how["threshold"]))
    elif name == "filter.blur.gaussianBlur":
        done = image.filter(ImageFilter.GaussianBlur(how["radius"]))
    elif name == "edit.fill":
        done = Image.new("RGB", image.size, "black" if how["contents"] == "black" else around())
    else:
        sys.exit(f"photocraft-cli: unknown command {name}")
    image = done if chosen is None else Image.composite(done, image, chosen)

if clear is not None:
    image.putalpha(clear)
image.convert(mode if target.endswith(".tif") else "RGBA").save(target)
