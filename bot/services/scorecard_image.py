
"""Dynamic TFG Cricket Rivalry end-of-over scorecard image renderer."""
from io import BytesIO
from pathlib import Path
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


def _font(size, bold=True):
    path = FONT_BOLD if bold else FONT_REG
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _text(draw, xy, value, size, fill=WHITE, bold=True, anchor=None):
    draw.text(xy, str(value), font=_font(size, bold), fill=fill, anchor=anchor)


def _box(draw, xy, outline, radius=22, width=5, fill=PANEL):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def render_scorecard(match, innings):
    batting_side = innings.get("batting", "A")
    bowling_side = innings.get("bowling", "B")

    batting_team = match.get("teams", {}).get(
        batting_side, {}
    ).get("name", f"TEAM {batting_side}")

    bowling_team = match.get("teams", {}).get(
        bowling_side, {}
    ).get("name", f"TEAM {bowling_side}")

    batters = list((innings.get("batters") or {}).values())
    bowlers = list((innings.get("bowlers") or {}).values())

    extras = innings.get("extras") or {}
    extra_total = sum(int(v or 0) for v in extras.values())

    partnership = int(innings.get("partnership", 0))
    fow = innings.get("fall_of_wickets") or []

    overs = int(innings.get("legal_balls", 0))
    overs_str = f"{overs // 6}.{overs % 6}"
    over_no = overs // 6

    width = 1500

    # Dynamic height according to player rows.
    bat_rows = max(2, len(batters))
    bowl_rows = max(2, len(bowlers))

    height = (
        760
        + bat_rows * 66
        + bowl_rows * 66
        + (max(0, len(fow) - 3) // 6) * 34
    )

    im = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(im)

    # Background design.
    for x in range(0, width, 120):
        d.line(
            (x, 0, x + 230, height),
            fill=(10, 24, 55),
            width=2
        )

    d.rectangle((0, 0, width, 12), fill=BLUE)

    _text(d, (42, 34), "TFG", 54, YELLOW)
    _text(d, (170, 37), "CRICKET RIVALRY", 46, WHITE)

    _text(
        d,
        (width - 42, 45),
        "LIVE SCORECARD",
        30,
        (35, 245, 110),
        anchor="ra"
    )

    _box(d, (30, 112, width - 30, 220), YELLOW, 24, 5)

    _text(
        d,
        (width // 2, 166),
        f"END OF OVER {over_no}",
        58,
        YELLOW,
        anchor="mm"
    )

    # Main score panels.
    _box(d, (30, 245, 735, 420), BLUE, 28, 6)
    _box(d, (765, 245, 1470, 420), PURPLE, 28, 6)

    _text(
        d,
        (65, 270),
        f"BATTING  |  {batting_team}",
        34,
        BLUE
    )

    _text(
        d,
        (65, 325),
        f"{innings.get('runs', 0)}/{innings.get('wickets', 0)}",
        72,
        WHITE
    )

    _text(
        d,
        (690, 365),
        f"{overs_str} OV",
        27,
        YELLOW,
        anchor="ra"
    )

    _text(
        d,
        (800, 270),
        f"BOWLING  |  {bowling_team}",
        34,
        PURPLE
    )

    opponent_innings = next(
        (
            i for i in reversed(match.get("innings", []))
            if i.get("batting") == bowling_side
        ),
        None
    )

    opp_runs = (
        int(opponent_innings.get("runs", 0))
        if opponent_innings else 0
    )

    opp_wickets = (
        int(opponent_innings.get("wickets", 0))
        if opponent_innings else 0
    )

    opp_balls = (
        int(opponent_innings.get("legal_balls", 0))
        if opponent_innings else 0
    )

    _text(
        d,
        (800, 325),
        f"{opp_runs}/{opp_wickets}",
        78,
        WHITE
    )

    _text(
        d,
        (1430, 365),
        f"{opp_balls // 6}.{opp_balls % 6} OV",
        27,
        YELLOW,
        anchor="ra"
    )

    y = 455

    # BATTING TABLE
    bat_bottom = y + 74 + bat_rows * 66 + 15

    _box(
        d,
        (30, y, 735, bat_bottom),
        YELLOW,
        24,
        5
    )

    _text(d, (55, y + 15), "BATTING", 34, YELLOW)

    cols = [55, 380, 470, 550, 625, 700]

    for x, label in zip(
        cols[1:],
        ["R", "B", "4s", "6s", "SR"]
    ):
        _text(
            d,
            (x, y + 22),
            label,
            25,
            WHITE,
            anchor="mm"
        )

    d.line(
        (45, y + 65, 720, y + 65),
        fill=YELLOW,
        width=4
    )

    # Row center moved down; name and numbers share the same center.
    row_y = y + 100

    for p in batters:
        name = str(p.get("name", "Player"))

        _text(
            d,
            (55, row_y),
            name[:23],
            26,
            WHITE,
            anchor="lm"
        )

        vals = [
            p.get("runs", 0),
            p.get("balls", 0),
            p.get("fours", 0),
            p.get("sixes", 0),
            f"{(p.get('runs', 0) * 100 / max(1, p.get('balls', 0))):.1f}"
        ]

        for x, val in zip(cols[1:], vals):
            _text(
                d,
                (x, row_y),
                val,
                25,
                WHITE,
                anchor="mm"
            )

        row_y += 66

    # BOWLING TABLE
    bowl_y = 455

    bowl_bottom = bowl_y + 74 + bowl_rows * 66 + 15

    _box(
        d,
        (765, bowl_y, 1470, bowl_bottom),
        PURPLE,
        24,
        5
    )

    _text(
        d,
        (790, bowl_y + 15),
        "BOWLING",
        34,
        PURPLE
    )

    bcols = [790, 1135, 1220, 1300, 1400]

    for x, label in zip(
        bcols[1:],
        ["O", "R", "W", "ECO"]
    ):
        _text(
            d,
            (x, bowl_y + 22),
            label,
            25,
            WHITE,
            anchor="mm"
        )

    d.line(
        (780, bowl_y + 65, 1455, bowl_y + 65),
        fill=PURPLE,
        width=4
    )

    # Same row alignment and spacing as batting table.
    row_y = bowl_y + 100

    for p in bowlers:
        legal = int(p.get("legal_balls", 0))

        econ = (
            int(p.get("runs", 0)) * 6 / max(1, legal)
            if legal else 0
        )

        vals = [
            str(p.get("name", "Bowler"))[:20],
            f"{legal // 6}.{legal % 6}",
            p.get("runs", 0),
            p.get("wickets", 0),
            f"{econ:.1f}"
        ]

        _text(
            d,
            (790, row_y),
            vals[0],
            25,
            WHITE,
            anchor="lm"
        )

        for x, val in zip(bcols[1:], vals[1:]):
            _text(
                d,
                (x, row_y),
                val,
                25,
                WHITE,
                anchor="mm"
            )

        row_y += 66

    bottom = max(bat_bottom, bowl_bottom) + 25

    # Information cards.
    cards = [
        (
            "EXTRAS",
            str(extra_total),
            f"WD {extras.get('wides', 0)} NB {extras.get('no_balls', 0)} B {extras.get('byes', 0)} LB {extras.get('leg_byes', 0)}",
            BLUE
        ),
        (
            "PARTNERSHIP",
            f"{partnership} RUNS",
            f"{innings.get('partnership_balls', 0)} BALLS",
            YELLOW
        ),
        (
            "FALL OF WICKETS",
            f"{len(fow)} WICKETS",
            ", ".join(
                f"{w.get('wicket')}–{w.get('score')}"
                for w in fow
            ) or "NONE",
            PURPLE
        ),
        ("CURRENT BATTER", "—", "", BLUE),
        ("CURRENT BOWLER", "—", "", PURPLE),
    ]

    current = match.get("current") or {}

    striker_id = current.get("striker_id")

    striker = next(
        (
            p for uid, p in (innings.get("batters") or {}).items()
            if str(uid) == str(striker_id)
        ),
        None
    )

    if striker:
        cards[3] = (
            "CURRENT BATTER",
            str(striker.get("name", "Batter"))[:18],
            f"{striker.get('runs', 0)} ({striker.get('balls', 0)})",
            BLUE
        )

    bowler_id = current.get("bowler_id")

    active_bowler = next(
        (
            p for uid, p in (innings.get("bowlers") or {}).items()
            if str(uid) == str(bowler_id)
        ),
        None
    )

    if active_bowler:
        legal = int(active_bowler.get("legal_balls", 0))

        cards[4] = (
            "CURRENT BOWLER",
            str(active_bowler.get("name", "Bowler"))[:18],
            f"{legal // 6}.{legal % 6} - {active_bowler.get('runs', 0)} - {active_bowler.get('wickets', 0)}",
            PURPLE
        )

    card_gap = 12
    card_w = (width - 60 - 4 * card_gap) // 5
    card_h = 155

    for i, (title, value, sub, color) in enumerate(cards):
        x1 = 30 + i * (card_w + card_gap)

        _box(
            d,
            (x1, bottom, x1 + card_w, bottom + card_h),
            color,
            22,
            5
        )

        _text(
            d,
            (x1 + 18, bottom + 16),
            title,
            24,
            color
        )

        _text(
            d,
            (x1 + card_w // 2, bottom + 78),
            value,
            32,
            WHITE,
            anchor="mm"
        )

        _text(
            d,
            (x1 + card_w // 2, bottom + 122),
            sub[:42],
            18,
            MUTED,
            bold=False,
            anchor="mm"
        )

    footer_y = bottom + card_h + 30

    d.line(
        (30, footer_y, width - 30, footer_y),
        fill=BLUE,
        width=5
    )

    _text(
        d,
        (width // 2, footer_y + 36),
        "PLAY  •  ENJOY  •  REPEAT",
        30,
        WHITE,
        anchor="mm"
    )

    output = BytesIO()

    im.save(
        output,
        format="PNG",
        optimize=True
    )

    output.seek(0)
    output.name = f"tfg_over_{over_no}_scorecard.png"

    return output
