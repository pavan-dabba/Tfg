
"""Neon live cricket scorecard renderer and group message updater."""
from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT_DIR = HERE.parent.parent / "fonts"

W = 1536
BG = (3, 8, 22)
WHITE = (247, 249, 255)
MUTED = (170, 184, 211)
BLUE = (0, 160, 255)
YELLOW = (255, 218, 0)
PURPLE = (190, 55, 255)
GREEN = (0, 240, 90)

FONTS = {
    "title": ("Antonio-Bold.ttf", "ArchivoBlack-Regular.ttf", "Roboto-Bold.ttf"),
    "bold": ("Roboto-Bold.ttf", "Antonio-Bold.ttf"),
    "semi": ("Roboto-SemiBold.ttf", "Antonio-SemiBold.ttf", "Roboto-Bold.ttf"),
    "regular": ("Roboto-Regular.ttf", "Antonio-Regular.ttf"),
}


def font(kind, size):
    for name in FONTS.get(kind, FONTS["regular"]):
        path = FONT_DIR / name
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                pass
    return ImageFont.load_default()


def txt(d, xy, value, size=24, color=WHITE, kind="regular", anchor=None):
    d.text(xy, str(value), font=font(kind, size), fill=color, anchor=anchor)


def fit(d, xy, value, maxw, size=24, color=WHITE, kind="bold"):
    value = str(value)
    for s in range(size, 12, -1):
        f = font(kind, s)
        if d.textbbox((0, 0), value, font=f)[2] <= maxw:
            d.text(xy, value, font=f, fill=color)
            return
    d.text(xy, value, font=font(kind, 12), fill=color)


def box(d, xy, outline, radius=24, fill=(5, 14, 32), width=4):
    d.rounded_rectangle(
        xy, radius=radius, fill=fill, outline=outline, width=width
    )


def overs(balls):
    balls = max(0, int(balls or 0))
    return f"{balls // 6}.{balls % 6}"


def extras(inn):
    return sum(int(v or 0) for v in (inn.get("extras") or {}).values())


def team_name(match, side):
    return (match.get("teams", {}).get(side, {}) or {}).get("name") or f"TEAM {side}"


def rate(runs, balls):
    return (int(runs or 0) * 6 / int(balls)) if balls else 0.0


def player_rows(data, current_id=None, batting=True):
    rows = []

    for uid, s in (data or {}).items():
        balls = (
            int(s.get("balls", 0) or 0)
            if batting
            else int(s.get("legal_balls", 0) or 0)
        )
        runs = int(s.get("runs", 0) or 0)

        if batting:
            sr = (runs * 100 / balls) if balls else 0
            rows.append((
                str(s.get("name") or "Player"),
                runs,
                balls,
                int(s.get("fours", 0) or 0),
                int(s.get("sixes", 0) or 0),
                f"{sr:.2f}",
                bool(s.get("out")),
                str(uid) == str(current_id),
            ))
        else:
            eco = (runs * 6 / balls) if balls else 0
            rows.append((
                str(s.get("name") or "Bowler"),
                overs(balls),
                runs,
                int(s.get("wickets", 0) or 0),
                f"{eco:.2f}",
                False,
                str(uid) == str(current_id),
            ))

    rows.sort(
        key=lambda r: (
            not r[-1],
            -(r[1] if batting else r[3])
        )
    )
    return rows


def render_scorecard(match: dict, inn: dict) -> bytes:
    batting = inn.get("batting", "A")
    bowling = inn.get("bowling", "B" if batting == "A" else "A")

    runs = int(inn.get("runs", 0) or 0)
    wkts = int(inn.get("wickets", 0) or 0)
    balls = int(inn.get("legal_balls", 0) or 0)

    limit = int((match.get("settings") or {}).get("overs", 20) or 20)

    bat = player_rows(
        inn.get("batters"),
        (match.get("current") or {}).get("striker_id"),
        True
    )

    bowl = player_rows(
        inn.get("bowlers"),
        (match.get("current") or {}).get("bowler_id"),
        False
    )

    row_h = 48
    table_top = 410
    table_header = 62

    max_rows = max(len(bat), len(bowl), 1)
    bottom_y = table_top + table_header + max_rows * row_h + 28
    H = max(1024, bottom_y + 260)

    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)

    for x in range(0, W, 96):
        d.line((x, 0, x + 180, 170), fill=(5, 24, 58), width=2)

    d.ellipse(
        (48, 35, 128, 115),
        fill=(145, 20, 32),
        outline=YELLOW,
        width=5
    )
    d.arc((64, 43, 112, 108), 70, 285, fill=WHITE, width=4)
    d.line((73, 49, 101, 101), fill=WHITE, width=3)

    txt(d, (150, 28), "TELUGU RIVALRY BOT", 62, WHITE, "title")

    box(d, (1110, 35, 1485, 115), GREEN, 36, (3, 25, 24), 4)
    d.ellipse((1140, 60, 1172, 92), fill=GREEN)
    txt(d, (1190, 57), "LIVE SCORECARD", 30, GREEN, "title")

    box(d, (32, 150, 1504, 370), BLUE, 34, (4, 15, 36), 5)

    txt(d, (70, 175), team_name(match, batting).upper(), 42, BLUE, "title")
    txt(d, (65, 220), f"{runs}/{wkts}", 112, WHITE, "title")

    d.line((440, 185, 440, 340), fill=BLUE, width=3)
    txt(d, (480, 225), f"{overs(balls)} OVERS", 62, YELLOW, "title")

    d.line((850, 185, 850, 340), fill=BLUE, width=3)
    txt(d, (890, 205), f"RR : {rate(runs, balls):.2f}", 46, WHITE, "title")

    target = inn.get("target")
    if target:
        txt(d, (890, 275), f"TARGET : {target}", 38, YELLOW, "title")
    else:
        txt(d, (890, 275), f"LIMIT : {limit} OV", 38, YELLOW, "title")

    left = (
        32, table_top, 748,
        table_top + table_header + max_rows * row_h + 12
    )
    right = (
        788, table_top, 1504,
        table_top + table_header + max_rows * row_h + 12
    )

    box(d, left, YELLOW, 28, (5, 12, 28), 4)
    box(d, right, PURPLE, 28, (5, 12, 28), 4)

    txt(d, (58, table_top + 10), "BATTING", 40, YELLOW, "title")

    for x, h in zip(
        (425, 500, 570, 635, 700),
        ("R", "B", "4s", "6s", "SR")
    ):
        txt(d, (x, table_top + 19), h, 25, WHITE, "bold", anchor="mm")

    txt(d, (815, table_top + 10), "BOWLING", 40, PURPLE, "title")

    for x, h in zip(
        (1210, 1300, 1380, 1460),
        ("O", "R", "W", "ECO")
    ):
        txt(d, (x, table_top + 19), h, 25, WHITE, "bold", anchor="mm")

    d.line(
        (40, table_top + table_header, 740, table_top + table_header),
        fill=YELLOW,
        width=3
    )

    d.line(
        (796, table_top + table_header, 1496, table_top + table_header),
        fill=PURPLE,
        width=3
    )

    for i, r in enumerate(bat):
        y = table_top + table_header + i * row_h

        if i % 2 == 0:
            d.rectangle((42, y, 738, y + row_h), fill=(10, 22, 43))

        fit(
            d,
            (58, y + 8),
            r[0] + (" *" if r[-1] else ""),
            330,
            27,
            YELLOW if r[-1] else WHITE
        )

        for x, v in zip((425, 500, 570, 635, 700), r[1:6]):
            txt(d, (x, y + 9), v, 25, WHITE, "bold", anchor="mm")

    for i, r in enumerate(bowl):
        y = table_top + table_header + i * row_h

        if i % 2 == 0:
            d.rectangle((798, y, 1494, y + row_h), fill=(10, 22, 43))

        fit(
            d,
            (815, y + 8),
            r[0] + (" *" if r[-1] else ""),
            360,
            27,
            PURPLE if r[-1] else WHITE
        )

        for x, v in zip((1210, 1300, 1380, 1460), r[1:5]):
            txt(d, (x, y + 9), v, 25, WHITE, "bold", anchor="mm")

    y = bottom_y + 20
    gap = 18
    widths = (280, 300, 430, 210, 210)
    x = 32

    ex = inn.get("extras") or {}
    ext = extras(inn)
    partner = int(inn.get("partnership", 0) or 0)
    fow = inn.get("fall_of_wickets") or []

    striker = (match.get("current") or {}).get("striker_id")
    bowler = (match.get("current") or {}).get("bowler_id")

    def pname(uid, data, fallback):
        s = (data or {}).get(str(uid), {}) if uid is not None else {}
        return s.get("name") or fallback

    cards = [
        (
            "EXTRAS",
            str(ext),
            f"WD {ex.get('wides', 0)}  NB {ex.get('no_balls', 0)}  LB {ex.get('leg_byes', 0)}"
        ),
        (
            "PARTNERSHIP",
            f"{partner} RUNS",
            f"{int(inn.get('partnership_balls', 0) or 0)} BALLS"
        ),
        (
            "FALL OF WICKETS",
            ", ".join(
                f"{w.get('wicket')}-{w.get('score')}" for w in fow
            ) or "—",
            "WICKET TIMELINE"
        ),
        (
            "CURRENT BATTER",
            pname(striker, inn.get("batters"), "—"),
            "STRIKER"
        ),
        (
            "CURRENT BOWLER",
            pname(bowler, inn.get("bowlers"), "—"),
            "BOWLER"
        )
    ]

    colors = (BLUE, YELLOW, PURPLE, BLUE, PURPLE)

    for idx, (title, value, sub) in enumerate(cards):
        cw = widths[idx]

        box(
            d,
            (x, y, x + cw, y + 150),
            colors[idx],
            22,
            (5, 13, 30),
            4
        )

        fit(d, (x + 14, y + 12), title, cw - 28, 27, colors[idx], "title")
        fit(d, (x + 14, y + 55), value, cw - 28, 34, WHITE, "bold")
        fit(d, (x + 14, y + 108), sub, cw - 28, 20, MUTED, "semi")

        x += cw + gap

    txt(
        d,
        (W // 2, H - 42),
        "PLAY  •  ENJOY  •  REPEAT",
        35,
        WHITE,
        "title",
        anchor="mm"
    )

    out = BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()


async def send_over_scorecard(
    message,
    inn: dict,
    match: dict,
    end_of_over: bool = False
):
    """Send once, then edit the same group photo after every delivery."""
    try:
        from aiogram.types import BufferedInputFile, InputMediaPhoto

        data = await asyncio.to_thread(render_scorecard, match, inn)

        over_number = int(inn.get("legal_balls", 0) or 0) // 6

        if end_of_over:
            caption = (
                f"🏏 END OF OVER {over_number}  |  "
                f"{inn.get('runs', 0)}/{inn.get('wickets', 0)}  "
                f"({overs(inn.get('legal_balls', 0))} OVERS)"
            )
        else:
            caption = (
                f"🏏 LIVE SCORECARD  |  "
                f"{inn.get('runs', 0)}/{inn.get('wickets', 0)}  "
                f"({overs(inn.get('legal_balls', 0))})"
            )

        photo = BufferedInputFile(
            data,
            filename="telugu_rivalry_live_scorecard.png"
        )

        saved_id = match.get("scorecard_message_id")

        if saved_id:
            try:
                await message.bot.edit_message_media(
                    chat_id=message.chat.id,
                    message_id=int(saved_id),
                    media=InputMediaPhoto(
                        media=photo,
                        caption=caption
                    )
                )
                return
            except Exception as edit_error:
                print(
                    f"Scorecard edit failed; sending replacement: {edit_error}"
                )

        sent = await message.answer_photo(
            photo=photo,
            caption=caption
        )

        from bot.db import matches

        await matches.update_one(
            {"_id": match["_id"]},
            {"$set": {"scorecard_message_id": sent.message_id}}
        )

        match["scorecard_message_id"] = sent.message_id

    except Exception as exc:
        print(f"TCR scorecard image failed: {exc}")
