"""Genera los iconos PNG de la PWA a partir de un diseÃ±o vectorial simple.

Uso:  py generate_icons.py
Requiere Pillow (incluido en requirements.txt).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE = Path(__file__).resolve().parent
OUT = BASE / "frontend" / "static" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

FONT = r"C:\Windows\Fonts\seguisym.ttf"
KNIGHT = "\u265e"


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient(size, top, bottom):
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        color = lerp(top, bottom, y / max(1, size - 1))
        for x in range(size):
            px[x, y] = color
    return img


def rounded_mask(size, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    pad = int(size * 0.16) if maskable else 0
    radius = 0 if maskable else int(size * 0.235)

    base = gradient(size, (24, 39, 67), (7, 12, 24)).convert("RGB")

    # Tablero sutil
    board = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(board)
    cell = size / 8
    for row in range(8):
        for col in range(8):
            if (row + col) % 2 == 0:
                bd.rectangle(
                    (col * cell, row * cell, (col + 1) * cell, (row + 1) * cell),
                    fill=(255, 255, 255, 8),
                )
    base = Image.alpha_composite(base.convert("RGBA"), board)

    # Halo detrÃ¡s del caballo
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    r = size * 0.34
    cy = size * 0.53
    gd.ellipse((size / 2 - r, cy - r, size / 2 + r, cy + r), fill=(240, 179, 74, 40))
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.05))
    base = Image.alpha_composite(base, glow)

    # Caballo
    glyph = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    font = ImageFont.truetype(FONT, int(size * 0.62) if not maskable else int(size * 0.50))
    gdraw = ImageDraw.Draw(glyph)
    box = gdraw.textbbox((0, 0), KNIGHT, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    x = (size - tw) / 2 - box[0]
    y = (size - th) / 2 - box[1] - size * 0.015

    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((x, y + size * 0.025), KNIGHT, font=font, fill=(0, 0, 0, 160))
    shadow = shadow.filter(ImageFilter.GaussianBlur(size * 0.018))
    base = Image.alpha_composite(base, shadow)

    gdraw.text((x, y), KNIGHT, font=font, fill=(248, 197, 104, 255))
    # Brillo superior del glifo
    highlight = glyph.copy()
    hmask = highlight.split()[3].point(lambda a: int(a * 0.35))
    highlight.putalpha(hmask)
    base = Image.alpha_composite(base, highlight)
    base = Image.alpha_composite(base, glyph)

    if maskable:
        return base

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(base, (0, 0))
    out.putalpha(rounded_mask(size, radius))
    return out


def main():
    sizes = {
        "icon-192.png": (192, False),
        "icon-512.png": (512, False),
        "icon-maskable-512.png": (512, True),
        "apple-touch-icon.png": (180, False),
        "favicon-32.png": (32, False),
    }
    for name, (size, maskable) in sizes.items():
        icon = draw_icon(size, maskable)
        icon.save(OUT / name, "PNG", optimize=True)
        print(f"âœ“ {name} ({size}x{size})")

    # Icono fuente para el navegador / documentaciÃ³n
    (OUT / "icon.svg").write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#182743"/><stop offset="1" stop-color="#070c18"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="120" fill="url(#bg)"/>
  <text x="256" y="400" font-size="330" text-anchor="middle" fill="#f8c568"
        font-family="Segoe UI Symbol, serif">\u265e</text>
</svg>
""",
        encoding="utf-8",
    )
    print("âœ“ icon.svg")


if __name__ == "__main__":
    main()

