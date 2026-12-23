"""Pictures drawn for the window: the coloured header with the step icons, and the small icons on the buttons.

Pure Pillow, so it can be checked without a window. Text is not drawn here: Pillow cannot join Arabic letters, so the window does that."""
import os
from functools import lru_cache

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

# Windows 11 has Segoe Fluent Icons, Windows 10 Segoe MDL2; the codes are the same.
ICON_FONT = next((p for p in (r"C:\Windows\Fonts\SegoeIcons.ttf", r"C:\Windows\Fonts\segmdl2.ttf") if os.path.exists(p)), None)
STEPS = {  # name: icon, colour, distance from the middle
    "cable": (0xE839, (80, 140, 255), -405), "vpn": (0xE72E, (150, 100, 255), -275), "sharing": (0xE8EE, (0, 190, 210), -145),
    "tv": (0xE7F4, (240, 90, 180), 145), "apply": (0xE73E, (46, 190, 120), 275)}
WITHOUT_VPN = {"tv": -145, "apply": 145}
DESIGN_HEIGHT = 168  # every size below is for a header this tall
BASE, BLOBS = (236, 240, 252), ((0.12, (196, 176, 255)), (0.86, (160, 214, 255)))
GOLD = (255, 196, 40)


def steps(vpn):
    return {name: (icon, colour, x if vpn else WITHOUT_VPN[name]) for name, (icon, colour, x) in STEPS.items() if vpn or name in WITHOUT_VPN}


def step_x(width, k, offset, right_to_left):
    """In a narrow window the icons move closer together, so they never reach the title or the buttons."""
    offset *= min(k, max(0.0, width / 2 - 220 * k) / 436)
    return width / 2 + (-offset if right_to_left else offset)


def icon(code, colour="#FFFFFF"):
    if not ICON_FONT:
        return None
    picture = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    ImageDraw.Draw(picture).text((36, 36), chr(code), font=ImageFont.truetype(ICON_FONT, 62), fill=colour, anchor="mm")
    return picture


def _glyph(image, xy, code, size, colour=(255, 255, 255, 255)):
    if ICON_FONT:
        ImageDraw.Draw(image).text(xy, chr(code), font=ImageFont.truetype(ICON_FONT, max(6, size)), fill=colour, anchor="mm")


@lru_cache(maxsize=4)
def _background(width, height, window):
    w, h = max(1, width // 4), max(1, height // 4)  # soft colour has no detail, so it is drawn small and enlarged
    picture, radius = Image.new("RGB", (w, h), BASE), max(4, int(h * 1.5))
    for position, colour in BLOBS:
        x, mask = int(w * position), Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).ellipse((x - radius, -radius, x + radius, radius), fill=190)
        picture.paste(colour, (0, 0), mask.filter(ImageFilter.GaussianBlur(radius // 2)))
    picture = picture.resize((width, height), Image.BICUBIC)
    fade, start = Image.new("L", (width, height), 0), int(height * 0.6)  # no edge under the header
    pen = ImageDraw.Draw(fade)
    for y in range(start, height):
        pen.line((0, y, width, y), fill=int(255 * (y - start) / max(1, height - 1 - start)))
    picture.paste(ImageColor.getrgb(window), (0, 0, width, height), fade)
    return picture.convert("RGBA")


@lru_cache(maxsize=64)
def _tile(size, code, colour, state):
    """A glass-like square with its icon; state True adds a green mark, False a red one."""
    pad = max(8, size // 3)
    side, inset = size + 2 * pad, max(3, size // 10)
    tile = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    box = (pad, pad, pad + size - 1, pad + size - 1)
    ImageDraw.Draw(tile).rounded_rectangle((box[0], box[1] + size // 8, box[2], box[3] + size // 8), size // 4, fill=colour + (90,))
    tile = tile.filter(ImageFilter.GaussianBlur(max(2, size // 6)))

    def layer(draw):
        sheet = Image.new("RGBA", tile.size, (0, 0, 0, 0))
        draw(sheet)
        tile.alpha_composite(sheet)
    layer(lambda s: ImageDraw.Draw(s).rounded_rectangle(box, size // 4, fill=(255, 255, 255, 150), outline=(255, 255, 255, 230), width=2))
    layer(lambda s: ImageDraw.Draw(s).rounded_rectangle((box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset), size // 5, fill=colour + (175,)))
    layer(lambda s: _glyph(s, (side / 2, side / 2), code, int(size * 0.46)))
    if state is not None:
        dot = max(10, int(size * 0.42))
        x, y = pad + size - int(dot * 0.7), pad - int(dot * 0.3)
        layer(lambda s: ImageDraw.Draw(s).ellipse((x, y, x + dot, y + dot), fill=(30, 170, 95, 255) if state else (205, 35, 75, 255)))
        layer(lambda s: _glyph(s, (x + dot / 2, y + dot / 2), 0xE73E if state else 0xE711, int(dot * 0.55)))
    return tile


@lru_cache(maxsize=4)
def _medallion(size):
    """A round badge with a gold ring: a TV with the globe on its screen."""
    big = size * 4  # drawn large and made smaller, for smooth edges
    pad, ring = big // 3, max(12, big // 24)
    side = big + 2 * pad
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    ImageDraw.Draw(out).ellipse((pad - ring * 2, pad - ring * 2, side - pad + ring * 2, side - pad + ring * 2), fill=GOLD + (150,))
    out = out.filter(ImageFilter.GaussianBlur(ring * 2))
    shade, mask = Image.linear_gradient("L").resize((big, big)), Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    out.paste(Image.composite(Image.new("RGB", (big, big), (92, 60, 190)), Image.new("RGB", (big, big), (52, 104, 226)), shade), (pad, pad), mask)
    pen, middle, white = ImageDraw.Draw(out), side / 2, (255, 255, 255, 255)
    w, h, line = big * 0.36, big * 0.24, max(4, big // 32)
    top = middle - big * 0.05
    pen.rounded_rectangle((middle - w, top - h, middle + w, top + h), big // 22, outline=white, width=line)
    pen.line((middle, top + h, middle, top + h + big * 0.07), fill=white, width=line)
    pen.line((middle - w * 0.45, top + h + big * 0.07, middle + w * 0.45, top + h + big * 0.07), fill=white, width=line)
    r = h * 0.66
    for rx in (r, r * 0.45):
        pen.ellipse((middle - rx, top - r, middle + rx, top + r), outline=(255, 214, 110, 255), width=max(3, line // 2))
    pen.line((middle - r, top, middle + r, top), fill=(255, 214, 110, 255), width=max(3, line // 2))
    pen.ellipse((pad - ring, pad - ring, side - pad + ring, side - pad + ring), outline=GOLD + (255,), width=ring)
    return out.resize((side // 4, side // 4), Image.LANCZOS)


def _place(picture, tile, x, y):
    sheet = Image.new("RGBA", picture.size, (0, 0, 0, 0))
    sheet.paste(tile, (int(x - tile.width / 2), int(y - tile.height / 2)))
    picture.alpha_composite(sheet)


def hero(width, height, window, states, right_to_left, vpn):
    k, picture = height / DESIGN_HEIGHT, _background(width, height, window).copy()
    _place(picture, _medallion(max(16, int(112 * k))), width / 2, 68 * k)
    for name, (code, colour, offset) in steps(vpn).items():
        _place(picture, _tile(max(16, int(62 * k)), code, colour, states.get(name)), step_x(width, k, offset, right_to_left), 100 * k)
    return picture.convert("RGB")
