"""Editable random ball-by-ball commentary captions for TFG Cricket Rivalry."""
import random
from html import escape

from bot.services.formatting import mention
from bot.services.statistics import overs_text

# Add as many caption choices as you like under each number.
# The bot randomly chooses one entry for every delivery.
CAPTIONS = {
    0: [
        "Dot ball! Excellent bowling!",
        "No run! What a delivery!",
        "Beaten! A perfect dot ball!",
    ],
    1: [
        "One run! Smart running!",
        "Just a single!",
        "Quick single taken!",
    ],
    2: [
        "Two runs! Great running between the wickets!",
        "Excellent placement! They come back for two!",
    ],
    3: [
        "Three runs! Brilliant running!",
        "They take three! Excellent teamwork!",
    ],
    4: [
        "FOUR! What a beautiful shot!",
        "Boundary! Pure class!",
        "Cracked away for four!",
    ],
    5: [
        "Five runs! Rare overthrow!",
        "Five runs! What an unexpected bonus!",
    ],
    6: [
        "SIX! Out of the park!",
        "Massive six! What a hit!",
        "That is huge! Maximum!",
    ],
    "wicket": [
        "WICKET! What a breakthrough!",
        "Gone! The bowler wins this battle!",
        "Huge wicket! The crowd erupts!",
    ],
    "no_ball": [
        "NO-BALL! An extra run for the batting side!",
        "No-ball called! Free hit coming up!",
    ],
}


def build_ball_caption(
    *, result_number, is_wicket, is_no_ball, batter, bowler,
    batter_stats, bowler_stats, innings
):
    """Build the scoreboard-style caption shown below each ball video."""
    if is_wicket:
        result_title = "💥 WICKET!"
        commentary_key = "wicket"
    elif is_no_ball:
        result_title = f"🚫 NO-BALL ({result_number})!"
        commentary_key = "no_ball"
    else:
        result_title = f"✨ {result_number}!"
        commentary_key = result_number

    choices = CAPTIONS.get(commentary_key) or ["Good delivery!"]
    commentary = random.choice(choices)

    batter_name = mention(batter["user_id"], batter["name"])
    bowler_name = mention(bowler["user_id"], bowler["name"])

    return (
        f"{result_title}\n"
        f"🏏 👑 {batter_name} 👑 🔥\n\n"
        f"{escape(commentary)}\n\n"
        f"<b>Total: {int(innings.get('runs', 0))}</b>\n\n"
        f"🏏 {batter_name} : "
        f"{int(batter_stats.get('runs', 0))}"
        f"({int(batter_stats.get('balls', 0))}b) | "
        f"🎯 {bowler_name} : "
        f"{overs_text(int(bowler_stats.get('legal_balls', 0)))} "
        f"({int(bowler_stats.get('wickets', 0))}wkt)"
    )
