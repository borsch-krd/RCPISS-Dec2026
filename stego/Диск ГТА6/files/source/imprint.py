"""Print a voucher in the correlation of two blue-channel grain patterns."""

import hashlib
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from geometry import FIELD

CODE = "BAY7-N4MX-2K6P"
_PRINT_KEY = bytes.fromhex("4f438a890d247d0104f1621fb90b0932ec6e2d2823b57d58")


def _ink_mask(code: str, size: tuple[int, int]) -> Image.Image:
    if not re.fullmatch(r"[A-Z0-9]{4}(?:-[A-Z0-9]{4}){2}", code):
        raise ValueError("Use three groups of four uppercase letters or digits.")
    try:
        face = ImageFont.truetype("DejaVuSansMono-Bold.ttf", 13)
    except OSError:
        face = ImageFont.load_default(size=13)
    # Design on the actual two-pixel horizontal printing grid so narrow stems
    # survive sampling, then give each group its own line on the physical insert.
    ink = Image.new("1", size)
    line_height, line_gap = 16, 4
    top = (size[1] - 3 * line_height - 2 * line_gap) // 2
    for index, group in enumerate(code.split("-")):
        left, upper, right, lower = face.getbbox(group)
        glyphs = Image.new("1", (right - left, lower - upper))
        ImageDraw.Draw(glyphs).text((-left, -upper), group, font=face, fill=1)
        glyphs = glyphs.resize((2 * glyphs.width, line_height), Image.Resampling.NEAREST)
        x = 2 * ((size[0] - glyphs.width) // 4)
        ink.paste(glyphs, (x, top + index * (line_height + line_gap)))
    return ImageOps.mirror(ink)


def imprint_pair(ambient: Image.Image, lit: Image.Image, code: str = CODE) -> tuple[Image.Image, Image.Image]:
    """Keep the real broad illumination and reverse paired grain only in the ink strokes."""
    if any(frame.mode != "RGB" or frame.size != (736, 736) for frame in (ambient, lit)):
        raise ValueError("Expected two registered 736 × 736 RGB photographs.")

    off = ambient.getchannel("B")
    on = lit.getchannel("B")
    blur = ImageFilter.GaussianBlur(12)
    off_smooth = off.filter(blur).load()
    on_smooth = on.filter(blur).load()
    a, b = off.load(), on.load()
    left, top, right, bottom = FIELD
    width, height = right-left, bottom-top
    ink = _ink_mask(code, (width, height)).load()

    # Each horizontal pair gets one independent orientation. Reversing a whole
    # pair preserves both its average colour and its distribution in a single photo.
    pairs_per_row = off.width//2
    signs = hashlib.shake_256(_PRINT_KEY).digest(pairs_per_row * off.height)
    feather = 32
    for y in range(off.height):
        for x in range(left % 2, off.width-1, 2):
            # The noise floor follows the ambient exposure across the whole
            # photograph, so the boundary of the inscription has no noise seam.
            background = off_smooth[x, y]
            amplitude = 5 + min(4, background//17)
            delta = amplitude if signs[y*pairs_per_row+x//2] & 1 else -amplitude
            distance = max(left-x, x+2-right, top-y, y+1-bottom, 0)
            reversed_pair = distance == 0 and ink[x-left+1, y-top]
            lit_delta = -delta if reversed_pair else delta
            weight = max(0.0, 1-distance/feather)
            weight = weight*weight*(3-2*weight)
            light = min(255-2*amplitude, max(9, on_smooth[x, y]-background))
            for pos, orientation in ((x, 1), (x+1, -1)):
                off_centre = min(max(a[pos, y], amplitude), 255-amplitude)
                on_centre = min(max(b[pos, y], amplitude), 255-amplitude)
                if weight:
                    # Smoothly transfer the broad light behind the sleeve. Both
                    # subpixels sample the same light when reading its inscription.
                    headroom = min(off_centre, 255-amplitude-light)
                    on_centre = round(on_centre + weight*(headroom+light-on_centre))
                    off_centre = round(off_centre + weight*(headroom-off_centre))
                a[pos, y] = off_centre + orientation*delta
                b[pos, y] = on_centre + orientation*lit_delta

    return (Image.merge("RGB", (*ambient.split()[:2], off)),
            Image.merge("RGB", (*lit.split()[:2], on)))
