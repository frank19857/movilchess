"""Genera iconos y splash de la app Android a partir del diseño de MovilChess."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from generate_icons import FONT, KNIGHT, draw_icon, gradient  # noqa: E402

RES = HERE / "android" / "app" / "src" / "main" / "res"
ASSETS = HERE / "assets"
DENSITIES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}


def circle_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    return mask


def foreground(size: int) -> Image.Image:
    """Caballo dorado con transparencia para el icono adaptativo."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    font = ImageFont.truetype(FONT, int(size * 0.52))
    draw = ImageDraw.Draw(image)
    box = draw.textbbox((0, 0), KNIGHT, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    x = (size - tw) / 2 - box[0]
    y = (size - th) / 2 - box[1] - size * 0.01
    draw.text((x, y), KNIGHT, font=font, fill=(248, 197, 104, 255))
    return image


def splash(size: int = 2732) -> Image.Image:
    base = gradient(size, (11, 19, 34), (7, 12, 22)).convert("RGBA")
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    radius = size * 0.20
    ImageDraw.Draw(glow).ellipse(
        (size / 2 - radius, size / 2 - radius, size / 2 + radius, size / 2 + radius),
        fill=(242, 189, 92, 26),
    )
    base = Image.alpha_composite(base, glow.filter(ImageFilter.GaussianBlur(size * 0.03)))
    icon = draw_icon(int(size * 0.34))
    base.alpha_composite(icon, ((size - icon.width) // 2, (size - icon.height) // 2))
    return base


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    draw_icon(1024).save(ASSETS / "icon-only.png", "PNG", optimize=True)
    splash().save(ASSETS / "splash.png", "PNG", optimize=True)

    for density, size in DENSITIES.items():
        folder = RES / f"mipmap-{density}"
        folder.mkdir(parents=True, exist_ok=True)

        icon = draw_icon(size)
        icon.save(folder / "ic_launcher.png", "PNG", optimize=True)
        icon.save(folder / "ic_launcher_foreground.png", "PNG", optimize=True)

        round_icon = draw_icon(size, maskable=True)
        round_icon.putalpha(circle_mask(size))
        round_icon.save(folder / "ic_launcher_round.png", "PNG", optimize=True)

        base = int(size / 48 * 108)
        foreground(base).save(folder / "ic_launcher_foreground.png", "PNG", optimize=True)

    # Splash del tema: fondo sólido + icono centrado (sin deformar el logo).
    old_splash = RES / "drawable" / "splash.png"
    if old_splash.exists():
        old_splash.unlink()
    (RES / "drawable" / "splash.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<layer-list xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <item android:drawable="@color/splashBackground"/>\n'
        '    <item android:width="156dp" android:height="156dp" android:gravity="center"\n'
        '          android:drawable="@mipmap/ic_launcher"/>\n'
        "</layer-list>\n",
        encoding="utf-8",
    )

    # Colores base del tema y del icono adaptativo.
    (RES / "values" / "ic_launcher_background.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <color name="ic_launcher_background">#0B1322</color>\n'
        "</resources>\n",
        encoding="utf-8",
    )
    (RES / "values" / "colors.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <color name="colorPrimary">#0B1322</color>\n'
        '    <color name="colorPrimaryDark">#070C16</color>\n'
        '    <color name="colorAccent">#F2BD5C</color>\n'
        '    <color name="splashBackground">#070C16</color>\n'
        "</resources>\n",
        encoding="utf-8",
    )

    print("Iconos y splash generados")
    print(ASSETS / "icon-only.png")
    print(ASSETS / "splash.png")


if __name__ == "__main__":
    main()
