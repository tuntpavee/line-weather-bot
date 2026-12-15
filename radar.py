"""Render a rain radar heatmap centred on a location.

Basemap: OpenStreetMap standard tiles (a handful per day, within their usage policy). Radar: RainViewer public API
(free tier serves zoom levels up to 7).
"""
from __future__ import annotations

import io
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFont

UA = {"User-Agent": "family-weather-line-bot/1.0"}
TILE = 512          # radar tile size in px
ZOOM = 7            # RainViewer free tier maximum; ~650 km across the image
SIZE = 1040         # LINE's recommended image width
COLOR_SCHEME = 4    # RainViewer "The Weather Channel"; the code falls back to 2 if refused
# 256px OSM tiles at ZOOM+1 line up pixel-for-pixel with 512px radar tiles at ZOOM.
BASEMAP = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def _px(lat: float, lon: float, z: int) -> tuple[float, float]:
    n = TILE * 2 ** z
    x = (lon + 180) / 360 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def _get_png(url: str) -> Image.Image | None:
    r = requests.get(url, headers=UA, timeout=30)
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        return None
    return Image.open(io.BytesIO(r.content)).convert("RGBA")


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans-Bold.ttf", "Arial Bold.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _mosaic(url_for, x0: float, y0: float, tile_px: int = TILE, zoom: int = ZOOM) -> Image.Image:
    TILE = tile_px  # noqa: N806 (local override)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    tx0, ty0 = int(x0 // TILE), int(y0 // TILE)
    tx1, ty1 = int((x0 + SIZE) // TILE), int((y0 + SIZE) // TILE)
    n = 2 ** zoom
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            if not 0 <= ty < n:
                continue
            tile = _get_png(url_for(tx % n, ty))
            if tile is not None:
                if tile.size != (TILE, TILE):
                    tile = tile.resize((TILE, TILE))
                canvas.alpha_composite(tile, (int(tx * TILE - x0), int(ty * TILE - y0)))
    return canvas


def render_radar(lat: float, lon: float, tz: str, out: Path, preview: Path) -> bool:
    """Write the map to `out` (and a 240px copy to `preview`). Returns True if rain is visible."""
    meta = requests.get("https://api.rainviewer.com/public/weather-maps.json", headers=UA, timeout=30).json()
    frame = meta["radar"]["past"][-1]
    host = meta["host"]

    cx, cy = _px(lat, lon, ZOOM)
    x0, y0 = cx - SIZE / 2, cy - SIZE / 2

    base = _mosaic(lambda x, y: BASEMAP.format(z=ZOOM + 1, x=x, y=y), x0, y0, tile_px=256, zoom=ZOOM + 1)
    base.alpha_composite(Image.new("RGBA", base.size, (255, 255, 255, 70)))  # soften map so rain stands out

    def radar_url(scheme):
        return lambda x, y: f"{host}{frame['path']}/{TILE}/{ZOOM}/{x}/{y}/{scheme}/1_1.png"

    radar = _mosaic(radar_url(COLOR_SCHEME), x0, y0)
    if radar.getbbox() is None and COLOR_SCHEME != 2:   # scheme refused or simply no rain
        radar = _mosaic(radar_url(2), x0, y0)
    has_rain = radar.getchannel("A").getbbox() is not None

    # Fade the radar slightly so streets stay readable underneath.
    a = radar.getchannel("A").point(lambda v: int(v * 0.85))
    radar.putalpha(a)
    img = Image.alpha_composite(base, radar)

    d = ImageDraw.Draw(img)
    # Home marker
    c = SIZE // 2
    d.ellipse((c - 16, c - 16, c + 16, c + 16), fill=(255, 255, 255, 255))
    d.ellipse((c - 11, c - 11, c + 11, c + 11), fill=(229, 57, 53, 255))
    # 50 km scale ring
    m_per_px = 156543.03 * math.cos(math.radians(lat)) / (2 ** ZOOM) / (TILE / 256)
    r50 = 50_000 / m_per_px
    d.ellipse((c - r50, c - r50, c + r50, c + r50), outline=(229, 57, 53, 160), width=3)

    # Header bar
    when = datetime.fromtimestamp(frame["time"], ZoneInfo(tz)).strftime("%d %b %Y  %H:%M")
    d.rectangle((0, 0, SIZE, 84), fill=(21, 101, 192, 235))
    d.text((28, 16), "RAIN RADAR", font=_font(34), fill="white")
    d.text((28, 54), f"{when}  (local time)   ring = 50 km", font=_font(20), fill=(227, 242, 253))
    if not has_rain:
        d.text((SIZE - 28, 42), "No rain nearby", font=_font(30), fill="white", anchor="rm")

    # Footer attribution (required by the tile providers)
    d.rectangle((0, SIZE - 34, SIZE, SIZE), fill=(255, 255, 255, 210))
    d.text((SIZE - 14, SIZE - 17), "© OpenStreetMap contributors · Radar: RainViewer",
           font=_font(16), fill=(70, 70, 70), anchor="rm")

    out.parent.mkdir(parents=True, exist_ok=True)
    rgb = img.convert("RGB")
    rgb.save(out, optimize=True)
    rgb.resize((240, 240), Image.LANCZOS).save(preview, optimize=True)
    return has_rain


if __name__ == "__main__":
    import sys
    lat, lon = (float(sys.argv[1]), float(sys.argv[2])) if len(sys.argv) > 2 else (13.7563, 100.5018)
    print("rain:", render_radar(lat, lon, "Asia/Bangkok", Path("out/radar-test.png"), Path("out/radar-test-preview.png")))
