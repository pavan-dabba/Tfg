
"""TFG Cricket Rivalry - LIVE SCORECARD IMAGE"""

from io import BytesIO
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[2]

FONT_BOLD = ROOT / "fonts" / "Roboto-Bold.ttf"
FONT_REG = ROOT / "fonts" / "Roboto-Regular.ttf"

# SAME END-OF-OVER SCORECARD THEME
BG = (5, 10, 29)
PANEL = (8, 17, 43)
WHITE = (245, 248, 255)
MUTED = (169, 185, 220)
BLUE = (0, 155, 255)
PURPLE = (183, 55, 255)
YELLOW = (255, 210, 35)
GREEN = (50, 220, 120)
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


def _box(draw, xy, outline=BLUE, fill=PANEL, radius=14, width=3):
    draw.rounded_rectangle(
        xy,
        radius=radius,
        fill=fill,
        outline=outline,
        width=width
    )


def _get(data, *keys, default=None):
    if not isinstance(data, dict):
        return default

    for key in keys:
        value = data.get(key)
        if value is not None:
            return value

    return default


def _team_players(team):
    if isinstance(team, list):
        return team

    if not isinstance(team, dict):
        return []

    return (
        team.get("members")
        or team.get("players")
        or team.get("roster")
        or []
    )


def _name(player):
    if isinstance(player, dict):
        return str(
            player.get("name")
            or player.get("full_name")
            or player.get("username")
            or player.get("user_id")
            or "Player"
        )

    return str(player)


def _uid(player):
    if not isinstance(player, dict):
        return str(player)

    return str(
        player.get("user_id")
        or player.get("id")
        or ""
    )


def _overs(data):
    balls = int(
        _get(
            data,
            "legal_balls",
            "balls",
            "total_balls",
            default=0
        ) or 0
    )

    return f"{balls // 6}.{balls % 6}"


def _score(innings):
    runs = int(_get(innings, "runs", "score", default=0) or 0)
    wickets = int(_get(innings, "wickets", "outs", default=0) or 0)

    return runs, wickets, _overs(innings)


def _batting_status(player, current):
    if not isinstance(player, dict):
        return "DNB"

    uid = _uid(player)

    if player.get("out") or player.get("is_out"):
        return "OUT"

    if uid and uid == str(current.get("striker_id", "")):
        return "STRIKER"

    if uid and uid == str(current.get("non_striker_id", "")):
        return "NON-STRIKER"

    balls = int(player.get("balls", 0) or 0)
    runs = player.get("runs")

    if runs is not None or balls > 0:
        return "BATTED"

    return "DNB"


def _bowling_status(player, current):
    if not isinstance(player, dict):
        return "WAITING"

    uid = _uid(player)

    if uid and uid == str(current.get("bowler_id", "")):
        return "CURRENT BOWLER"

    if player.get("overs") or player.get("balls"):
        return "BOWLED"

    return "WAITING"


def _batting_rows(draw, players, x, y, width, current):
    # TABLE HEADERS
    _text(draw, (x + 10, y), "BATTER", 15, YELLOW, True)

    columns = [
        ("R", 330),
        ("B", 405),
        ("4s", 475),
        ("6s", 540),
        ("SR", 610),
    ]

    for label, offset in columns:
        _text(draw, (x + offset, y), label, 14, WHITE, True)

    y += 34
    draw.line(
        (x, y, x + width, y),
        fill=YELLOW,
        width=3
    )

    y += 12

    for player in players:
        if not isinstance(player, dict):
            player = {"name": _name(player)}

        name = _name(player)
        status = _batting_status(player, current)

        runs = int(player.get("runs", 0) or 0)
        balls = int(player.get("balls", 0) or 0)
        fours = int(player.get("fours", 0) or 0)
        sixes = int(player.get("sixes", 0) or 0)

        sr = (runs / balls * 100) if balls else 0

        status_color = (
            RED if status == "OUT"
            else YELLOW if status in ("STRIKER", "NON-STRIKER")
            else MUTED
        )

        _text(draw, (x + 10, y), name[:18], 14, WHITE, True)
        _text(draw, (x + 10, y + 17), status, 10, status_color)

        _text(draw, (x + 330, y + 3), runs, 14)
        _text(draw, (x + 405, y + 3), balls, 14)
        _text(draw, (x + 475, y + 3), fours, 14)
        _text(draw, (x + 540, y + 3), sixes, 14)
        _text(draw, (x + 610, y + 3), f"{sr:.1f}", 14)

        y += 38


def _bowling_rows(draw, players, x, y, width, current):
    _text(draw, (x + 10, y), "BOWLER", 15, YELLOW, True)

    columns = [
        ("O", 330),
        ("R", 405),
        ("W", 475),
        ("ECO", 550),
    ]

    for label, offset in columns:
        _text(draw, (x + offset, y), label, 14, WHITE, True)

    y += 34
    draw.line(
        (x, y, x + width, y),
        fill=PURPLE,
        width=3
    )

    y += 12

    for player in players:
        if not isinstance(player, dict):
            player = {"name": _name(player)}

        name = _name(player)
        status = _bowling_status(player, current)

        overs = player.get("overs", 0)
        runs = int(
            _get(player, "runs_conceded", "runs", default=0) or 0
        )
        wickets = int(player.get("wickets", 0) or 0)

        balls = int(player.get("balls", 0) or 0)
        if not balls:
            try:
                overs_text = str(overs)
                whole, _, fraction = overs_text.partition(".")
                balls = int(whole) * 6 + int((fraction + "00")[:1] or 0)
            except Exception:
                balls = 0

        economy = (runs / (balls / 6)) if balls else 0

        status_color = (
            YELLOW if status == "CURRENT BOWLER"
            else MUTED
        )

        _text(draw, (x + 10, y), name[:18], 14, WHITE, True)
        _text(draw, (x + 10, y + 17), status, 10, status_color)

        _text(draw, (x + 330, y + 3), overs, 14)
        _text(draw, (x + 405, y + 3), runs, 14)
        _text(draw, (x + 475, y + 3), wickets, 14)
        _text(draw, (x + 550, y + 3), f"{economy:.1f}", 14)

        y += 38


def _win_percentages(match, innings):
    current_innings = int(match.get("current_innings", 1) or 1)

    status = str(match.get("status", "")).lower()

    result = (
        match.get("final_result")
        or match.get("result")
        or {}
    )

    if status in ("completed", "ended", "finished"):
        winner = (
            result.get("winner")
            if isinstance(result, dict)
            else result
        )

        if isinstance(winner, dict):
            winner = winner.get("side") or winner.get("team")

        if str(winner).upper() in ("A", "TEAM A"):
            return 100, 0

        if str(winner).upper() in ("B", "TEAM B"):
            return 0, 100

    if current_innings == 1:
        return 0, 0

    target = int(innings.get("target", 0) or 0)
    runs = int(innings.get("runs", 0) or 0)
    wickets = int(innings.get("wickets", 0) or 0)

    settings = match.get("settings", {}) or {}

    total_overs = int(settings.get("overs", 0) or 0)
    max_wickets = int(settings.get("wickets", 10) or 10)

    balls = int(
        _get(innings, "legal_balls", "balls", default=0) or 0
    )

    remaining_runs = max(target - runs, 0)
    remaining_balls = max(total_overs * 6 - balls, 0)
    remaining_wickets = max(max_wickets - wickets, 0)

    if target and remaining_runs == 0:
        return 0, 100

    if remaining_balls == 0 or remaining_wickets == 0:
        return 100, 0

    required_rate = remaining_runs / max(remaining_balls, 1)

    chance = 100 / (1 + (required_rate / 1.5) ** 1.5)
    chance *= remaining_wickets / max(max_wickets, 1)

    team_b_chance = max(1, min(99, round(chance)))

    return 100 - team_b_chance, team_b_chance


def render_live_scorecard(match, innings):
    teams = match.get("teams", {}) or {}

    team_a = teams.get("A", {}) or {}
    team_b = teams.get("B", {}) or {}

    players_a = _team_players(team_a)
    players_b = _team_players(team_b)

    current = match.get("current", {}) or {}

    current_innings = int(match.get("current_innings", 1) or 1)

    batting_side = innings.get("batting", "A" if current_innings == 1 else "B")
    bowling_side = innings.get("bowling", "B" if batting_side == "A" else "A")

    batting_players = players_a if batting_side == "A" else players_b
    bowling_players = players_b if batting_side == "A" else players_a

    batting_team = team_a if batting_side == "A" else team_b
    bowling_team = team_b if batting_side == "A" else team_a

    batting_name = batting_team.get("name", f"TEAM {batting_side}")
    bowling_name = bowling_team.get("name", f"TEAM {bowling_side}")

    # Team score summaries: use supplied team score dictionaries if available.
    team_a_score = match.get("team_a_score") or {}
    team_b_score = match.get("team_b_score") or {}

    if not team_a_score and batting_side == "A":
        team_a_score = innings
    if not team_b_score and batting_side == "B":
        team_b_score = innings

    if not team_a_score and match.get("innings"):
        team_a_score = match["innings"][0]
    if not team_b_score and len(match.get("innings", [])) > 1:
        team_b_score = match["innings"][1]

    a_runs, a_wickets, a_overs = _score(team_a_score)
    b_runs, b_wickets, b_overs = _score(team_b_score)

    max_rows = max(len(batting_players), len(bowling_players), 1)

    width = 1500
    height = 900 + max_rows * 38

    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)

    # HEADER
    _text(draw, (40, 28), "TFG", 44, YELLOW, True)
    _text(draw, (165, 35), "CRICKET RIVALRY", 38, WHITE, True)

    # LIVE SCORECARD - GREEN
    _text(draw, (1190, 40), "LIVE SCORECARD", 25, GREEN, True)

    # PURPLE LINE UNDER LIVE SCORECARD
    draw.line(
        (1185, 78, 1460, 78),
        fill=PURPLE,
        width=4
    )

    # DATE & TIME
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    date_time = now.strftime("%d %b %Y  |  %I:%M %p").upper()

    _text(draw, (1040, 90), date_time, 17, MUTED, True)

    # TEAM SCORE PANELS
    _box(draw, (30, 125, 735, 295), BLUE, PANEL, 28, 6)
    _box(draw, (765, 125, 1470, 295), PURPLE, PANEL, 28, 6)

    _text(draw, (65, 150), f"BATTING  |  {batting_name}", 30, BLUE, True)
    _text(draw, (65, 210), f"{a_runs}/{a_wickets}" if batting_side == "A" else f"{b_runs}/{b_wickets}", 62, WHITE, True)

    batting_overs = a_overs if batting_side == "A" else b_overs
    _text(draw, (570, 235), f"{batting_overs} OV", 25, YELLOW, True)

    _text(draw, (800, 150), f"BOWLING  |  {bowling_name}", 30, PURPLE, True)
    _text(draw, (800, 210), f"{b_runs}/{b_wickets}" if bowling_side == "B" else f"{a_runs}/{a_wickets}", 62, WHITE, True)

    bowling_overs = b_overs if bowling_side == "B" else a_overs
    _text(draw, (1300, 235), f"{bowling_overs} OV", 25, YELLOW, True)

    # PLAYER TABLES
    table_top = 330
    table_bottom = height - 155

    _box(draw, (30, table_top, 735, table_bottom), YELLOW, PANEL, 24, 5)
    _box(draw, (765, table_top, 1470, table_bottom), PURPLE, PANEL, 24, 5)

    _batting_rows(
        draw,
        batting_players,
        45,
        table_top + 20,
        665,
        current
    )

    _bowling_rows(
        draw,
        bowling_players,
        780,
        table_top + 20,
        665,
        current
    )

    # ONLY TWO WIN PERCENTAGE BOXES
    percent_a, percent_b = _win_percentages(match, innings)

    bottom = height - 125

    _box(
        draw,
        (30, bottom, 735, height - 25),
        BLUE,
        PANEL,
        22,
        5
    )

    _box(
        draw,
        (765, bottom, 1470, height - 25),
        PURPLE,
        PANEL,
        22,
        5
    )

    _text(draw, (65, bottom + 25), "TEAM A", 26, BLUE, True)
    _text(draw, (570, bottom + 15), f"{percent_a:02d}%", 42, YELLOW, True)

    _text(draw, (800, bottom + 25), "TEAM B", 26, PURPLE, True)
    _text(draw, (1300, bottom + 15), f"{percent_b:02d}%", 42, YELLOW, True)

    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)

    return output
