"""Generate a crisp multi-size Windows .ico icon for MediaDrop."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ASSETS_DIR = Path(__file__).resolve().parent


def create_icon() -> Path:
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Warm amber orange rounded square (#D97706)
    draw.rounded_rectangle((12, 12, size - 12, size - 12), radius=54, fill=(217, 119, 6, 255))

    # Clean white downward drop / arrow icon
    # Stem
    draw.rounded_rectangle((108, 58, 148, 148), radius=14, fill=(255, 255, 255, 255))
    # Arrow head
    draw.polygon([(74, 130), (182, 130), (128, 188)], fill=(255, 255, 255, 255))
    # Base tray line
    draw.rounded_rectangle((68, 198, 188, 214), radius=8, fill=(255, 255, 255, 235))

    # Small emerald accent dot in top-right corner
    draw.ellipse((188, 44, 214, 70), fill=(34, 197, 94, 255))

    out_ico = ASSETS_DIR / "mediadrop.ico"
    img.save(out_ico, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    return out_ico


if __name__ == "__main__":
    p = create_icon()
    print(f"Created icon: {p}")
