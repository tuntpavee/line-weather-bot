"""Family morning weather bot for LINE.

Usage:
  python bot.py build   # fetch data, render radar map, write out/payload.json
  python bot.py send    # push out/payload.json to the LINE group
  python bot.py run     # build + send (when the radar image is hosted elsewhere)

Data: Open-Meteo (forecast + air quality, no key), RainViewer (radar, no key).
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

OUT = Path(__file__).parent / "out"
UA = {"User-Agent": "family-weather-line-bot/1.0"}


# ---------------------------------------------------------------- config
def load_dotenv(path: Path = Path(__file__).parent / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


load_dotenv()
LOCATION_NAME = env("LOCATION_NAME", "ลาดพร้าว · บางกะปิ")
LAT = float(env("LATITUDE", "13.7800"))
LON = float(env("LONGITUDE", "100.6350"))
TZ = env("TIMEZONE", "Asia/Bangkok")
LANG = env("LANGUAGE", "th").lower()
RADAR_BASE = env("RADAR_IMAGE_BASE_URL").rstrip("/")


# ---------------------------------------------------------------- text
T = {
    "th": {
        "title": "สภาพอากาศวันนี้",
        "greeting": "อรุณสวัสดิ์ ☀️",
        "temp": "อุณหภูมิ", "feels": "รู้สึกเหมือน",
        "rain": "โอกาสฝนตก", "pm25": "PM2.5", "uv": "ดัชนี UV",
        "humidity": "ความชื้น", "sunrise": "พระอาทิตย์ขึ้น", "sunset": "พระอาทิตย์ตก",
        "now": "ตอนนี้", "avg": "เฉลี่ย", "max": "สูงสุด", "radar_btn": "ดูเรดาร์ฝนสด",
        "radar_alt": "แผนที่เรดาร์ฝน",
        "tips": {
            "umbrella": "☂️ พกร่มด้วยนะ",
            "mask": "😷 ฝุ่นเยอะ ใส่หน้ากาก N95",
            "sunscreen": "🧴 แดดแรง ทาครีมกันแดด",
            "hot": "🥤 อากาศร้อน ดื่มน้ำเยอะๆ",
            "cool": "🧥 อากาศเย็น ใส่เสื้อกันหนาว",
            "nice": "😊 อากาศดี ขอให้เป็นวันที่ดีนะ",
        },
        "aqi": ["ดี", "ปานกลาง", "มีผลต่อกลุ่มเสี่ยง", "มีผลต่อสุขภาพ", "มีผลต่อสุขภาพมาก", "อันตราย"],
        "air": "คุณภาพอากาศ", "pm_max": "PM2.5 สูงสุดวันนี้",
        "uvl": ["ต่ำ", "ปานกลาง", "สูง", "สูงมาก", "อันตราย"],
        "days": ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"],
        "months": ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
                   "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."],
    },
    "en": {
        "title": "Today's weather",
        "greeting": "Good morning ☀️",
        "temp": "Temperature", "feels": "feels like",
        "rain": "Chance of rain", "pm25": "PM2.5", "uv": "UV index",
        "humidity": "Humidity", "sunrise": "Sunrise", "sunset": "Sunset",
        "now": "now", "avg": "avg", "max": "max", "radar_btn": "Live rain radar",
        "radar_alt": "Rain radar map",
        "tips": {
            "umbrella": "☂️ Bring an umbrella",
            "mask": "😷 Dusty air: wear an N95 mask",
            "sunscreen": "🧴 Strong sun: wear sunscreen",
            "hot": "🥤 Hot day: drink plenty of water",
            "cool": "🧥 Cool morning: bring a jacket",
            "nice": "😊 Nice weather, have a great day!",
        },
        "aqi": ["Good", "Moderate", "Unhealthy for sensitive groups", "Unhealthy", "Very unhealthy", "Hazardous"],
        "air": "Air quality", "pm_max": "Today's PM2.5 max",
        "uvl": ["Low", "Moderate", "High", "Very high", "Extreme"],
        "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                   "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    },
}[LANG if LANG in ("th", "en") else "th"]

# WMO weather codes -> (emoji, Thai, English)
WMO = {
    0: ("☀️", "ท้องฟ้าแจ่มใส", "Clear sky"),
    1: ("🌤️", "มีเมฆบางส่วน", "Mostly clear"),
    2: ("⛅", "มีเมฆเป็นส่วนมาก", "Partly cloudy"),
    3: ("☁️", "เมฆมาก", "Overcast"),
    45: ("🌫️", "มีหมอก", "Fog"), 48: ("🌫️", "มีหมอก", "Fog"),
    51: ("🌦️", "ฝนปรอยๆ", "Light drizzle"), 53: ("🌦️", "ฝนปรอยๆ", "Drizzle"),
    55: ("🌦️", "ฝนปรอยหนาแน่น", "Heavy drizzle"),
    61: ("🌧️", "ฝนตกเล็กน้อย", "Light rain"), 63: ("🌧️", "ฝนตกปานกลาง", "Rain"),
    65: ("🌧️", "ฝนตกหนัก", "Heavy rain"),
    80: ("🌦️", "ฝนตกเป็นช่วงๆ", "Rain showers"), 81: ("🌧️", "ฝนตกเป็นช่วงๆ", "Rain showers"),
    82: ("⛈️", "ฝนตกหนักมาก", "Violent showers"),
    95: ("⛈️", "พายุฝนฟ้าคะนอง", "Thunderstorm"),
    96: ("⛈️", "พายุฝนฟ้าคะนอง", "Thunderstorm"), 99: ("⛈️", "พายุฝนฟ้าคะนอง", "Thunderstorm"),
}


def wmo(code: int) -> tuple[str, str]:
    e, th, en = WMO.get(code, ("🌡️", "-", "-"))
    return e, (th if LANG == "th" else en)


# Thailand Pollution Control Department 24-h PM2.5 bands (µg/m³, since 2023)
# IQAir colour levels for US AQI: (upper AQI, background, text colour, face)
AQI_LEVELS = [(50, "#A8E05F", "#607631", "😀"), (100, "#FDD74B", "#8C6C1D", "😐"),
              (150, "#FE9B57", "#974A20", "😷"), (200, "#FE6A69", "#942431", "😷"),
              (300, "#A97ABC", "#543B63", "🤢"), (10**9, "#A87383", "#573344", "☠️")]


def aqi_level(aqi: int) -> tuple[str, str, str, str]:
    for i, (limit, bg, fg, face) in enumerate(AQI_LEVELS):
        if aqi <= limit:
            return T["aqi"][i], bg, fg, face
    raise ValueError(aqi)

# US EPA AQI from PM2.5 (2024 breakpoints), the number IQAir shows.
AQI_BREAKS = [(0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150),
              (55.5, 125.4, 151, 200), (125.5, 225.4, 201, 300), (225.5, 500.4, 301, 500)]


def us_aqi(pm: float) -> int:
    pm = math.floor(pm * 10) / 10  # EPA truncates to one decimal
    for c_lo, c_hi, i_lo, i_hi in AQI_BREAKS:
        if pm <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (max(pm, c_lo) - c_lo) + i_lo)
    return 500
UV_BANDS = [(2.99, "#5CB85C"), (5.99, "#E6B800"), (7.99, "#FF8C00"), (10.99, "#E53935"), (1e9, "#8E24AA")]


def band(value: float, bands, labels) -> tuple[str, str]:
    for i, (limit, color) in enumerate(bands):
        if value <= limit:
            return labels[i], color
    return labels[-1], bands[-1][1]


# ---------------------------------------------------------------- data
def get_json(url: str, params: dict) -> dict:
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def fetch_weather() -> dict:
    w = get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": LAT, "longitude": LON, "timezone": TZ, "forecast_days": 1,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code",
        "daily": ",".join([
            "weather_code", "temperature_2m_max", "temperature_2m_min",
            "precipitation_probability_max", "precipitation_sum", "uv_index_max",
            "sunrise", "sunset", "relative_humidity_2m_mean",
        ]),
    })
    aq = get_json("https://air-quality-api.open-meteo.com/v1/air-quality", {
        "latitude": LAT, "longitude": LON, "timezone": TZ, "forecast_days": 1,
        "current": "pm2_5", "hourly": "pm2_5",
    })
    d = {k: v[0] for k, v in w["daily"].items()}
    c = w["current"]
    pm_hourly = [v for v in aq["hourly"]["pm2_5"] if v is not None]
    return {
        "date": d["time"],
        "code": int(d["weather_code"]),
        "t_max": d["temperature_2m_max"], "t_min": d["temperature_2m_min"],
        "t_now": c["temperature_2m"], "feels": c["apparent_temperature"],
        "rain_pct": d["precipitation_probability_max"] or 0,
        "rain_mm": d["precipitation_sum"] or 0,
        "uv": round(d["uv_index_max"] or 0),
        "hum_now": c["relative_humidity_2m"], "hum_mean": d["relative_humidity_2m_mean"],
        "sunrise": d["sunrise"][-5:], "sunset": d["sunset"][-5:],
        "pm_now": aq["current"]["pm2_5"],
        "pm_max": max(pm_hourly) if pm_hourly else None,
        "pm_avg": sum(pm_hourly) / len(pm_hourly) if pm_hourly else None,
    }


# ---------------------------------------------------------------- message
def tips(w: dict) -> list[str]:
    t = T["tips"]
    out = []
    if w["rain_pct"] >= 50:
        out.append(t["umbrella"])
    if us_aqi(max(w["pm_now"] or 0, w["pm_avg"] or 0)) > 100:
        out.append(t["mask"])
    if w["uv"] >= 6:
        out.append(t["sunscreen"])
    if w["t_max"] >= 35:
        out.append(t["hot"])
    if w["t_min"] <= 20:
        out.append(t["cool"])
    return out or [t["nice"]]


def thai_date(date_str: str) -> str:
    d = datetime.strptime(date_str, "%Y-%m-%d")
    if LANG == "th":
        return f"วัน{T['days'][d.weekday()]}ที่ {d.day} {T['months'][d.month - 1]} {d.year + 543}"
    return f"{T['days'][d.weekday()]}, {d.day} {T['months'][d.month - 1]} {d.year}"


def row(icon: str, label: str, value: str, sub: str = "", color: str = "#111111") -> dict:
    right = [{"type": "text", "text": value, "size": "sm", "weight": "bold",
              "color": color, "align": "end", "wrap": True}]
    if sub:
        right.append({"type": "text", "text": sub, "size": "xxs", "color": "#888888", "align": "end", "wrap": True})
    return {
        "type": "box", "layout": "horizontal", "spacing": "md", "paddingTop": "6px", "paddingBottom": "6px",
        "contents": [
            {"type": "text", "text": icon, "flex": 0, "size": "md", "gravity": "center"},
            {"type": "text", "text": label, "flex": 4, "size": "sm", "color": "#555555", "gravity": "center", "wrap": True},
            {"type": "box", "layout": "vertical", "flex": 5, "contents": right},
        ],
    }


def aqi_box(pm_now: float | None, pm_max: str) -> dict:
    """IQAir-style coloured block: AQI number, level name, PM2.5."""
    if pm_now is None:
        return {"type": "text", "text": f"{T['air']}: -", "size": "sm"}
    aqi = us_aqi(pm_now)
    label, bg, fg, face = aqi_level(aqi)
    return {
        "type": "box", "layout": "vertical", "backgroundColor": bg, "cornerRadius": "12px",
        "paddingAll": "12px", "margin": "none", "spacing": "sm",
        "contents": [
            {"type": "box", "layout": "horizontal", "spacing": "md", "contents": [
                {"type": "box", "layout": "vertical", "flex": 0, "width": "72px", "cornerRadius": "8px",
                 "backgroundColor": "#FFFFFF55", "paddingAll": "6px", "contents": [
                     {"type": "text", "text": str(aqi), "size": "xxl", "weight": "bold", "color": fg, "align": "center"},
                     {"type": "text", "text": "US AQI", "size": "xxs", "color": fg, "align": "center"},
                 ]},
                {"type": "box", "layout": "vertical", "justifyContent": "center", "contents": [
                    {"type": "text", "text": T["air"], "size": "xxs", "color": fg},
                    {"type": "text", "text": label, "size": "lg", "weight": "bold", "color": fg, "wrap": True},
                ]},
                {"type": "text", "text": face, "flex": 0, "size": "xxl", "gravity": "center"},
            ]},
            {"type": "separator", "color": fg + "55"},
            {"type": "box", "layout": "horizontal", "contents": [
                {"type": "text", "text": "PM2.5", "size": "sm", "weight": "bold", "color": fg},
                {"type": "text", "text": f"{pm_now:.1f} µg/m³", "size": "sm", "weight": "bold", "color": fg, "align": "end"},
            ]},
            {"type": "text", "text": f"{T['pm_max']} {pm_max} µg/m³", "size": "xxs", "color": fg, "align": "end"},
        ],
    }


def build_flex(w: dict) -> dict:
    emoji, desc = wmo(w["code"])
    uv_label, uv_color = band(w["uv"], UV_BANDS, T["uvl"])
    pm_now = f"{w['pm_now']:.0f}" if w["pm_now"] is not None else "-"
    pm_max = f"{w['pm_max']:.0f}" if w["pm_max"] is not None else "-"
    sep = {"type": "separator", "color": "#EEEEEE"}

    rows = [
        aqi_box(w["pm_now"], pm_max),
        {"type": "box", "layout": "vertical", "height": "6px", "contents": []},
        row("🌡️", T["temp"], f"{w['t_min']:.0f}° – {w['t_max']:.0f}°C", f"{T['feels']} {w['feels']:.0f}°"),
        sep,
        row("🌧️", T["rain"], f"{w['rain_pct']:.0f}%", f"{w['rain_mm']:.1f} mm",
            "#1E88E5" if w["rain_pct"] >= 50 else "#111111"),
        sep,
        row("🔆", T["uv"], f"{w['uv']:.0f} · {uv_label}", "", uv_color),
        sep,
        row("💧", T["humidity"], f"{w['hum_now']:.0f}%", f"{T['now']} · {T['avg']} {w['hum_mean']:.0f}%"),
        sep,
        row("🌅", T["sunrise"], w["sunrise"]),
        row("🌇", T["sunset"], w["sunset"]),
    ]

    return {
        "type": "bubble", "size": "mega",
        "header": {
            "type": "box", "layout": "vertical", "paddingAll": "16px", "backgroundColor": "#1565C0",
            "contents": [
                {"type": "text", "text": T["greeting"], "color": "#BBDEFB", "size": "sm"},
                {"type": "text", "text": f"{T['title']} · {LOCATION_NAME}", "color": "#FFFFFF",
                 "weight": "bold", "size": "lg", "wrap": True},
                {"type": "text", "text": thai_date(w["date"]), "color": "#E3F2FD", "size": "xs"},
                {"type": "box", "layout": "horizontal", "margin": "md", "contents": [
                    {"type": "text", "text": emoji, "size": "3xl", "flex": 0, "gravity": "center"},
                    {"type": "box", "layout": "vertical", "paddingStart": "12px", "contents": [
                        {"type": "text", "text": f"{w['t_now']:.0f}°C", "color": "#FFFFFF", "size": "xxl", "weight": "bold"},
                        {"type": "text", "text": desc, "color": "#E3F2FD", "size": "sm", "wrap": True},
                    ]},
                ]},
            ],
        },
        "body": {"type": "box", "layout": "vertical", "paddingAll": "14px", "contents": rows},
        "footer": {
            "type": "box", "layout": "vertical", "spacing": "sm", "paddingAll": "14px",
            "backgroundColor": "#F5F9FF",
            "contents": [
                {"type": "text", "text": "\n".join(tips(w)), "size": "sm", "wrap": True, "color": "#333333"},
                {"type": "button", "style": "link", "height": "sm",
                 "action": {"type": "uri", "label": T["radar_btn"],
                            "uri": f"https://www.rainviewer.com/map.html?loc={LAT},{LON},8&layer=radar"}},
            ],
        },
    }


def alt_text(w: dict) -> str:
    _, desc = wmo(w["code"])
    pm = f"{w['pm_now']:.0f}" if w["pm_now"] is not None else "-"
    s = (f"{T['title']} {LOCATION_NAME}: {desc} {w['t_min']:.0f}-{w['t_max']:.0f}°C, "
         f"{T['rain']} {w['rain_pct']:.0f}%, AQI {us_aqi(w['pm_now']) if w['pm_now'] is not None else '-'} (PM2.5 {pm}), UV {w['uv']:.0f}")
    return s[:400]


# ---------------------------------------------------------------- commands
def build() -> Path:
    OUT.mkdir(exist_ok=True)
    w = fetch_weather()
    messages = [{"type": "flex", "altText": alt_text(w), "contents": build_flex(w)}]

    try:
        from radar import render_radar
        stamp = datetime.now(ZoneInfo(TZ)).strftime("%Y%m%d-%H%M")
        full, preview = OUT / f"radar-{stamp}.png", OUT / f"radar-{stamp}-preview.png"
        render_radar(LAT, LON, TZ, full, preview)
        print(f"radar image: {full}")
        if RADAR_BASE:
            messages.append({"type": "image",
                             "originalContentUrl": f"{RADAR_BASE}/{full.name}",
                             "previewImageUrl": f"{RADAR_BASE}/{preview.name}"})
        else:
            print("RADAR_IMAGE_BASE_URL not set: the map is saved locally but not sent.")
    except Exception as e:  # the weather card still goes out without the map
        print(f"radar skipped: {e}", file=sys.stderr)

    payload = OUT / "payload.json"
    payload.write_text(json.dumps({"messages": messages}, ensure_ascii=False, indent=2), encoding="utf-8")
    # Paste this into https://developers.line.biz/flex-simulator/ to preview the card
    (OUT / "flex-card.json").write_text(json.dumps(messages[0]["contents"], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"payload: {payload}")
    print(alt_text(w))
    return payload


def url_ok(url: str, wait: int = 90) -> bool:
    deadline = time.time() + wait
    while time.time() < deadline:
        try:
            r = requests.head(url, headers=UA, timeout=15, allow_redirects=True)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                return True
        except requests.RequestException:
            pass
        time.sleep(10)
    return False


def send(payload_path: Path = OUT / "payload.json") -> None:
    token, to = env("LINE_CHANNEL_ACCESS_TOKEN"), env("LINE_GROUP_ID")
    if not token or not to:
        sys.exit("Set LINE_CHANNEL_ACCESS_TOKEN and LINE_GROUP_ID first.")
    messages = json.loads(payload_path.read_text(encoding="utf-8"))["messages"]

    # Drop the map if its URL isn't reachable yet, so the card still arrives.
    kept = []
    for m in messages:
        if m["type"] == "image" and not url_ok(m["originalContentUrl"]):
            print(f"image not reachable, skipping: {m['originalContentUrl']}", file=sys.stderr)
            continue
        kept.append(m)

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
               "X-Line-Retry-Key": str(uuid.uuid4())}  # same key on retries = no duplicates
    body = {"to": to, "messages": kept}
    for attempt in range(3):
        r = requests.post("https://api.line.me/v2/bot/message/push", headers=headers,
                          data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=30)
        if r.status_code == 200 or r.status_code == 409:  # 409 = already accepted on an earlier try
            print("sent ✔")
            return
        if r.status_code < 500 and r.status_code != 429:
            break
        time.sleep(10 * (attempt + 1))
    sys.exit(f"LINE push failed: {r.status_code} {r.text}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        build()
    elif cmd == "send":
        send()
    elif cmd == "run":
        send(build())
    else:
        sys.exit(__doc__)
