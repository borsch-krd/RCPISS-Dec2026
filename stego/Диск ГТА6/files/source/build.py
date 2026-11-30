"""Register the handheld-light exposure with the ambient photo and print the code."""

from pathlib import Path

from PIL import Image

from imprint import imprint_pair


HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parent / "public"
FRAME = (736, 736)
OFF_CROP = (3, 4, 731, 732)
ON_CROP = (7, 1, 735, 729)


def read_plate(name: str) -> Image.Image:
    with Image.open(HERE / name) as source:
        return source.convert("RGB").resize(FRAME, Image.Resampling.LANCZOS)


def registered_exposure(ambient: Image.Image, handheld: Image.Image) -> Image.Image:
    # Both exposures use the same unlit PS4 corner for alignment. Keep the
    # entire hand and its shadows from the photograph with the light switched on.
    ramp = Image.new("L", (1, FRAME[1]))
    for y in range(FRAME[1]):
        t = min(1.0, max(0.0, (y - 195) / 64))
        ramp.putpixel((0, y), round(255 * t*t*(3 - 2*t)))
    return Image.composite(handheld, ambient, ramp.resize(FRAME, Image.Resampling.NEAREST))


def build() -> None:
    ambient = read_plate("dusk-plate.png")
    lit = registered_exposure(ambient, read_plate("handheld-plate.png"))
    ambient, lit = imprint_pair(ambient, lit)
    PUBLIC.mkdir(exist_ok=True)
    ambient.crop(OFF_CROP).save(PUBLIC / "IMG_2314.png", optimize=True)
    lit.crop(ON_CROP).save(PUBLIC / "IMG_2315.png", optimize=True)


if __name__ == "__main__":
    build()
