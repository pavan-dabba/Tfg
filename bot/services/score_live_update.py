
from io import BytesIO
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape
import math

from PIL import Image, ImageDraw, ImageFont
from aiogram.types import BufferedInputFile, InputMediaPhoto

from bot.db import matches


ROOT = Path(__file__).resolve().parents[2]

FONT_REG = ROOT / "fonts" / "Roboto-Regular.ttf"
FONT_BOLD = ROOT / "fonts" / "Roboto-Bold.ttf"

BG = (8, 8, 13)
PANEL = (31, 32, 34)
WHITE = (245, 245, 245)
MUTED = (165, 165, 170)
GREEN = (75, 220, 100)
RED = (235, 75, 75)
GOLD = (255, 195, 55)
LINE = (235, 235, 235)


def _font(size, bold=False):
    path = FONT_BOLD if bold else FONT_REG
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _draw_text(draw, xy, value, size, fill=WHITE, bold=False, anchor=None):
    draw.text(
        xy,
        str(value),
        font=_font(size, bold),
        fill=fill,
        anchor=anchor
    )


def _team_name(match, side):
    return match.get("teams", {}).get(side, {}).get("name", f"Team {side}")


def _overs(balls):
    balls = int(balls or 0)
    return f"{balls // 6}.{balls % 6}"


def _win_percentages(match, innings):
    result = match.get("final_result") or {}

    if match.get("status") == "ended":
        winner = result.get("winner")
        if winner == "A":
            return 100, 0
        if winner == "B":
            return 0, 100
        return 50, 50

    if int(match.get("current_innings", 1) or 1) < 2:
        return 0, 0

    batting = innings.get("batting", "A")
    bowling = innings.get("bowling", "B")

    target = int(innings.get("target", 0) or 0)
    runs = int(innings.get("runs", 0) or 0)
    wickets = int(innings.get("wickets", 0) or 0)
    legal_balls = int(innings.get("legal_balls", 0) or 0)

    total_overs = int(match.get("settings", {}).get("overs", 20) or 20)
    total_balls = total_overs * 6
    balls_left = max(0, total_balls - legal_balls)
    runs_needed = max(0, target - runs)

    max_wickets = int(match.get("settings", {}).get("wickets", 10) or 10)
    wickets_left = max(0, max_wickets - wickets)

    if runs_needed <= 0:
        batting_chance = 100
    elif balls_left <= 0 or wickets_left <= 0:
        batting_chance = 0
    else:
        required_rate = runs_needed * 6 / max(1, balls_left)
        available_rate = 8.0

        rate_factor = (available_rate - required_rate) / 3.0
        wicket_factor = wickets_left / max(1, max_wickets)

        raw = 50 + (rate_factor * 22) + ((wicket_factor - 0.5) * 25)
        batting_chance = max(1, min(99, round(raw)))

    if batting == "A":
        return batting_chance, 100 - batting_chance

    return 100 - batting_chance, batting_chance


def _caption(match, innings):
    teams = match.get("teams", {})
    lines = [
        "📊 TFG CRICKET RIVALRY — LIVE SCORECARD",
        "",
        f"🏏 {teams.get('A', {}).get('name', 'Team A')}",
        f"⚾ {teams.get('B', {}).get('name', 'Team B')}",
        "",
        "👥 TEAM A PLAYERS:"
    ]

    for player in teams.get("A", {}).get("members", []):
        lines.append(f"• {player.get('name', 'Player')}")

    lines += ["", "👥 TEAM B PLAYERS:"]

    for player in teams.get("B", {}).get("members", []):
        lines.append(f"• {player.get('name', 'Player')}")

    lines += [
        "",
        f"📅 {datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%d %b %Y | %I:%M %p')} IST",
        "🔴 Live score updates"
    ]

    # Telegram photo captions are limited to 1024 characters.
    caption = "\n".join(lines)
    if len(caption) > 1024:
        caption = caption[:1000] + "\n…"

    return caption


def render_live_scorecard(match):
    innings_list = match.get("innings", [])
    current_no = int(match.get("current_innings", 1) or 1)

    innings = (
        innings_list[current_no - 1]
        if innings_list and len(innings_list) >= current_no
        else {}
    )

    teams = match.get("teams", {})
    current = match.get("current") or {}

    batting_side = innings.get("batting", "A")
    bowling_side = innings.get("bowling", "B")

    batting_team = teams.get(batting_side, {})
    bowling_team = teams.get(bowling_side, {})

    batting_members = batting_team.get("members", [])
    bowling_members = bowling_team.get("members", [])

    batters = innings.get("batters") or {}
    bowlers = innings.get("bowlers") or {}

    striker_id = str(current.get("striker_id") or "")
    non_striker_id = str(current.get("non_striker_id") or "")
    bowler_id = str(current.get("bowler_id") or "")

    a_innings = next(
        (i for i in innings_list if i.get("batting") == "A"), {}
    )
    b_innings = next(
        (i for i in innings_list if i.get("batting") == "B"), {}
    )

    a_score = (
        f"{a_innings.get('runs', 0)}/{a_innings.get('wickets', 0)}"
        f" ({_overs(a_innings.get('legal_balls', 0))} ov)"
    )
    b_score = (
        f"{b_innings.get('runs', 0)}/{b_innings.get('wickets', 0)}"
        f" ({_overs(b_innings.get('legal_balls', 0))} ov)"
    )

    a_percent, b_percent = _win_percentages(match, innings)

    # Height grows automatically with both team rosters.
    row_height = 43
    batting_height = max(1, len(batting_members)) * row_height
    bowling_height = max(1, len(bowling_members)) * row_height

    width = 1500
    height = (
        650
        + batting_height
        + bowling_height
    )

    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)

    # Dark patterned background.
    for x in range(0, width, 95):
        draw.arc(
            (x, 0, x + 100, 100),
            0, 300,
            fill=(24, 25, 32),
            width=2
        )

    draw.rounded_rectangle(
        (25, 18, width - 25, height - 18),
        radius=42,
        fill=PANEL
    )

    _draw_text(draw, (75, 42), "TFG Cricket Rivalry", 43, GREEN, True)
    _draw_text(
        draw,
        (width - 75, 48),
        "ADMIN",
        36,
        GREEN,
        True,
        "ra"
    )

    _draw_text(draw, (75, 112), "📊 LIVE SCORECARD", 58, WHITE, True)

    draw.line(
        (70, 195, width - 70, 195),
        fill=LINE,
        width=6
    )

    _draw_text(
        draw,
        (75, 235),
        f"🏏  {batting_team.get('name', 'Team ' + batting_side)}: "
        f"{innings.get('runs', 0)}/{innings.get('wickets', 0)} "
        f"({_overs(innings.get('legal_balls', 0))} ov)",
        43,
        WHITE
    )

    opponent_innings = next(
        (i for i in innings_list if i.get("batting") == bowling_side),
        {}
    )

    _draw_text(
        draw,
        (75, 300),
        f"⚾  {bowling_team.get('name', 'Team ' + bowling_side)}: "
        f"{opponent_innings.get('runs', 0)}/"
        f"{opponent_innings.get('wickets', 0)} "
        f"({_overs(opponent_innings.get('legal_balls', 0))} ov)",
        43,
        WHITE
    )

    y = 385

    _draw_text(draw, (75, y), "🏏 BATTING TEAM", 34, GOLD, True)
    y += 55

    for player in batting_members:
        uid = str(player.get("user_id"))
        stats = batters.get(uid)

        if not stats:
            status = "DNB"
            status_color = MUTED
        elif stats.get("out"):
            status = "OUT"
            status_color = RED
        elif uid == striker_id:
            status = "STRIKER"
            status_color = GREEN
        elif uid == non_striker_id:
            status = "NON-STRIKER"
            status_color = GREEN
        else:
            status = "BATTED"
            status_color = WHITE

        runs = int((stats or {}).get("runs", 0))
        balls = int((stats or {}).get("balls", 0))

        _draw_text(
            draw,
            (95, y),
            player.get("name", "Player"),
            27,
            WHITE
        )
        _draw_text(
            draw,
            (width - 95, y),
            f"{status}   {runs} ({balls})",
            25,
            status_color,
            True,
            "ra"
        )
        y += row_height

    y += 25
    _draw_text(draw, (75, y), "⚾ BOWLING TEAM", 34, GOLD, True)
    y += 55

    for player in bowling_members:
        uid = str(player.get("user_id"))
        stats = bowlers.get(uid)

        if uid == bowler_id:
            status = "CURRENT BOWLER"
            status_color = GREEN
        elif stats:
            status = (
                f"{_overs(stats.get('legal_balls', 0))} ov  "
                f"{stats.get('wickets', 0)} W"
            )
            status_color = WHITE
        else:
            status = "WAITING"
            status_color = MUTED

        _draw_text(
            draw,
            (95, y),
            player.get("name", "Player"),
            27,
            WHITE
        )
        _draw_text(
            draw,
            (width - 95, y),
            status,
            25,
            status_color,
            True,
            "ra"
        )
        y += row_height

    y += 35

    # Two percentage boxes at bottom.
    box_width = 625
    box_y1 = y
    box_y2 = y + 105

    draw.rounded_rectangle(
        (65, box_y1, 65 + box_width, box_y2),
        radius=24,
        fill=(20, 70, 35),
        outline=GREEN,
        width=4
    )
    draw.rounded_rectangle(
        (width - 65 - box_width, box_y1, width - 65, box_y2),
        radius=24,
        fill=(75, 25, 30),
        outline=RED,
        width=4
    )

    _draw_text(
        draw,
        (95, box_y1 + 52),
        f"TEAM A  {a_percent:02d}%",
        39,
        WHITE,
        True,
        "lm"
    )
    _draw_text(
        draw,
        (width - 95, box_y1 + 52),
        f"TEAM B  {b_percent:02d}%",
        39,
        WHITE,
        True,
        "rm"
    )

    footer_y = box_y2 + 35
    _draw_text(
        draw,
        (75, footer_y),
        f"🏆 {_team_name(match, 'A')} vs {_team_name(match, 'B')}",
        35,
        WHITE,
        True
    )

    time_text = datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%d %b %Y | %I:%M %p")

    _draw_text(
        draw,
        (width - 75, footer_y + 5),
        time_text,
        25,
        MUTED,
        False,
        "ra"
    )

    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)

    return output.getvalue()


async def start_live_scorecard(bot, chat_id, match):
    """Send the first live scorecard photo and pin it."""
    image_bytes = render_live_scorecard(match)
    photo = BufferedInputFile(
        image_bytes,
        filename="tfg_live_scorecard.png"
    )

    caption = _caption(
        match,
        match.get("innings", [{}])[-1]
    )

    sent = await bot.send_photo(
        chat_id=chat_id,
        photo=photo,
        caption=escape(caption)
    )

    await bot.pin_chat_message(
        chat_id=chat_id,
        message_id=sent.message_id,
        disable_notification=True
    )

    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "live_score_message_id": sent.message_id,
                "live_score_chat_id": chat_id
            }
        }
    )

    return sent


async def update_live_scorecard(bot, match):
    """Edit the existing pinned scorecard photo."""
    latest = await matches.find_one({"_id": match["_id"]})

    if not latest:
        return

    message_id = latest.get("live_score_message_id")
    chat_id = latest.get("live_score_chat_id", latest.get("chat_id"))

    if not message_id or not chat_id:
        return

    image_bytes = render_live_scorecard(latest)

    photo = BufferedInputFile(
        image_bytes,
        filename="tfg_live_scorecard.png"
    )

    caption = _caption(
        latest,
        latest.get("innings", [{}])[-1]
    )

    try:
        await bot.edit_message_media(
            chat_id=chat_id,
            message_id=message_id,
            media=InputMediaPhoto(
                media=photo,
                caption=escape(caption)
            )
        )
    except Exception as exc:
        print(f"Live scorecard update failed: {exc}")
