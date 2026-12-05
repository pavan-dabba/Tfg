from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
from aiogram.types import BufferedInputFile


WIDTH = 2200
BG = "#101014"
PANEL = "#202027"
RED = "#ff4d5a"
BLUE = "#a66bff"
YELLOW = "#ffe44d"
WHITE = "#f5f5f7"
GREY = "#a5a5b0"
GREEN = "#55dc9a"


def _font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass

    return ImageFont.load_default()


def _text(draw, xy, value, size=24, color=WHITE, bold=False):
    draw.text(
        xy,
        str(value),
        font=_font(size, bold),
        fill=color
    )


def _panel(draw, xy, radius=24, outline=None):
    draw.rounded_rectangle(
        xy,
        radius=radius,
        fill=PANEL,
        outline=outline,
        width=3
    )


def _table(
    draw,
    x,
    y,
    width,
    title,
    headers,
    rows,
    accent,
    column_widths
):
    row_height = 43
    header_height = 65

    _panel(
        draw,
        (x, y, x + width,
         y + header_height + (len(rows) + 1) * row_height + 85),
        outline=accent
    )

    _text(
        draw,
        (x + 24, y + 18),
        title,
        29,
        accent,
        True
    )

    table_y = y + 75

    draw.rounded_rectangle(
        (x + 14, table_y, x + width - 14,
         table_y + header_height),
        radius=12,
        fill="#30303a"
    )

    current_x = x + 25

    for header, col_width in zip(headers, column_widths):
        _text(
            draw,
            (current_x, table_y + 18),
            header,
            20,
            GREY,
            True
        )
        current_x += col_width

    current_y = table_y + header_height

    for index, row in enumerate(rows):
        row_color = "#25252e" if index % 2 == 0 else "#1c1c23"

        draw.rounded_rectangle(
            (
                x + 14,
                current_y,
                x + width - 14,
                current_y + row_height - 2
            ),
            radius=7,
            fill=row_color
        )

        current_x = x + 25

        for col_index, (value, col_width) in enumerate(
            zip(row, column_widths)
        ):
            color = WHITE

            if col_index == len(row) - 1:
                if value == "OUT":
                    color = RED
                elif value == "NOT OUT":
                    color = GREEN
                elif value == "DNB":
                    color = GREY
                elif value == "DID NOT BOWL":
                    color = GREY

            _text(
                draw,
                (current_x, current_y + 9),
                value,
                18 if col_index == 0 else 17,
                color,
                col_index == 0
            )

            current_x += col_width

        current_y += row_height


def build_over_scorecard(inn, match):
    batting_side = inn["batting"]
    bowling_side = inn["bowling"]

    batting_team = match["teams"][batting_side]["members"]
    bowling_team = match["teams"][bowling_side]["members"]

    batters = inn.get("batters", {})
    bowlers = inn.get("bowlers", {})

    batting_rows = []

    for number, member in enumerate(batting_team, 1):
        uid = str(member["user_id"])
        stats = batters.get(uid)

        if stats:
            runs = int(stats.get("runs", 0))
            balls = int(stats.get("balls", 0))
            fours = int(stats.get("fours", 0))
            sixes = int(stats.get("sixes", 0))

            sr = runs * 100 / balls if balls else 0

            status = "OUT" if stats.get("out") else "NOT OUT"

            batting_rows.append([
                f"{number}. {member['name']}",
                str(runs),
                str(balls),
                str(fours),
                str(sixes),
                f"{sr:.1f}",
                status
            ])
        else:
            batting_rows.append([
                f"{number}. {member['name']}",
                "-",
                "-",
                "-",
                "-",
                "-",
                "DNB"
            ])

    bowling_rows = []

    for number, member in enumerate(bowling_team, 1):
        uid = str(member["user_id"])
        stats = bowlers.get(uid)

        if stats:
            balls = int(stats.get("legal_balls", 0))
            runs = int(stats.get("runs", 0))
            wickets = int(stats.get("wickets", 0))

            overs = f"{balls // 6}.{balls % 6}"
            eco = runs * 6 / balls if balls else 0

            bowling_rows.append([
                f"{number}. {member['name']}",
                overs,
                str(runs),
                str(wickets),
                f"{eco:.1f}"
            ])
        else:
            bowling_rows.append([
                f"{number}. {member['name']}",
                "-",
                "-",
                "-",
                "DID NOT BOWL"
            ])

    # Dynamic image height based on player count.
    max_players = max(
        len(batting_rows),
        len(bowling_rows),
        1
    )

    height = max(1050, 700 + max_players * 47)

    image = Image.new(
        "RGB",
        (WIDTH, height),
        BG
    )

    draw = ImageDraw.Draw(image)

    # Header.
    _text(draw, (55, 35), "TCR BOT", 48, YELLOW, True)
    _text(
        draw,
        (55, 100),
        "TELUGU CRICKET RIVALRY",
        22,
        GREY,
        True
    )

    _text(
        draw,
        (850, 48),
        "LIVE SCORECARD",
        42,
        WHITE,
        True
    )

    over_number = int(inn.get("legal_balls", 0)) // 6

    _text(
        draw,
        (1740, 55),
        f"END OF OVER {over_number}",
        27,
        YELLOW,
        True
    )

    # Left score panel.
    left_x = 55
    top = 190
    left_width = 620

    _panel(
        draw,
        (left_x, top, left_x + left_width, top + 570),
        outline=YELLOW
    )

    _text(
        draw,
        (left_x + 30, top + 30),
        f"TEAM {batting_side} BATTING",
        30,
        YELLOW,
        True
    )

    _text(
        draw,
        (left_x + 30, top + 105),
        f"{inn['runs']}/{inn['wickets']}",
        100,
        WHITE,
        True
    )

    _text(
        draw,
        (left_x + 35, top + 230),
        f"{inn['legal_balls'] // 6}."
        f"{inn['legal_balls'] % 6} OVERS",
        27,
        GREY,
        True
    )

    rr = (
        inn["runs"] * 6 / inn["legal_balls"]
        if inn["legal_balls"] else 0
    )

    extras = inn.get("extras", {})
    extra_total = sum(
        int(value)
        for value in extras.values()
    )

    _text(
        draw,
        (left_x + 35, top + 300),
        f"RUN RATE  {rr:.2f}",
        25,
        GREEN,
        True
    )

    _text(
        draw,
        (left_x + 35, top + 355),
        f"EXTRAS  {extra_total}",
        25,
        GREY,
        True
    )

    target = inn.get("target")

    if target:
        need = max(0, int(target) - int(inn["runs"]))

        _text(
            draw,
            (left_x + 35, top + 415),
            f"TARGET  {target}",
            26,
            YELLOW,
            True
        )

        _text(
            draw,
            (left_x + 35, top + 465),
            f"NEED  {need} RUNS",
            25,
            WHITE,
            True
        )

    # Second team summary.
    _panel(
        draw,
        (left_x, top + 595, left_x + left_width, top + 810),
        outline=BLUE
    )

    _text(
        draw,
        (left_x + 30, top + 625),
        f"TEAM {bowling_side} BOWLING",
        29,
        BLUE,
        True
    )

    first_innings = (
        match.get("innings", [{}])[0]
    )

    _text(
        draw,
        (left_x + 30, top + 690),
        f"{first_innings.get('runs', 0)}"
        f"/{first_innings.get('wickets', 0)}",
        65,
        WHITE,
        True
    )

    # Batting table.
    table_x = 710
    table_width = 850

    _table(
        draw,
        table_x,
        top,
        table_width,
        f"TEAM {batting_side} BATTING",
        ["PLAYER", "R", "B", "4s", "6s", "SR", "STATUS"],
        batting_rows,
        RED,
        [270, 65, 65, 65, 65, 85, 150]
    )

    # Bowling table.
    bowling_x = 1590
    bowling_width = 555

    _table(
        draw,
        bowling_x,
        top,
        bowling_width,
        f"TEAM {bowling_side} BOWLING",
        ["PLAYER", "O", "R", "W", "ECO"],
        bowling_rows,
        BLUE,
        [205, 65, 65, 65, 110]
    )

    # Footer.
    footer_y = height - 80

    _text(
        draw,
        (600, footer_y),
        "TCR BOT  •  PLAY. COMPETE. DOMINATE.",
        25,
        GREY,
        True
    )

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)

    return output.getvalue()


async def send_over_scorecard(message, inn, match):
    over_number = int(inn.get("legal_balls", 0)) // 6

    image_bytes = build_over_scorecard(inn, match)

    photo = BufferedInputFile(
        image_bytes,
        filename=f"tcr_over_{over_number}.png"
    )

    await message.answer_photo(
        photo=photo,
        caption=f"🏏 END OF OVER {over_number}"
    )
