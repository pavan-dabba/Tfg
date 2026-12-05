"""
TCR Premium Live Scorecard Image Generator
Matches the exact design from the provided screenshot.
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageFilter

# ---------------------------------------------------------------------------
# Canvas & Theme
# ---------------------------------------------------------------------------

WIDTH = 1600
BG = (6, 8, 18)
PANEL_DARK = (12, 16, 28)
PANEL = (18, 24, 40)
PANEL_ALT = (24, 32, 52)
WHITE = (245, 248, 255)
MUTED = (150, 165, 190)
GRID = (45, 58, 82)
RED = (255, 45, 70)
RED_DARK = (180, 20, 40)
BLUE = (0, 150, 255)
BLUE_DARK = (0, 90, 180)
YELLOW = (255, 210, 40)
GREEN = (40, 220, 120)
PURPLE = (160, 70, 255)
CYAN = (0, 220, 255)
ORANGE = (255, 140, 40)

FONT_REGULAR = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]
FONT_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]


def _font(size: int, bold: bool = False):
    paths = FONT_BOLD if bold else FONT_REGULAR
    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size=max(10, int(size)))
    return ImageFont.load_default()


def _text(draw, xy, value, size=22, fill=WHITE, bold=False, anchor=None):
    draw.text(xy, str(value), font=_font(size, bold), fill=fill, anchor=anchor)


def _fit_font(draw, value, max_width, size=22, minimum=12, bold=False):
    value = str(value)
    for current in range(int(size), int(minimum) - 1, -1):
        candidate = _font(current, bold)
        bbox = draw.textbbox((0, 0), value, font=candidate)
        if bbox[2] - bbox[0] <= max_width:
            return candidate
    return _font(minimum, bold)


def _fit_text(draw, xy, value, max_width, size=22, minimum=12,
              fill=WHITE, bold=False, anchor=None):
    draw.text(
        xy, str(value),
        font=_fit_font(draw, value, max_width, size, minimum, bold),
        fill=fill, anchor=anchor,
    )


def _rounded(draw, xy, fill, outline=None, radius=18, width=2):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def _gradient_rect(img, xy, color1, color2, vertical=True):
    """Simple vertical/horizontal gradient fill."""
    x1, y1, x2, y2 = xy
    w, h = x2 - x1, y2 - y1
    if w <= 0 or h <= 0:
        return
    gradient = Image.new("RGB", (w, h), color1)
    draw = ImageDraw.Draw(gradient)
    steps = h if vertical else w
    for i in range(steps):
        ratio = i / max(1, steps - 1)
        r = int(color1[0] + (color2[0] - color1[0]) * ratio)
        g = int(color1[1] + (color2[1] - color1[1]) * ratio)
        b = int(color1[2] + (color2[2] - color1[2]) * ratio)
        if vertical:
            draw.line([(0, i), (w, i)], fill=(r, g, b))
        else:
            draw.line([(i, 0), (i, h)], fill=(r, g, b))
    img.paste(gradient, (x1, y1))


def _overs(legal_balls):
    balls = max(0, int(legal_balls or 0))
    return f"{balls // 6}.{balls % 6}"


def _rate(runs, balls):
    balls = int(balls or 0)
    return (int(runs or 0) * 6.0 / balls) if balls else 0.0


def _extras(inn):
    return inn.get("extras", {}) or {}


def _extras_total(inn):
    return sum(int(v or 0) for v in _extras(inn).values())


def _team_name(match, side):
    return (match.get("teams", {}).get(side, {}) or {}).get("name") or f"TEAM {side}"


def _roster(match, side):
    return (match.get("teams", {}).get(side, {}) or {}).get("members", []) or []


def _team_innings(match, side):
    for item in reversed(match.get("innings", []) or []):
        if item.get("batting") == side:
            return item
    return None


# ---------------------------------------------------------------------------
# Win estimate
# ---------------------------------------------------------------------------

def _estimate_win(match, inn):
    if int(inn.get("number", 1) or 1) != 2 or inn.get("target") is None:
        return 50, 50

    target = int(inn.get("target", 0) or 0)
    runs = int(inn.get("runs", 0) or 0)
    balls = int(inn.get("legal_balls", 0) or 0)
    overs_limit = int(match.get("settings", {}).get("overs", 20) or 20)
    balls_left = max(0, overs_limit * 6 - balls)
    runs_needed = max(0, target - runs)

    batting_side = inn.get("batting", "A")
    configured_wickets = match.get("settings", {}).get("wickets", 10)
    if configured_wickets == "auto":
        max_wickets = max(1, len(_roster(match, batting_side)) - 1)
    else:
        max_wickets = max(1, int(configured_wickets or 10))

    wickets_left = max(0, max_wickets - int(inn.get("wickets", 0) or 0))

    if runs_needed <= 0:
        batting_pct = 99
    elif balls_left <= 0 or wickets_left <= 0:
        batting_pct = 1
    else:
        required_rate = runs_needed * 6.0 / balls_left
        current_rate = _rate(runs, balls)
        wicket_factor = wickets_left / max_wickets
        rate_factor = current_rate / max(required_rate, 0.5)
        strength = (rate_factor - 1.0) * 1.15 + (wicket_factor - 0.5) * 1.1
        batting_pct = int(round(100 / (1 + math.exp(-max(-8, min(8, strength))))))
        batting_pct = max(2, min(98, batting_pct))

    bowling_pct = 100 - batting_pct
    return (batting_pct, bowling_pct) if batting_side == "A" else (bowling_pct, batting_pct)


# ---------------------------------------------------------------------------
# Player rows
# ---------------------------------------------------------------------------

def _batting_rows(match, inn, max_show=8):
    side = inn.get("batting", "A")
    stats = inn.get("batters", {}) or {}
    rows = []
    members = _roster(match, side)

    for index, member in enumerate(members[:max_show], 1):
        uid = str(member.get("user_id", ""))
        item = stats.get(uid) or stats.get(str(member.get("user_id")))
        name = (item or {}).get("name") or member.get("name", "Player")

        if item is None:
            rows.append((index, name, "0 (0)", "0 / 0", "-", "DNB", MUTED))
            continue

        runs = int(item.get("runs", 0) or 0)
        balls = int(item.get("balls", 0) or 0)
        fours = int(item.get("fours", 0) or 0)
        sixes = int(item.get("sixes", 0) or 0)
        sr = runs * 100.0 / balls if balls else 0.0
        out = bool(item.get("out", False))

        if out:
            status, color = "OUT", RED
        elif balls > 0 or runs > 0:
            status, color = "NOT OUT", GREEN
        else:
            status, color = "DNB", MUTED

        rows.append((
            index, name,
            f"{runs} ({balls})",
            f"{fours} / {sixes}",
            f"{sr:.2f}" if balls else "-",
            status, color,
        ))

    remaining = max(0, len(members) - max_show)
    return rows, remaining


def _bowling_rows(match, inn, max_show=7):
    side = inn.get("bowling", "B" if inn.get("batting") == "A" else "A")
    stats = inn.get("bowlers", {}) or {}
    rows = []
    members = _roster(match, side)

    for index, member in enumerate(members[:max_show], 1):
        uid = str(member.get("user_id", ""))
        item = stats.get(uid) or stats.get(str(member.get("user_id")))
        name = (item or {}).get("name") or member.get("name", "Bowler")

        if item is None:
            rows.append((index, name, "—", "—", MUTED))
            continue

        balls = int(item.get("legal_balls", 0) or 0)
        runs = int(item.get("runs", 0) or 0)
        wickets = int(item.get("wickets", 0) or 0)
        economy = runs * 6.0 / balls if balls else 0.0
        figures = f"{_overs(balls)} - {runs} - {wickets}"
        rows.append((
            index, name, figures,
            f"{economy:.2f}" if balls else "—",
            WHITE,
        ))

    remaining = max(0, len(members) - max_show)
    return rows, remaining


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------

def _draw_header(img, draw, width):
    # Top dark bar
    draw.rectangle((0, 0, width, 110), fill=(8, 10, 22))

    # TCR BOT logo area (left)
    # Red glow circle for ball
    draw.ellipse((28, 18, 78, 68), fill=(180, 30, 40))
    draw.ellipse((33, 23, 73, 63), fill=(255, 50, 60))
    # Simple cricket ball lines
    draw.arc((38, 28, 68, 58), 200, 340, fill=WHITE, width=2)
    draw.arc((38, 28, 68, 58), 20, 160, fill=WHITE, width=2)

    _text(draw, (90, 18), "TCR", 42, WHITE, True)
    _text(draw, (90, 58), "BOT", 22, YELLOW, True)

    # Telugu subtitle under logo (approximate)
    _text(draw, (28, 78), "తెలుగు క్రికెట్ రైవల్రీ", 14, MUTED)

    # Main title
    _text(draw, (320, 22), "TELUGU CRICKET", 36, WHITE, True)
    _text(draw, (620, 22), "RIVALRY", 36, YELLOW, True)
    _text(draw, (420, 68), "L I V E   S C O R E C A R D", 16, MUTED, True)

    # LIVE badge
    _rounded(draw, (1380, 22, 1550, 62), (160, 20, 40), RED, 20, 2)
    _text(draw, (1465, 42), "● LIVE", 20, WHITE, True, anchor="mm")

    # Date
    try:
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        date_label = now.strftime("%d %b %Y  |  %I:%M %p IST")
    except Exception:
        date_label = datetime.now().strftime("%d %b %Y")
    _text(draw, (1390, 78), date_label, 13, MUTED, True)

    # Separator line
    draw.line((30, 108, width - 30, 108), fill=GRID, width=2)


def _draw_score_card(draw, x, y, w, h, side, team_name, innings, accent, target=None, is_chasing=False):
    # Outer glow border
    _rounded(draw, (x - 2, y - 2, x + w + 2, y + h + 2), None, accent, 20, 3)
    _rounded(draw, (x, y, x + w, y + h), PANEL_DARK, accent, 18, 2)

    # Header bar with team name
    header_h = 48
    _rounded(draw, (x + 4, y + 4, x + w - 4, y + header_h), accent, radius=14, width=0)
    # Shield icon
    shield_x = x + 18
    draw.polygon([
        (shield_x, y + 12),
        (shield_x + 22, y + 12),
        (shield_x + 22, y + 32),
        (shield_x + 11, y + 40),
        (shield_x, y + 32),
    ], fill=WHITE)
    _text(draw, (shield_x + 11, y + 24), side, 14, accent, True, anchor="mm")

    _text(draw, (x + 52, y + 14), team_name.upper(), 22, WHITE, True)

    if innings is None:
        _text(draw, (x + 30, y + 100), "YET TO BAT", 36, MUTED, True)
        if target is not None:
            _text(draw, (x + 30, y + 160), f"TARGET  {target}", 22, YELLOW, True)
        return

    runs = int(innings.get("runs", 0) or 0)
    wickets = int(innings.get("wickets", 0) or 0)
    balls = int(innings.get("legal_balls", 0) or 0)
    extras = _extras_total(innings)

    # Big score
    _text(draw, (x + 28, y + 70), f"{runs}/{wickets}", 72, WHITE, True)

    # Overs + Extras
    _text(draw, (x + 28, y + 155), f"{_overs(balls)} OVERS", 18, MUTED, True)
    _text(draw, (x + w - 28, y + 155), f"EXTRAS: {extras}", 18, YELLOW, True, anchor="ra")

    # Bottom metric boxes
    box_y = y + h - 58
    box_h = 46
    gap = 8
    box_w = (w - 24 - 2 * gap) // 3

    metrics = [("CRR", f"{_rate(runs, balls):.2f}")]

    if target is not None and is_chasing:
        overs_limit = int(innings.get("overs_limit", 20) or 20)
        balls_left = max(0, overs_limit * 6 - balls)
        needed = max(0, int(target) - runs)
        rrr = needed * 6.0 / balls_left if balls_left else 0.0
        metrics.append(("REQ. RUN RATE", f"{rrr:.2f}"))
        metrics.append(("TARGET", str(target)))
    elif target is not None:
        metrics.append(("REQ. RUN RATE", "-"))
        metrics.append(("TARGET", str(target)))
    else:
        metrics.append(("WICKETS", str(wickets)))
        metrics.append(("BALLS", str(balls)))

    for i, (label, value) in enumerate(metrics):
        bx = x + 12 + i * (box_w + gap)
        _rounded(draw, (bx, box_y, bx + box_w, box_y + box_h), PANEL_ALT, radius=10, width=0)
        _text(draw, (bx + box_w // 2, box_y + 6), label, 11, MUTED, True, anchor="mt")
        value_color = YELLOW if i == 2 or "RATE" in label else WHITE
        _fit_text(draw, (bx + box_w // 2, box_y + 24), value, box_w - 10, 20, 14,
                  fill=value_color, bold=True, anchor="mt")


def _draw_table(draw, x, y, w, h, title, headers, rows, remaining_text, accent, is_bowling=False):
    _rounded(draw, (x, y, x + w, y + h), PANEL_DARK, accent, 16, 2)

    # Title bar
    title_h = 42
    _rounded(draw, (x + 3, y + 3, x + w - 3, y + title_h), accent, radius=12, width=0)
    icon = "🏏" if not is_bowling else "⚾"
    _text(draw, (x + 18, y + 10), f"{title}", 18, WHITE, True)

    # Header row
    header_y = y + title_h + 6
    header_h = 32
    col_weights = [50, 280, 140, 120, 110, 130] if not is_bowling else [50, 320, 200, 140]
    total_w = sum(col_weights)
    scale = (w - 24) / total_w
    widths = [int(c * scale) for c in col_weights]
    widths[-1] = (w - 24) - sum(widths[:-1])

    starts = [x + 12]
    for ww in widths[:-1]:
        starts.append(starts[-1] + ww)

    for i, label in enumerate(headers):
        _text(draw, (starts[i] + 6, header_y + 6), label, 13, MUTED, True)

    # Rows
    row_h = 36
    for idx, row in enumerate(rows):
        ry = header_y + header_h + idx * row_h
        if idx % 2 == 0:
            draw.rectangle((x + 8, ry, x + w - 8, ry + row_h), fill=(14, 18, 32))

        for col, value in enumerate(row[:-1] if not is_bowling else row[:-1]):
            color = WHITE
            if not is_bowling:
                if col == 5:  # STATUS
                    color = row[-1]
                elif col == 0:
                    color = YELLOW
            else:
                if col == 0:
                    color = YELLOW

            size = 16 if col == 1 else 15
            _fit_text(draw, (starts[col] + 6, ry + 8), value, widths[col] - 12,
                      size, 11, fill=color, bold=(col in (0, 1) or (not is_bowling and col == 5)))

    # Remaining players note
    if remaining_text:
        note_y = y + h - 28
        _text(draw, (x + w // 2, note_y), remaining_text, 13, MUTED, True, anchor="mt")


def _draw_bottom_cards(draw, x, y, w, inn, match):
    card_h = 140
    gap = 14
    widths = [int(w * 0.28), int(w * 0.22), int(w * 0.20), int(w * 0.30)]
    widths[-1] = w - sum(widths[:-1]) - gap * 3

    titles = ["FALL OF WICKETS", "PARTNERSHIP", "EXTRAS", "WIN PREDICTION"]
    accents = [PURPLE, (80, 160, 255), YELLOW, (180, 60, 255)]
    icons = ["iii", "🤝", "+", "📊"]

    xs = [x]
    for i in range(3):
        xs.append(xs[-1] + widths[i] + gap)

    for i in range(4):
        _rounded(draw, (xs[i], y, xs[i] + widths[i], y + card_h), PANEL_DARK, accents[i], 14, 2)
        # Title
        _rounded(draw, (xs[i] + 3, y + 3, xs[i] + widths[i] - 3, y + 36), accents[i], radius=10, width=0)
        _text(draw, (xs[i] + 14, y + 10), titles[i], 13, WHITE, True)

    # 1. Fall of Wickets
    fow = (inn.get("fall_of_wickets", []) or [])[-5:]
    if not fow:
        _text(draw, (xs[0] + 16, y + 70), "No wickets yet", 16, MUTED)
    else:
        # Mini header
        _text(draw, (xs[0] + 12, y + 48), "#  WICKET   BATSMAN          SCORE  OVER", 11, MUTED)
        for idx, w in enumerate(fow[:4]):
            yy = y + 68 + idx * 18
            label = f"{w.get('wicket', idx+1)}.  {w.get('name', 'Batter')[:12]}"
            _fit_text(draw, (xs[0] + 12, yy), label, widths[0] - 110, 13, 10, fill=WHITE, bold=True)
            score_over = f"{w.get('score', 0)}   {w.get('over', '-')}"
            _text(draw, (xs[0] + widths[0] - 14, yy), score_over, 13, YELLOW, True, anchor="ra")

    # 2. Partnership
    partnership = int(inn.get("partnership", 0) or 0)
    partnership_balls = int(inn.get("partnership_balls", 0) or 0)
    _text(draw, (xs[1] + widths[1] // 2, y + 70), f"{partnership} RUNS", 28, YELLOW, True, anchor="mt")
    _text(draw, (xs[1] + widths[1] // 2, y + 105), f"({_overs(partnership_balls)} OV)", 16, WHITE, True, anchor="mt")

    # 3. Extras
    extras = _extras(inn)
    total_ext = _extras_total(inn)
    _text(draw, (xs[2] + widths[2] // 2, y + 65), str(total_ext), 36, YELLOW, True, anchor="mt")
    breakdown = f"NB: {extras.get('no_balls', 0)}  WD: {extras.get('wides', 0)}\nB: {extras.get('byes', 0)}  LB: {extras.get('leg_byes', 0)}"
    _text(draw, (xs[2] + 14, y + 105), breakdown, 12, MUTED, True)

    # 4. Win Prediction
    a_pct, b_pct = _estimate_win(match, inn)
    wx, ww = xs[3], widths[3]
    _text(draw, (wx + 18, y + 52), "TEAM A", 13, MUTED, True)
    _text(draw, (wx + ww - 18, y + 52), "TEAM B", 13, MUTED, True, anchor="ra")
    _text(draw, (wx + 18, y + 72), f"{a_pct}%", 32, RED, True)
    _text(draw, (wx + ww - 18, y + 72), f"{b_pct}%", 32, CYAN, True, anchor="ra")

    # Progress bar
    bar_x, bar_y, bar_w, bar_h = wx + 16, y + 112, ww - 32, 14
    _rounded(draw, (bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), PANEL_ALT, radius=8, width=0)
    split = int(bar_w * a_pct / 100)
    if split > 2:
        draw.rounded_rectangle((bar_x, bar_y, bar_x + split, bar_y + bar_h), radius=8, fill=RED)
    if split < bar_w - 2:
        draw.rounded_rectangle((bar_x + split, bar_y, bar_x + bar_w, bar_y + bar_h), radius=8, fill=CYAN)

    return card_h


# ---------------------------------------------------------------------------
# Main renderer
# ---------------------------------------------------------------------------

def render_scorecard(match: dict, inn: dict) -> bytes:
    batting_side = inn.get("batting", "A")
    bowling_side = inn.get("bowling", "B" if batting_side == "A" else "A")

    batting_rows, bat_remaining = _batting_rows(match, inn, max_show=8)
    bowling_rows, bowl_remaining = _bowling_rows(match, inn, max_show=7)

    # Layout calculations
    header_h = 115
    left_w = 380
    gap = 18
    right_w = WIDTH - left_w - gap * 3
    table_row_h = 36
    bat_table_h = 42 + 38 + len(batting_rows) * table_row_h + 32
    bowl_table_h = 42 + 38 + len(bowling_rows) * table_row_h + 32
    score_card_h = 230

    top_y = header_h + 12
    bottom_cards_h = 150
    height = top_y + score_card_h + 14 + score_card_h + 18 + bottom_cards_h + 50

    img = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(img)

    # Header
    _draw_header(img, draw, WIDTH)

    # Left score cards
    left_x = 20
    current_target = inn.get("target")
    scorecard_inn = dict(inn)
    scorecard_inn["overs_limit"] = int(match.get("settings", {}).get("overs", 20) or 20)

    # Batting team card
    _draw_score_card(
        draw, left_x, top_y, left_w, score_card_h,
        batting_side, _team_name(match, batting_side),
        scorecard_inn, RED, current_target, current_target is not None,
    )

    # Bowling team card
    previous = _team_innings(match, bowling_side)
    if previous is inn:
        previous = None
    _draw_score_card(
        draw, left_x, top_y + score_card_h + 14, left_w, score_card_h,
        bowling_side, _team_name(match, bowling_side),
        previous, BLUE, current_target, False,
    )

    # Right tables
    right_x = left_x + left_w + gap

    bat_note = f"{bat_remaining} more players yet to bat..." if bat_remaining else ""
    _draw_table(
        draw, right_x, top_y, right_w, bat_table_h,
        f"TEAM {batting_side} BATTING",
        ["#", "PLAYER", "R (B)", "4s/6s", "SR", "STATUS"],
        batting_rows, bat_note, RED, is_bowling=False,
    )

    bowl_note = f"{bowl_remaining} more bowlers..." if bowl_remaining else ""
    _draw_table(
        draw, right_x, top_y + bat_table_h + 14, right_w, bowl_table_h,
        f"TEAM {bowling_side} BOWLING",
        ["#", "BOWLER", "O - R - W", "ECO"],
        bowling_rows, bowl_note, BLUE, is_bowling=True,
    )

    # Bottom cards
    bottom_y = top_y + max(score_card_h * 2 + 14, bat_table_h + bowl_table_h + 14) + 16
    _draw_bottom_cards(draw, 20, bottom_y, WIDTH - 40, inn, match)

    # Footer
    footer_y = height - 36
    draw.line((30, footer_y - 8, WIDTH - 30, footer_y - 8), fill=PURPLE, width=2)
    _text(draw, (WIDTH // 2, footer_y + 6),
          "CRICKET RIVALRY  •  PLAY. COMPETE. DOMINATE.", 16, WHITE, True, anchor="mm")

    output = BytesIO()
    img.save(output, format="PNG", optimize=True)
    return output.getvalue()


async def send_over_scorecard(message, match: dict, inn: dict):
    """Send the image after the existing END OF OVER text message."""
    try:
        from aiogram.types import BufferedInputFile

        image_bytes = await asyncio.to_thread(render_scorecard, match, inn)
        over_number = int(inn.get("legal_balls", 0) or 0) // 6
        photo = BufferedInputFile(
            image_bytes,
            filename=f"tcr_end_of_over_{over_number}.png",
        )
        await message.answer_photo(
            photo=photo,
            caption=f"🏏 END OF OVER {over_number}",
        )
    except Exception as exc:
        print(f"TCR scorecard image failed: {exc}")


# ---------------------------------------------------------------------------
# Quick local test (optional)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Dummy data matching the screenshot
    sample_match = {
        "teams": {
            "A": {
                "name": "TEAM A",
                "members": [
                    {"user_id": 1, "name": "Vikram"},
                    {"user_id": 2, "name": "Pavan"},
                    {"user_id": 3, "name": "Rahul"},
                    {"user_id": 4, "name": "Karthik"},
                    {"user_id": 5, "name": "Sandeep"},
                    {"user_id": 6, "name": "Naveen"},
                    {"user_id": 7, "name": "Manoj"},
                    {"user_id": 8, "name": "Ramesh"},
                    {"user_id": 9, "name": "Player9"},
                    {"user_id": 10, "name": "Player10"},
                    {"user_id": 11, "name": "Player11"},
                    {"user_id": 12, "name": "Player12"},
                    {"user_id": 13, "name": "Player13"},
                ],
            },
            "B": {
                "name": "TEAM B",
                "members": [
                    {"user_id": 21, "name": "Deva"},
                    {"user_id": 22, "name": "Rohit"},
                    {"user_id": 23, "name": "Suresh"},
                    {"user_id": 24, "name": "Naveen"},
                    {"user_id": 25, "name": "Karan"},
                    {"user_id": 26, "name": "Ganesh"},
                    {"user_id": 27, "name": "Kumar"},
                    {"user_id": 28, "name": "B8"},
                    {"user_id": 29, "name": "B9"},
                    {"user_id": 30, "name": "B10"},
                    {"user_id": 31, "name": "B11"},
                    {"user_id": 32, "name": "B12"},
                    {"user_id": 33, "name": "B13"},
                ],
            },
        },
        "settings": {"overs": 20, "wickets": 10},
        "innings": [
            {
                "number": 1,
                "batting": "B",
                "bowling": "A",
                "runs": 148,
                "wickets": 7,
                "legal_balls": 120,
                "extras": {"wides": 3, "no_balls": 2, "byes": 1, "leg_byes": 2},
            },
            {
                "number": 2,
                "batting": "A",
                "bowling": "B",
                "runs": 147,
                "wickets": 8,
                "legal_balls": 118,
                "target": 149,
                "extras": {"wides": 2, "no_balls": 1, "byes": 0, "leg_byes": 4},
                "partnership": 38,
                "partnership_balls": 31,
                "fall_of_wickets": [
                    {"wicket": 1, "name": "Vikram", "score": 74, "over": "12.3"},
                ],
                "batters": {
                    "1": {"name": "Vikram", "runs": 45, "balls": 32, "fours": 5, "sixes": 1, "out": True},
                    "2": {"name": "Pavan", "runs": 38, "balls": 28, "fours": 4, "sixes": 1, "out": False},
                    "3": {"name": "Rahul", "runs": 22, "balls": 18, "fours": 2, "sixes": 0, "out": False},
                    "4": {"name": "Karthik", "runs": 12, "balls": 10, "fours": 1, "sixes": 0, "out": False},
                    "5": {"name": "Sandeep", "runs": 8, "balls": 6, "fours": 1, "sixes": 0, "out": False},
                    "6": {"name": "Naveen", "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False},
                    "7": {"name": "Manoj", "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False},
                    "8": {"name": "Ramesh", "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False},
                },
                "bowlers": {
                    "21": {"name": "Deva", "legal_balls": 24, "runs": 28, "wickets": 1},
                    "22": {"name": "Rohit", "legal_balls": 24, "runs": 34, "wickets": 1},
                    "23": {"name": "Suresh", "legal_balls": 24, "runs": 32, "wickets": 1},
                    "24": {"name": "Naveen", "legal_balls": 24, "runs": 26, "wickets": 2},
                    "25": {"name": "Karan", "legal_balls": 24, "runs": 24, "wickets": 1},
                    "26": {"name": "Ganesh", "legal_balls": 24, "runs": 20, "wickets": 1},
                    "27": {"name": "Kumar", "legal_balls": 24, "runs": 18, "wickets": 0},
                },
            },
        ],
        "current_innings": 2,
    }

    inn = sample_match["innings"][1]
    data = render_scorecard(sample_match, inn)
    with open("tcr_scorecard_preview.png", "wb") as f:
        f.write(data)
    print("Preview saved → tcr_scorecard_preview.png")
