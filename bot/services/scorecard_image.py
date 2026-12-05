"""
TCR Live Scorecard Image Generator
Clean modern design matching the provided screenshot.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------

WIDTH = 1100
BG = (8, 12, 28)
PANEL = (14, 20, 40)
PANEL_ALT = (20, 28, 52)
WHITE = (245, 248, 255)
MUTED = (140, 155, 185)
GRID = (40, 55, 85)
BLUE = (0, 160, 255)
BLUE_GLOW = (0, 120, 220)
PINK = (255, 60, 160)
PINK_GLOW = (200, 40, 130)
YELLOW = (255, 210, 50)
GREEN = (50, 220, 140)
RED = (255, 55, 80)
CYAN = (0, 220, 255)
PURPLE = (160, 80, 255)

FONT_REGULAR = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
]
FONT_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
]


def _font(size: int, bold: bool = False):
    paths = FONT_BOLD if bold else FONT_REGULAR
    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size=max(10, int(size)))
    return ImageFont.load_default()


def _text(draw, xy, value, size=20, fill=WHITE, bold=False, anchor=None):
    draw.text(xy, str(value), font=_font(size, bold), fill=fill, anchor=anchor)


def _fit_text(draw, xy, value, max_width, size=20, minimum=11,
              fill=WHITE, bold=False, anchor=None):
    value = str(value)
    for s in range(int(size), int(minimum) - 1, -1):
        f = _font(s, bold)
        bbox = draw.textbbox((0, 0), value, font=f)
        if bbox[2] - bbox[0] <= max_width:
            draw.text(xy, value, font=f, fill=fill, anchor=anchor)
            return
    draw.text(xy, value, font=_font(minimum, bold), fill=fill, anchor=anchor)


def _rounded(draw, xy, fill=None, outline=None, radius=16, width=2):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def _overs(legal_balls: int) -> str:
    b = max(0, int(legal_balls or 0))
    return f"{b // 6}.{b % 6}"


def _rate(runs, balls) -> float:
    balls = int(balls or 0)
    return (int(runs or 0) * 6.0 / balls) if balls else 0.0


def _extras_total(inn) -> int:
    return sum(int(v or 0) for v in (inn.get("extras") or {}).values())


def _team_name(match, side) -> str:
    return (match.get("teams", {}).get(side, {}) or {}).get("name") or f"Team {side}"


def _roster(match, side):
    return (match.get("teams", {}).get(side, {}) or {}).get("members", []) or []


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def _current_batters(match, inn):
    """Return ordered list of batters to show (striker, non-striker, recent outs)."""
    current = match.get("current", {}) or {}
    striker_id = current.get("striker_id")
    non_striker_id = current.get("non_striker_id")
    batters = inn.get("batters", {}) or {}

    rows = []
    seen = set()

    def add(uid, role=None, badge=None):
        if uid is None:
            return
        key = str(uid)
        if key in seen:
            return
        seen.add(key)
        stats = batters.get(key) or batters.get(str(uid)) or {}
        name = stats.get("name") or "Player"
        rows.append({
            "user_id": uid,
            "name": name,
            "runs": int(stats.get("runs", 0) or 0),
            "balls": int(stats.get("balls", 0) or 0),
            "fours": int(stats.get("fours", 0) or 0),
            "sixes": int(stats.get("sixes", 0) or 0),
            "out": bool(stats.get("out", False)),
            "role": role,
            "badge": badge,
        })

    # Non-striker first, then striker (as in screenshot)
    add(non_striker_id, role="NON-STRIKER")
    add(striker_id, role="STRIKER", badge="TOP")

    # Recent outs (most recent first, limit)
    outs = []
    for uid, stats in batters.items():
        if stats.get("out") and str(uid) not in seen:
            outs.append((uid, stats))
    outs.sort(key=lambda x: int(x[1].get("balls", 0) or 0), reverse=True)
    for uid, stats in outs[:3]:
        add(uid, role="OUT")

    return rows


def _current_bowlers(match, inn):
    current = match.get("current", {}) or {}
    bowler_id = current.get("bowler_id")
    bowlers = inn.get("bowlers", {}) or {}

    rows = []
    seen = set()

    def add(uid, role=None, badge=None):
        if uid is None:
            return
        key = str(uid)
        if key in seen:
            return
        seen.add(key)
        stats = bowlers.get(key) or bowlers.get(str(uid)) or {}
        name = stats.get("name") or "Bowler"
        balls = int(stats.get("legal_balls", 0) or 0)
        runs = int(stats.get("runs", 0) or 0)
        wickets = int(stats.get("wickets", 0) or 0)
        rows.append({
            "user_id": uid,
            "name": name,
            "overs": _overs(balls),
            "runs": runs,
            "wickets": wickets,
            "economy": f"{(runs * 6.0 / balls):.1f}" if balls else "—",
            "role": role,
            "badge": badge,
        })

    add(bowler_id, role="BOWLING", badge="BEST")

    # Other bowlers who have bowled
    others = []
    for uid, stats in bowlers.items():
        if str(uid) not in seen and int(stats.get("legal_balls", 0) or 0) > 0:
            others.append((uid, stats))
    others.sort(key=lambda x: int(x[1].get("legal_balls", 0) or 0), reverse=True)
    for uid, stats in others[:4]:
        add(uid)

    return rows


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def _draw_header(draw, width, over_text, date_label):
    # Logo circle
    cx, cy, r = 55, 48, 32
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=BLUE, width=3)
    draw.ellipse((cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6), fill=(20, 30, 60))
    _text(draw, (cx, cy - 6), "TCR", 14, WHITE, True, anchor="mm")
    _text(draw, (cx, cy + 12), "BOT", 11, YELLOW, True, anchor="mm")

    # Title
    _text(draw, (105, 22), "LIVE SCORECARD", 32, WHITE, True)
    _text(draw, (105, 62), over_text, 16, MUTED, True)

    # Date top right
    _text(draw, (width - 30, 28), date_label, 15, MUTED, True, anchor="ra")


def _draw_top_cards(draw, match, inn, batting_side, bowling_side):
    left_x, right_x = 30, 560
    card_w, card_h = 500, 130
    y = 105

    # --- BATTING card (blue) ---
    _rounded(draw, (left_x, y, left_x + card_w, y + card_h), PANEL, BLUE, 18, 3)

    # Batting badge
    _rounded(draw, (left_x + 18, y + 14, left_x + 110, y + 42), (20, 50, 100), BLUE, 12, 1)
    _text(draw, (left_x + 64, y + 28), "BATTING", 13, BLUE, True, anchor="mm")

    team_a = _team_name(match, batting_side)
    _text(draw, (left_x + 18, y + 52), team_a, 22, WHITE, True)

    runs = int(inn.get("runs", 0) or 0)
    wickets = int(inn.get("wickets", 0) or 0)
    balls = int(inn.get("legal_balls", 0) or 0)
    overs_limit = int(match.get("settings", {}).get("overs", 20) or 20)
    extras = _extras_total(inn)

    _text(draw, (left_x + 18, y + 82), f"{runs}/{wickets}", 36, WHITE, True)
    _text(draw, (left_x + 200, y + 95), f"{_overs(balls)}/{overs_limit} ov  •  EXT {extras}", 16, MUTED, True)

    # --- BOWLING card (pink) ---
    _rounded(draw, (right_x, y, right_x + card_w, y + card_h), PANEL, PINK, 18, 3)

    _rounded(draw, (right_x + 18, y + 14, right_x + 115, y + 42), (80, 25, 60), PINK, 12, 1)
    _text(draw, (right_x + 66, y + 28), "BOWLING", 13, PINK, True, anchor="mm")

    team_b = _team_name(match, bowling_side)
    _text(draw, (right_x + 18, y + 52), team_b, 22, WHITE, True)

    # For bowling team we show their previous innings if available, else 0/0
    prev = None
    for item in reversed(match.get("innings", []) or []):
        if item.get("batting") == bowling_side and item is not inn:
            prev = item
            break

    if prev:
        pr, pw = int(prev.get("runs", 0) or 0), int(prev.get("wickets", 0) or 0)
        pe = _extras_total(prev)
        _text(draw, (right_x + 18, y + 82), f"{pr}/{pw}", 36, WHITE, True)
        _text(draw, (right_x + card_w - 24, y + 95), f"EXT {pe}", 16, MUTED, True, anchor="ra")
    else:
        _text(draw, (right_x + 18, y + 82), "0/0", 36, WHITE, True)
        _text(draw, (right_x + card_w - 24, y + 95), "EXT 0", 16, MUTED, True, anchor="ra")


def _draw_live_bar(draw, match, inn, batting_side, y):
    runs = int(inn.get("runs", 0) or 0)
    wickets = int(inn.get("wickets", 0) or 0)
    balls = int(inn.get("legal_balls", 0) or 0)

    # Full width bar
    _rounded(draw, (30, y, WIDTH - 30, y + 58), (18, 28, 55), BLUE, 12, 1)

    # LIVE badge
    draw.rectangle((30, y, 42, y + 58), fill=BLUE)
    _text(draw, (55, y + 8), "LIVE", 12, BLUE, True)
    _text(draw, (55, y + 28), _team_name(match, batting_side), 22, WHITE, True)

    # Score right
    _text(draw, (WIDTH - 50, y + 29), f"{runs}/{wickets}  ({_overs(balls)} ov)", 26, WHITE, True, anchor="rm")


def _draw_batting_section(draw, match, inn, batting_side, y):
    batters = _current_batters(match, inn)

    # Section header
    _text(draw, (40, y + 8), f"BATTING  •  {_team_name(match, batting_side)}", 14, MUTED, True)

    # Column headers
    headers = ["", "", "R", "B", "4s", "6s", "SR"]
    col_x = [40, 280, 620, 700, 780, 860, 940]
    for i, h in enumerate(headers):
        if h:
            _text(draw, (col_x[i], y + 32), h, 13, MUTED, True)

    row_h = 44
    start_y = y + 52

    for idx, b in enumerate(batters):
        ry = start_y + idx * row_h

        # Alternating / highlight background
        if b.get("role") == "STRIKER":
            draw.rectangle((30, ry, WIDTH - 30, ry + row_h), fill=(25, 18, 45))
            # Pink left accent
            draw.rectangle((30, ry, 36, ry + row_h), fill=PINK)
        elif b.get("role") == "NON-STRIKER":
            draw.rectangle((30, ry, WIDTH - 30, ry + row_h), fill=(18, 28, 55))
            draw.rectangle((30, ry, 36, ry + row_h), fill=BLUE)
        else:
            if idx % 2 == 0:
                draw.rectangle((30, ry, WIDTH - 30, ry + row_h), fill=(16, 22, 42))

        # Name
        name_color = WHITE
        if b.get("role") == "STRIKER":
            name_color = PINK
        _fit_text(draw, (48, ry + 12), b["name"], 220, 18, 13, fill=name_color, bold=True)

        # Role / badge
        if b.get("role") == "NON-STRIKER":
            _text(draw, (300, ry + 14), "NON-STRIKER", 13, BLUE, True)
        elif b.get("role") == "STRIKER":
            if b.get("badge"):
                _text(draw, (280, ry + 14), "★ TOP", 13, YELLOW, True)
            _text(draw, (360, ry + 14), "STRIKER", 13, PINK, True)
        elif b.get("role") == "OUT":
            _text(draw, (300, ry + 14), "OUT", 13, RED, True)

        # Stats
        sr = int(b["runs"] * 100 / b["balls"]) if b["balls"] else 0
        _text(draw, (col_x[2], ry + 12), str(b["runs"]), 18, WHITE, True)
        _text(draw, (col_x[3], ry + 12), str(b["balls"]), 18, MUTED, True)
        _text(draw, (col_x[4], ry + 12), str(b["fours"]), 18, MUTED, True)
        _text(draw, (col_x[5], ry + 12), str(b["sixes"]), 18, MUTED, True)
        _text(draw, (col_x[6], ry + 12), str(sr), 18, WHITE, True)

    return start_y + len(batters) * row_h + 10


def _draw_bowling_section(draw, match, inn, bowling_side, y):
    bowlers = _current_bowlers(match, inn)

    # Section header
    _text(draw, (40, y + 8), f"BOWLING  •  {_team_name(match, bowling_side)}", 14, MUTED, True)

    # Column headers
    col_x = [40, 280, 620, 720, 820, 920]
    headers = ["", "", "O", "R", "W", "ECO"]
    for i, h in enumerate(headers):
        if h:
            _text(draw, (col_x[i], y + 32), h, 13, MUTED, True)

    row_h = 44
    start_y = y + 52

    for idx, b in enumerate(bowlers):
        ry = start_y + idx * row_h

        if b.get("role") == "BOWLING":
            draw.rectangle((30, ry, WIDTH - 30, ry + row_h), fill=(30, 15, 40))
            draw.rectangle((30, ry, 36, ry + row_h), fill=PINK)
        else:
            if idx % 2 == 0:
                draw.rectangle((30, ry, WIDTH - 30, ry + row_h), fill=(16, 22, 42))

        # Name
        name_color = PINK if b.get("role") == "BOWLING" else WHITE
        _fit_text(draw, (48, ry + 12), b["name"], 220, 18, 13, fill=name_color, bold=True)

        # Role / badge
        if b.get("role") == "BOWLING":
            if b.get("badge"):
                _text(draw, (280, ry + 14), "★ BEST", 13, YELLOW, True)
            _text(draw, (360, ry + 14), "BOWLING", 13, PINK, True)

        # Stats
        _text(draw, (col_x[2], ry + 12), b["overs"], 18, WHITE, True)
        _text(draw, (col_x[3], ry + 12), str(b["runs"]), 18, MUTED, True)

        wicket_color = RED if b["wickets"] > 0 else MUTED
        _text(draw, (col_x[4], ry + 12), str(b["wickets"]), 18, wicket_color, True)
        _text(draw, (col_x[5], ry + 12), b["economy"], 18, WHITE, True)

    return start_y + len(bowlers) * row_h + 10


def _draw_footer(draw, y):
    draw.line((40, y, WIDTH - 40, y), fill=BLUE, width=2)
    _text(draw, (WIDTH // 2, y + 18),
          "CRICKET RIVALRY  •  PLAY. COMPETE. DOMINATE.", 15, MUTED, True, anchor="mm")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def render_scorecard(match: dict, inn: dict) -> bytes:
    batting_side = inn.get("batting", "A")
    bowling_side = inn.get("bowling", "B" if batting_side == "A" else "A")

    balls = int(inn.get("legal_balls", 0) or 0)
    over_text = f"AFTER {_overs(balls)} OVERS"

    try:
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        date_label = now.strftime("%d %b %Y\n%I:%M %p IST")
    except Exception:
        date_label = datetime.now().strftime("%d %b %Y")

    # Dynamic height
    batters = _current_batters(match, inn)
    bowlers = _current_bowlers(match, inn)
    height = 280 + 70 + (len(batters) + 1) * 44 + 40 + (len(bowlers) + 1) * 44 + 60

    img = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(img)

    # Header
    _draw_header(draw, WIDTH, over_text, date_label)

    # Top cards
    _draw_top_cards(draw, match, inn, batting_side, bowling_side)

    # Live bar
    live_y = 250
    _draw_live_bar(draw, match, inn, batting_side, live_y)

    # Batting section
    bat_y = live_y + 70
    after_bat = _draw_batting_section(draw, match, inn, batting_side, bat_y)

    # Bowling section
    after_bowl = _draw_bowling_section(draw, match, inn, bowling_side, after_bat + 10)

    # Footer
    _draw_footer(draw, after_bowl + 15)

    output = BytesIO()
    img.save(output, format="PNG", optimize=True)
    return output.getvalue()


async def send_over_scorecard(message, match: dict, inn: dict):
    """Send the image after end of over."""
    try:
        from aiogram.types import BufferedInputFile

        image_bytes = await asyncio.to_thread(render_scorecard, match, inn)
        over_number = int(inn.get("legal_balls", 0) or 0) // 6
        photo = BufferedInputFile(
            image_bytes,
            filename=f"tcr_live_over_{over_number}.png",
        )
        await message.answer_photo(
            photo=photo,
            caption=f"🏏 LIVE SCORECARD — After {over_number}.0 Overs",
        )
    except Exception as exc:
        print(f"TCR scorecard image failed: {exc}")


# ---------------------------------------------------------------------------
# Local preview
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    sample_match = {
        "teams": {
            "A": {
                "name": "Team A",
                "members": [
                    {"user_id": 1, "name": "Mithra"},
                    {"user_id": 2, "name": "SRI ♥"},
                    {"user_id": 3, "name": "Destroyer"},
                    {"user_id": 4, "name": "Player4"},
                ],
            },
            "B": {
                "name": "Team B",
                "members": [
                    {"user_id": 11, "name": "Lost Soul"},
                    {"user_id": 12, "name": "Venus"},
                    {"user_id": 13, "name": "Bowler3"},
                ],
            },
        },
        "settings": {"overs": 4, "wickets": 10},
        "current": {
            "striker_id": 2,
            "non_striker_id": 1,
            "bowler_id": 11,
        },
        "innings": [
            {
                "number": 1,
                "batting": "A",
                "bowling": "B",
                "runs": 44,
                "wickets": 3,
                "legal_balls": 18,
                "extras": {"wides": 2, "no_balls": 1, "byes": 1, "leg_byes": 0},
                "batters": {
                    "1": {"name": "Mithra", "runs": 6, "balls": 4, "fours": 0, "sixes": 0, "out": False},
                    "2": {"name": "SRI ♥", "runs": 19, "balls": 8, "fours": 1, "sixes": 1, "out": False},
                    "3": {"name": "Destroyer", "runs": 15, "balls": 5, "fours": 0, "sixes": 1, "out": True},
                },
                "bowlers": {
                    "11": {"name": "Lost Soul", "legal_balls": 6, "runs": 5, "wickets": 2},
                    "12": {"name": "Venus", "legal_balls": 3, "runs": 16, "wickets": 1},
                },
            }
        ],
        "current_innings": 1,
    }

    inn = sample_match["innings"][0]
    data = render_scorecard(sample_match, inn)
    with open("tcr_live_scorecard.png", "wb") as f:
        f.write(data)
    print("✅ Preview saved → tcr_live_scorecard.png")
