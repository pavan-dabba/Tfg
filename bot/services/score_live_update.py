"""TFG Cricket Rivalry - Dynamic Live Scorecard Renderer."""

from io import BytesIO
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]

FONT_BOLD = ROOT / "fonts" / "Roboto-Bold.ttf"
FONT_REG = ROOT / "fonts" / "Roboto-Regular.ttf"

BG = (5, 10, 29)
PANEL = (8, 17, 43)
WHITE = (245, 248, 255)
MUTED = (169, 185, 220)
BLUE = (0, 155, 255)
PURPLE = (183, 55, 255)
YELLOW = (255, 210, 35)
GREEN = (50, 220, 150)
RED = (255, 75, 95)


def _font(size, bold=False):
    path = FONT_BOLD if bold else FONT_REG
    try:
        return ImageFont.truetype(str(path), size)
    except Exception:
        return ImageFont.load_default()


def _text(draw, xy, value, size=20, color=WHITE, bold=False):
    draw.text(
        xy,
        str(value),
        font=_font(size, bold),
        fill=color
    )


def _box(draw, xy, outline=BLUE, fill=PANEL, radius=14, width=2):
    draw.rounded_rectangle(
        xy,
        radius=radius,
        fill=fill,
        outline=outline,
        width=width
    )


def _get(data, *keys, default=None):
    for key in keys:
        if isinstance(data, dict) and key in data:
            return data[key]
    return default


def _player_name(player):
    if isinstance(player, dict):
        return str(
            player.get("name")
            or player.get("full_name")
            or player.get("username")
            or player.get("user_id")
            or "Player"
        )
    return str(player)


def _players(team):
    if isinstance(team, dict):
        return (
            team.get("members")
            or team.get("players")
            or team.get("roster")
            or []
        )
    return team if isinstance(team, list) else []


def _overs(innings):
    balls = int(
        _get(
            innings,
            "legal_balls",
            "balls",
            "total_balls",
            default=0
        ) or 0
    )
    return f"{balls // 6}.{balls % 6}"


def _player_status(player, current, batting=True):
    if not isinstance(player, dict):
        return "PLAYER"

    user_id = player.get("user_id") or player.get("id")

    if batting:
        if player.get("out"):
            return "OUT"
        if user_id == current.get("striker_id"):
            return "STRIKER"
        if user_id == current.get("non_striker_id"):
            return "NON-STRIKER"
        if player.get("runs") is not None:
            return "BATTED"
        return "DNB"

    if user_id == current.get("bowler_id"):
        return "BOWLING"
    return "WAITING"


def _draw_team_players(
    draw,
    players,
    x,
    y,
    width,
    current,
    batting=True
):
    row_height = 30

    for index, player in enumerate(players):
        py = y + index * row_height

        if isinstance(player, dict):
            name = _player_name(player)
            status = _player_status(player, current, batting)

            if batting:
                runs = player.get("runs", 0)
                balls = player.get("balls", 0)
                detail = f"{runs} ({balls})"
            else:
                overs = player.get("overs", 0)
                wickets = player.get("wickets", 0)
                runs = player.get("runs_conceded", 0)
                detail = f"{overs}  {runs}/{wickets}"
        else:
            name = _player_name(player)
            status = "PLAYER"
            detail = ""

        if status in ("OUT",):
            status_color = RED
        elif status in ("STRIKER", "BOWLING"):
            status_color = YELLOW
        else:
            status_color = MUTED

        _text(draw, (x + 12, py), name[:18], 15, WHITE, True)
        _text(draw, (x + 12, py + 16), status, 10, status_color)
        _text(
            draw,
            (x + width - 90, py + 5),
            detail,
            13,
            WHITE
        )


def _win_percentages(match, innings):
    result = (
        match.get("final_result")
        or match.get("result")
        or {}
    )

    if match.get("status") in ("completed", "ended"):
        winner = (
            result.get("winner")
            if isinstance(result, dict)
            else None
        )

        team_a = match.get("teams", {}).get("A", {})
        team_b = match.get("teams", {}).get("B", {})

        winner_id = (
            winner.get("id")
            if isinstance(winner, dict)
            else winner
        )

        a_id = team_a.get("id") if isinstance(team_a, dict) else None
        b_id = team_b.get("id") if isinstance(team_b, dict) else None

        if winner_id is not None and winner_id == a_id:
            return 100, 0
        if winner_id is not None and winner_id == b_id:
            return 0, 100

    if int(match.get("current_innings", 1) or 1) == 1:
        return 0, 0

    target = int(innings.get("target", 0) or 0)
    runs = int(innings.get("runs", 0) or 0)
    wickets = int(innings.get("wickets", 0) or 0)

    total_overs = int(
        match.get("settings", {}).get("overs", 0) or 0
    )
    balls = int(innings.get("legal_balls", 0) or 0)

    remaining_runs = max(target - runs, 0)
    remaining_balls = max(total_overs * 6 - balls, 0)
    remaining_wickets = max(
        int(match.get("settings", {}).get("wickets", 10) or 10)
        - wickets,
        0
    )

    if target and remaining_runs == 0:
        return 0, 100

    if remaining_balls <= 0 or remaining_wickets <= 0:
        return 100, 0

    required_rate = remaining_runs / max(remaining_balls, 1)
    wicket_factor = remaining_wickets / 10
    chance = 100 / (1 + (required_rate / 1.5) ** 1.5)

    chance *= wicket_factor
    chance = max(1, min(99, round(chance)))

    return 100 - chance, chance


def render_live_scorecard(match, innings):
    teams = match.get("teams", {})
    team_a = teams.get("A", {})
    team_b = teams.get("B", {})

    players_a = _players(team_a)
    players_b = _players(team_b)

    current = match.get("current", {}) or {}

    current_innings = int(
        match.get("current_innings", 1) or 1
    )

    batting_side = innings.get("batting")
    bowling_side = innings.get("bowling")

    if batting_side not in ("A", "B"):
        batting_side = "A" if current_innings == 1 else "B"

    if bowling_side not in ("A", "B"):
        bowling_side = "B" if batting_side == "A" else "A"

    batting_players = players_a if batting_side == "A" else players_b
    bowling_players = players_b if batting_side == "A" else players_a

    batting_name = (
        team_a.get("name", "TEAM A")
        if batting_side == "A"
        else team_b.get("name", "TEAM B")
    )
    bowling_name = (
        team_b.get("name", "TEAM B")
        if batting_side == "A"
        else team_a.get("name", "TEAM A")
    )

    max_rows = max(
        len(players_a),
        len(players_b),
        1
    )

    row_height = 30
    height = 330 + max_rows * row_height

    width = 1100
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)

    # HEADER
    _text(draw, (35, 22), "TFG CRICKET RIVALRY", 30, WHITE, True)
    _text(draw, (35, 62), "LIVE SCORECARD", 19, YELLOW, True)

    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    date_text = now.strftime("%d %b %Y | %I:%M %p").upper()

    date_width = draw.textbbox(
        (0, 0),
        date_text,
        font=_font(15, True)
    )[2]

    _text(
        draw,
        (width - date_width - 35, 35),
        date_text,
        15,
        MUTED,
        True
    )

    # TEAM SCORE PANELS
    _box(draw, (30, 100, 535, 210), BLUE)
    _box(draw, (565, 100, 1070, 210), PURPLE)

    score_a = match.get("team_a_score", {})
    score_b = match.get("team_b_score", {})

    _text(draw, (55, 115), team_a.get("name", "TEAM A"), 20, BLUE, True)
    _text(
        draw,
        (55, 150),
        f"{score_a.get('runs', 0)}/{score_a.get('wickets', 0)}",
        34,
        WHITE,
        True
    )
    _text(draw, (55, 190), f"Overs: {_overs(score_a)}", 14, MUTED)

    _text(draw, (590, 115), team_b.get("name", "TEAM B"), 20, PURPLE, True)
    _text(
        draw,
        (590, 150),
        f"{score_b.get('runs', 0)}/{score_b.get('wickets', 0)}",
        34,
        WHITE,
        True
    )
    _text(draw, (590, 190), f"Overs: {_overs(score_b)}", 14, MUTED)

    # BATTING AND BOWLING PLAYER PANELS
    panel_top = 230
    panel_bottom = height - 90

    _box(draw, (30, panel_top, 535, panel_bottom), BLUE)
    _box(draw, (565, panel_top, 1070, panel_bottom), PURPLE)

    _text(draw, (50, panel_top + 12), f"BATTING - {batting_name}", 18, YELLOW, True)
    _text(draw, (585, panel_top + 12), f"BOWLING - {bowling_name}", 18, YELLOW, True)

    _draw_team_players(
        draw,
        batting_players,
        45,
        panel_top + 48,
        475,
        current,
        True
    )

    _draw_team_players(
        draw,
        bowling_players,
        580,
        panel_top + 48,
        475,
        current,
        False
    )

    # WIN PERCENTAGE
    percent_a, percent_b = _win_percentages(match, innings)

    bottom_y = height - 75

    _box(draw, (30, bottom_y, 535, height - 20), BLUE)
    _box(draw, (565, bottom_y, 1070, height - 20), PURPLE)

    _text(draw, (55, bottom_y + 10), "TEAM A WIN CHANCE", 14, MUTED, True)
    _text(draw, (430, bottom_y + 5), f"{percent_a:02d}%", 28, YELLOW, True)

    _text(draw, (590, bottom_y + 10), "TEAM B WIN CHANCE", 14, MUTED, True)
    _text(draw, (965, bottom_y + 5), f"{percent_b:02d}%", 28, YELLOW, True)

    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)

    return output
