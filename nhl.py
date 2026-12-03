"""Generate static/test.jpg: 320x240, baseline (non-progressive) JPEG."""
import os
import time
import requests
import cairosvg
import io
import re
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

font_big = ImageFont.truetype(FONT_PATH, 24)

W, H = 320, 240
away_spot = 160
home_spot = 20
b = 10
chumby_color = (137,207,240)
logo_size = 130
offset = 10
out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
os.makedirs(out_dir, exist_ok=True)

BASE = "https://api-web.nhle.com/v1"
# TEAM = "NYR"
CACHE_SECS = 300

_jpeg_cache = {}      # team -> (timestamp, jpeg bytes)
_jpeg_st_cache = {}
_logo_cache = {}      # logo url -> RGBA image, kept for the life of the worker

def next_game(team):
    data = requests.get(f"{BASE}/club-schedule-season/{team}/now", timeout=10).json()
    now = datetime.now(timezone.utc)
    for g in data["games"]:
        start = datetime.fromisoformat(g["startTimeUTC"].replace("Z", "+00:00"))
        if start > now:
            return g
    return None

def abbrev(t): return t["teamAbbrev"]["default"]

def standings(team = None):
    date_str = datetime.today().strftime("%Y-%m-%d")
    loc = f"{BASE}/standings/{date_str}"
    data = requests.get(loc, timeout=10).json()
    if team:
        tiq = next(t for t in data["standings"] if abbrev(t) == team)
        print(tiq)
        return tiq
    else:
        return data["standings"]

def records():
    data = requests.get(f"{BASE}/standings/now", timeout=10).json()
    return {
        t["teamAbbrev"]["default"]: f'{t["wins"]}-{t["losses"]}-{t["otLosses"]}'
        for t in data["standings"]
    }

def paste_logo(img, team, isHome):
    resp = requests.get(team["logo"])
    resp.raise_for_status()
    png_bytes = cairosvg.svg2png(bytestring=resp.content)
    logo = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    logo = logo.resize((logo_size,logo_size))
    if isHome:
        img.paste(logo,(home_spot+offset, (H-logo.height)//2), logo)
    else:
        img.paste(logo,(away_spot+offset, (H-logo.height)//2), logo)

def render(team):
    img = Image.new("RGB", (W, H))
    px = img.load()
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W, H], outline=chumby_color, width=14, radius=30)
    game = next_game(team)
    recs = records()
    home, away = game["homeTeam"], game["awayTeam"]

    paste_logo(img, away, False)
    paste_logo(img, home, True)

    venue = game["venue"]["default"]
    away_record = recs.get(away["abbrev"])
    home_record = recs.get(home["abbrev"])

    d.text((42, 2), venue, fill=(0, 0, 0))
    d.text((207, 2), game["gameDate"], fill=(0, 0, 0))
    d.text((away_spot+(logo_size//2), 40), away["abbrev"], fill=(255, 255, 255))
    d.text((home_spot+(logo_size//2), 40), home["abbrev"], fill=(255, 255, 255))
    d.text((away_spot+(logo_size//2), 190), away_record, fill=(255, 255, 255))
    d.text((home_spot+(logo_size//2), 190), home_record, fill=(255, 255, 255))
    d.text((W//2, (H//2)+50), "vs.", fill=(255, 255, 255))

    path = os.path.join(out_dir, "nhl.jpg")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, progressive=False, optimize=False)
    return buf.getvalue()

def make_framed_bg():
    bg = Image.open(os.path.join(out_dir, "ice.jpg")).convert("RGB")
    bg = bg.resize((W, H), Image.LANCZOS)

    # canvas is the border color; bg shows only inside the rounded rect
    canvas = Image.new("RGB", (W, H), (0,0,0))

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [b, b, W - b - 1, H - b - 1], radius=30, fill=255
    )
    canvas.paste(bg, (0, 0), mask)
    return canvas

def render_standings(team):
    print("team is... "+team)
    img = Image.new("RGB", (W, H))

    _bg = make_framed_bg()
    img = _bg.copy()
    d = ImageDraw.Draw(img)
    team_obj = standings(team:=team)

    resp = requests.get(team_obj["teamLogo"])
    resp.raise_for_status()
    png_bytes = cairosvg.svg2png(bytestring=resp.content)
    logo = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    logo = logo.resize((logo_size,logo_size))
    img.paste(logo,(W//2-70, (H-logo.height-10)//2), logo)
    
    d.text((home_spot+offset, (H-logo.height-60)//2), team_obj["teamName"]["default"], font=font_big, fill=(0, 0, 0))

    wc = team_obj["wildcardSequence"]
    if(wc==0):
        state = str(team_obj["divisionSequence"])+" in the\n"+str(team_obj["divisionName"])
        d.text((32,170), state, font=font_big, fill=(0,0,0))
    elif(wc==1 or wc==2):
        state = str(wc)+" in the wild card"
        d.text((32,180), state, font=font_big, fill=(0,0,0))
    else:
        teams = standings()
        wc2 = next(x for x in teams
            if x["conferenceAbbrev"] == team_obj["conferenceAbbrev"]
            and x["wildcardSequence"] == 2)
        div3 = next(x for x in teams
            if x["divisionAbbrev"] == team_obj["divisionAbbrev"]
            and x["divisionSequence"] == 3)
        min_team = wc2 if(wc2["points"] < div3["points"]) else div3
        state = str(min_team["points"]-team_obj["points"])+" points \nbehind "+min_team["teamCommonName"]["default"]
        d.text((32,170), state, font=font_big, fill=(0,0,0))
    
    pts_txt = str(team_obj["points"])+"\nPoints"
    d.text((220,90), pts_txt, font=font_big, fill=(0,0,0))

    gms_txt = str(team_obj["gamesPlayed"])+"\nGames"
    d.text((20,90), gms_txt, font=font_big, fill=(0,0,0))

    path = os.path.join(out_dir, "nhl_standings.jpg")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, progressive=False, optimize=False)
    return buf.getvalue()

def get_nhl_jpeg(team):
    """Return JPEG bytes for a team's next game. Raises ValueError on a bad team code."""
    team = team.upper()
    if not re.fullmatch(r"[A-Z]{3}", team):
        raise ValueError("bad team code")

    now = time.time()
    cached = _jpeg_cache.get(team)
    if cached and now - cached[0] < CACHE_SECS:
        return cached[1]

    try:
        data = render(team)
    except Exception:
        if cached:            # NHL API down? serve the last good image
            return cached[1]
        raise
    _jpeg_cache[team] = (now, data)
    return data

def get_nhl_standings_jpeg(team):
    """Return JPEG bytes for a team's next game. Raises ValueError on a bad team code."""
    team = team.upper()
    print("team is... "+team)
    if not re.fullmatch(r"[A-Z]{3}", team):
        raise ValueError("bad team code")

    now = time.time()
    cached = _jpeg_st_cache.get(team)
    if cached and now - cached[0] < CACHE_SECS:
        return cached[1]

    try:
        data = render_standings(team)
    except Exception:
        if cached:            # NHL API down? serve the last good image
            return cached[1]
        raise
    _jpeg_st_cache[team] = (now, data)
    return data