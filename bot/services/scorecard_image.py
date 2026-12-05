"""TCR end-of-over landscape scoreboard image renderer.

Uses the existing match document structure from this repository:
match['teams'][side]['members'] and innings['batters'/'bowlers'].
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont


# ---------------------------------------------------------------------------
# Theme and canvas
# ---------------------------------------------------------------------------

WIDTH = 2200
BG = (5, 7, 13)
PANEL = (15, 20, 31)
PANEL_ALT = (24, 32, 47)
WHITE = (247, 249, 253)
MUTED = (166, 178, 197)
GRID = (58, 72, 94)
RED = (255, 45, 62)
BLUE = (0, 157, 255)
YELLOW = (255, 224, 35)
GREEN = (43, 224, 112)
PURPLE = (190, 72, 255)
CYAN = (0, 226, 255)

FONT_REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
)
FONT_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
)


def _font(size: int, bold: bool = False):
    for path in FONT_BOLD if bold else FONT_REGULAR:
        if Path(path).exists():
            return ImageFont.truetype(path, size=max(10, int(size)))
    return ImageFont.load_default()


def _fit_font(draw, value, max_width, size=25, minimum=14, bold=False):
    value = str(value)
    for current in range(int(size), int(minimum) - 1, -1):
        candidate = _font(current, bold)
        if draw.textbbox((0, 0), value, font=candidate)[2] <= max_width:
            return candidate
    return _font(minimum, bold)


def _text(draw, xy, value, size=24, fill=WHITE, bold=False, anchor=None):
    draw.text(xy, str(value), font=_font(size, bold), fill=fill, anchor=anchor)


def _fit_text(draw, xy, value, max_width, size=24, minimum=14,
              fill=WHITE, bold=False, anchor=None):
    draw.text(
        xy,
        str(value),
        font=_fit_font(draw, value, max_width, size, minimum, bold),
        fill=fill,
        anchor=anchor,
    )


def _rounded(draw, xy, fill, outline=None, radius=22, width=3):
    draw.rounded_rectangle(
        xy, radius=radius, fill=fill, outline=outline, width=width
    )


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


def _team_innings(match, side):
    for item in reversed(match.get("innings", []) or []):
        if item.get("batting") == side:
            return item
    return None


def _team_name(match, side):
    return (match.get("teams", {}).get(side, {}) or {}).get("name") or f"TEAM {side}"


def _roster(match, side):
    return (match.get("teams", {}).get(side, {}) or {}).get("members", []) or []


# ---------------------------------------------------------------------------
# Win estimate (heuristic, not a betting/official probability)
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
# Player rows: every registered member is shown, including DNB / did not bowl
# ---------------------------------------------------------------------------


def _batting_rows(match, inn):
    side = inn.get("batting", "A")
    stats = inn.get("batters", {}) or {}
    rows = []

    for index, member in enumerate(_roster(match, side), 1):
        uid = str(member.get("user_id", ""))
        item = stats.get(uid)
        name = (item or {}).get("name") or member.get("name", "Player")

        if item is None:
            rows.append((index, name, "—", "— / —", "—", "DNB", MUTED))
            continue

        runs = int(item.get("runs", 0) or 0)
        balls = int(item.get("balls", 0) or 0)
        fours = int(item.get("fours", 0) or 0)
        sixes = int(item.get("sixes", 0) or 0)
        sr = runs * 100.0 / balls if balls else 0.0
        out = bool(item.get("out", False))
        status = "OUT" if out else "NOT OUT"
        color = RED if out else GREEN

        rows.append((
            index, name, f"{runs} ({balls})", f"{fours} / {sixes}",
            f"{sr:.2f}" if balls else "—", status, color,
        ))

    return rows


def _bowling_rows(match, inn):
    side = inn.get("bowling", "B" if inn.get("batting") == "A" else "A")
    stats = inn.get("bowlers", {}) or {}
    rows = []

    for index, member in enumerate(_roster(match, side), 1):
        uid = str(member.get("user_id", ""))
        item = stats.get(uid)
        name = (item or {}).get("name") or member.get("name", "Bowler")

        if item is None:
            rows.append((index, name, "—", "—", "DID NOT BOWL", MUTED))
            continue

        balls = int(item.get("legal_balls", 0) or 0)
        runs = int(item.get("runs", 0) or 0)
        wickets = int(item.get("wickets", 0) or 0)
        economy = runs * 6.0 / balls if balls else 0.0
        figures = f"{_overs(balls)} - {runs} - {wickets}"
        rows.append((
            index, name, figures,
            f"{economy:.2f}" if balls else "—",
            "BOWLED" if balls or runs or wickets else "SELECTED",
            WHITE,
        ))

    return rows


# ---------------------------------------------------------------------------
# Shared panels and tables
# ---------------------------------------------------------------------------


def _panel(draw, x, y, w, h, accent, radius=24):
    _rounded(draw, (x, y, x + w, y + h), PANEL, accent, radius, 4)


def _section_title(draw, x, y, w, title, accent, height=58):
    _rounded(
        draw, (x + 5, y + 5, x + w - 5, y + height),
        accent, radius=17, width=1,
    )
    _fit_text(
        draw, (x + 26, y + 17), title, w - 52,
        29, 18, fill=(7, 10, 16), bold=True,
    )


def _draw_score_panel(draw, x, y, w, h, title, team_name,
                      innings, accent, target=None, is_chasing=False):
    _panel(draw, x, y, w, h, accent)
    _section_title(draw, x, y, w, title, accent, 62)

    _fit_text(
        draw, (x + 28, y + 86), team_name.upper(), w - 56,
        29, 19, fill=WHITE, bold=True,
    )

    if innings is None:
        _text(draw, (x + 28, y + 145), "YET TO BAT", 42, MUTED, True)
        if target is not None:
            _text(draw, (x + 28, y + 215), f"TARGET  {target}", 27, YELLOW, True)
        return

    runs = int(innings.get("runs", 0) or 0)
    wickets = int(innings.get("wickets", 0) or 0)
    balls = int(innings.get("legal_balls", 0) or 0)
    extras = _extras_total(innings)

    _text(draw, (x + 26, y + 125), f"{runs}/{wickets}", 92, WHITE, True)
    _text(draw, (x + 31, y + 232), f"{_overs(balls)} OVERS", 27, MUTED, True)
    _text(draw, (x + w - 28, y + 232), f"EXTRAS: {extras}", 25, YELLOW, True, anchor="ra")

    metric_y = y + h - 82
    gap = 10
    metric_w = (w - 2 * 22 - 2 * gap) // 3
    metrics = [("CRR", f"{_rate(runs, balls):.2f}")]

    if target is not None and is_chasing:
        total_balls = int(innings.get("overs_limit", 0) or 0)
        if not total_balls:
            total_balls = 20
        balls_left = max(0, total_balls * 6 - balls)
        needed = max(0, int(target) - runs)
        rrr = needed * 6.0 / balls_left if balls_left else 0.0
        metrics.extend([("REQ. RATE", f"{rrr:.2f}"), ("TARGET", str(target))])
    elif target is not None:
        metrics.extend([("WICKETS", str(wickets)), ("TARGET", str(target))])
    else:
        metrics.extend([("WICKETS", str(wickets)), ("BALLS", str(balls))])

    for i, (label, value) in enumerate(metrics):
        bx = x + 22 + i * (metric_w + gap)
        _rounded(
            draw, (bx, metric_y, bx + metric_w, metric_y + 68),
            PANEL_ALT, radius=12, width=1,
        )
        _text(draw, (bx + metric_w // 2, metric_y + 12), label,
              16, MUTED, True, anchor="mt")
        _fit_text(draw, (bx + metric_w // 2, metric_y + 37), value,
                  metric_w - 12, 27, 18, fill=YELLOW, bold=True, anchor="mt")


def _draw_table(draw, x, y, w, title, headers, rows,
                column_weights, accent, row_h=43, min_height=390):
    title_h = 62
    header_h = 48
    bottom_pad = 12
    h = max(min_height, title_h + header_h + len(rows) * row_h + bottom_pad)

    _panel(draw, x, y, w, h, accent)
    _section_title(draw, x, y, w, title, accent, title_h)

    inner_x = x + 14
    inner_w = w - 28
    head_y = y + title_h
    _rounded(
        draw, (inner_x, head_y, inner_x + inner_w, head_y + header_h),
        PANEL_ALT, radius=7, width=1,
    )

    total_weight = sum(column_weights)
    widths = [int(inner_w * item / total_weight) for item in column_weights]
    widths[-1] = inner_w - sum(widths[:-1])
    starts = [inner_x]
    for width in widths[:-1]:
        starts.append(starts[-1] + width)

    # Header labels and column separators.
    for i, label in enumerate(headers):
        _fit_text(
            draw, (starts[i] + 10, head_y + 13), label,
            widths[i] - 18, 19, 13, fill=WHITE, bold=True,
        )
        if i:
            draw.line(
                (starts[i], head_y, starts[i], head_y + header_h + len(rows) * row_h),
                fill=GRID, width=1,
            )

    for row_index, row in enumerate(rows):
        row_y = head_y + header_h + row_index * row_h
        if row_index % 2 == 0:
            draw.rectangle(
                (inner_x, row_y, inner_x + inner_w, row_y + row_h),
                fill=(11, 16, 26),
            )

        for col_index, value in enumerate(row[:-1]):
            color = WHITE
            if str(value) == "OUT":
                color = RED
            elif str(value) == "NOT OUT":
                color = GREEN
            elif str(value) in ("DNB", "DID NOT BOWL"):
                color = MUTED
            elif col_index == 0:
                color = YELLOW

            _fit_text(
                draw,
                (starts[col_index] + 10, row_y + 10),
                value,
                widths[col_index] - 18,
                22 if col_index == 1 else 20,
                13,
                fill=color,
                bold=(col_index == 0 or str(value) in ("OUT", "NOT OUT")),
            )

        draw.line(
            (inner_x, row_y + row_h, inner_x + inner_w, row_y + row_h),
            fill=GRID, width=1,
        )

    return h


# ---------------------------------------------------------------------------
# Bottom detail cards
# ---------------------------------------------------------------------------


def _draw_bottom_cards(draw, x, y, w, inn, match):
    fow = inn.get("fall_of_wickets", []) or []
    fow_rows = fow[-5:]
    card_h = max(190, 82 + len(fow_rows) * 32)
    gap = 16

    # Give the FOW card more room; other cards remain compact.
    widths = [int(w * 0.36), int(w * 0.17), int(w * 0.20)]
    widths.append(w - sum(widths) - gap * 3)
    titles = ["FALL OF WICKETS", "PARTNERSHIP", "EXTRAS", "WIN PREDICTION"]
    accents = [PURPLE, YELLOW, BLUE, RED]

    xs = [x]
    for i in range(3):
        xs.append(xs[-1] + widths[i] + gap)

    for i in range(4):
        _panel(draw, xs[i], y, widths[i], card_h, accents[i])
        _section_title(draw, xs[i], y, widths[i], titles[i], accents[i], 48)

    # Fall of wickets (last five, with wicket number / batter / score / over).
    if not fow_rows:
        _text(draw, (xs[0] + 22, y + 91), "No wickets yet", 23, MUTED)
    else:
        for idx, wicket in enumerate(fow_rows):
            yy = y + 61 + idx * 32
            label = (
                f"{wicket.get('wicket', idx + 1)}.  "
                f"{wicket.get('name', 'Batter')}"
            )
            _fit_text(draw, (xs[0] + 18, yy), label, widths[0] - 190,
                      19, 13, fill=WHITE, bold=True)
            score_over = (
                f"{wicket.get('score', 0)}  ({wicket.get('over', '-')})"
            )
            _text(draw, (xs[0] + widths[0] - 16, yy), score_over,
                  17, YELLOW, True, anchor="ra")

    # Current partnership.
    partnership = int(inn.get("partnership", 0) or 0)
    partnership_balls = int(inn.get("partnership_balls", 0) or 0)
    _fit_text(
        draw, (xs[1] + widths[1] // 2, y + 88),
        f"{partnership} RUNS", widths[1] - 24,
        31, 18, fill=YELLOW, bold=True, anchor="mt",
    )
    _text(
        draw, (xs[1] + widths[1] // 2, y + 137),
        f"({_overs(partnership_balls)} OV)",
        21, WHITE, True, anchor="mt",
    )

    # Extras breakdown.
    extras = _extras(inn)
    _text(
        draw, (xs[2] + widths[2] // 2, y + 82),
        str(_extras_total(inn)), 39, YELLOW, True, anchor="mt",
    )
    breakdown = (
        f"WD {extras.get('wides', 0)}  "
        f"NB {extras.get('no_balls', 0)}\n"
        f"B {extras.get('byes', 0)}  "
        f"LB {extras.get('leg_byes', 0)}"
    )
    _text(draw, (xs[2] + 18, y + 133), breakdown, 17, MUTED, True)

    # Win estimate.
    a_pct, b_pct = _estimate_win(match, inn)
    wx, ww = xs[3], widths[3]
    _text(draw, (wx + 20, y + 65), "TEAM A", 18, MUTED, True)
    _text(draw, (wx + ww - 20, y + 65), "TEAM B", 18, MUTED, True, anchor="ra")
    _text(draw, (wx + 20, y + 91), f"{a_pct}%", 38, RED, True)
    _text(draw, (wx + ww - 20, y + 91), f"{b_pct}%", 38, CYAN, True, anchor="ra")

    bar_x, bar_y, bar_w, bar_h = wx + 18, y + 151, ww - 36, 19
    _rounded(draw, (bar_x, bar_y, bar_x + bar_w, bar_y + bar_h),
             PANEL_ALT, radius=10, width=1)
    split = int(bar_w * a_pct / 100)
    if split > 0:
        draw.rounded_rectangle(
            (bar_x, bar_y, bar_x + split, bar_y + bar_h),
            radius=10, fill=RED,
        )
    if split < bar_w:
        draw.rounded_rectangle(
            (bar_x + split, bar_y, bar_x + bar_w, bar_y + bar_h),
            radius=10, fill=CYAN,
        )

    return card_h


# ---------------------------------------------------------------------------
# Main renderer
# ---------------------------------------------------------------------------


def render_scorecard(match: dict, inn: dict) -> bytes:
    """Render a complete TCR scorecard using the live match data."""
    batting_side = inn.get("batting", "A")
    bowling_side = inn.get("bowling", "B" if batting_side == "A" else "A")

    batting_rows = _batting_rows(match, inn)
    bowling_rows = _bowling_rows(match, inn)

    # Dynamic image height: every roster member gets a visible row.
    row_h = 43
    table_title_h = 62
    table_header_h = 48
    table_pad = 12
    batting_table_h = max(390, table_title_h + table_header_h + len(batting_rows) * row_h + table_pad)
    bowling_table_h = max(390, table_title_h + table_header_h + len(bowling_rows) * row_h + table_pad)

    header_h = 150
    row_gap = 22
    score_panel_h = max(batting_table_h, bowling_table_h, 310)
    left_w = 600
    left_x = 38
    right_x = left_x + left_w + 28
    right_w = WIDTH - right_x - 38

    top_y = header_h
    batting_y = top_y
    bowling_y = batting_y + batting_table_h + row_gap
    bottom_y = bowling_y + bowling_table_h + 24

    # Make the left-side score cards line up with the two tables.
    bottom_card_y = bottom_y
    bottom_card_h = max(190, 82 + len((inn.get("fall_of_wickets", []) or [])[-5:]) * 32)
    footer_y = bottom_card_y + bottom_card_h + 28
    height = footer_y + 78

    image = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(image)

    # Header / brand.
    _text(draw, (42, 24), "TCR", 68, WHITE, True)
    _text(draw, (45, 91), "BOT", 36, YELLOW, True)
    _text(draw, (245, 30), "TELUGU CRICKET", 45, WHITE, True)
    _text(draw, (690, 30), "RIVALRY", 45, YELLOW, True)
    _text(draw, (250, 91), "LIVE SCORECARD", 24, MUTED, True)

    _rounded(draw, (1665, 25, 1900, 88), (49, 9, 17), RED, 28, 3)
    _text(draw, (1782, 56), "● LIVE", 29, WHITE, True, anchor="mm")

    try:
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        date_label = now.strftime("%d %b %Y  |  %I:%M %p IST")
    except Exception:
        date_label = datetime.now().strftime("%d %b %Y")
    _text(draw, (1450, 112), date_label, 18, MUTED, True)
    draw.line((38, 137, WIDTH - 38, 137), fill=GRID, width=2)

    # Score panel for the current batting team.
    current_target = inn.get("target")
    scorecard_inn = dict(inn)
    scorecard_inn["overs_limit"] = int(match.get("settings", {}).get("overs", 20) or 20)
    _draw_score_panel(
        draw, left_x, batting_y, left_w, batting_table_h,
        f"TEAM {batting_side}  •  BATTING",
        _team_name(match, batting_side),
        scorecard_inn, RED, current_target, current_target is not None,
    )

    # Score panel for the bowling team: show its previous innings score
    # (when chasing) or YET TO BAT (during the first innings).
    previous_innings = _team_innings(match, bowling_side)
    if previous_innings is inn:
        previous_innings = None
    _draw_score_panel(
        draw, left_x, bowling_y, left_w, bowling_table_h,
        f"TEAM {bowling_side}  •  BOWLING",
        _team_name(match, bowling_side),
        previous_innings, BLUE,
        current_target,
        False,
    )

    # Batting table: every member of the batting team.
    _draw_table(
        draw, right_x, batting_y, right_w,
        f"TEAM {batting_side} BATTING  •  COMPLETE PLAYER LIST",
        ["#", "PLAYER", "R (B)", "4s / 6s", "SR", "STATUS"],
        batting_rows,
        [55, 330, 170, 160, 155, 180],
        RED, row_h, min_height=batting_table_h,
    )

    # Bowling table: every member of the bowling team.
    _draw_table(
        draw, right_x, bowling_y, right_w,
        f"TEAM {bowling_side} BOWLING  •  COMPLETE PLAYER LIST",
        ["#", "BOWLER", "O - R - W", "ECONOMY", "STATUS"],
        bowling_rows,
        [55, 390, 260, 190, 240],
        BLUE, row_h, min_height=bowling_table_h,
    )

    _draw_bottom_cards(draw, left_x, bottom_y, WIDTH - 2 * left_x, inn, match)

    draw.line((38, footer_y, WIDTH - 38, footer_y), fill=PURPLE, width=4)
    _text(
        draw,
        (WIDTH // 2, footer_y + 38),
        "CRICKET RIVALRY  •  PLAY. COMPETE. DOMINATE.",
        25, WHITE, True, anchor="mm",
    )

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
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
        # Rendering errors must not interrupt the cricket match.
        print(f"TCR scorecard image failed: {exc}")
