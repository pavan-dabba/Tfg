import asyncio
import random
from datetime import datetime, timedelta, timezone
from bson import ObjectId
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from bot.db import matches
from bot.keyboards import (
    host_claim_kb, join_kb, overs_kb, wickets_kb,
    yes_no_kb, weather_kb, player_select_kb,
    confirm_kb, toss_kb, bat_bowl_kb,
    toss_team_kb, odd_even_kb
)
from bot.services.formatting import mention
from bot.services.score_live_update import render_live_scorecard
from bot.services.event_media import send_event_media
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo
from html import escape as html_escape
from PIL import Image, ImageDraw, ImageFont
from aiogram.types import BufferedInputFile, InputMediaPhoto

router = Router()

async def active_match(chat_id):
    return await matches.find_one({"chat_id": chat_id, "status": {"$in": ["setup", "live"]}}, sort=[("created_at", -1)])

async def is_group_admin(bot, chat_id, user_id):
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in ("creator", "administrator")
    except Exception:
        return False

async def require_host(callback_or_message, match):
    return bool(match and callback_or_message.from_user.id == match.get("host_id"))

async def require_host_or_admin(callback_or_message, match):
    if await require_host(callback_or_message, match):
        return True
    return bool(match and await is_group_admin(callback_or_message.bot, match["chat_id"], callback_or_message.from_user.id))

async def roster_text(match):
    lines = [f"🎮 Host: {mention(match['host_id'], match.get('host_name','Host'))}", "", "👥 <b>PLAYERS — JOIN NOW!</b>"]
    for side, label in (("A", "🔵 Team A"), ("B", "🔴 Team B")):
        members = match["teams"][side]["members"]
        lines.append(f"\n<b>{label} ({len(members)} Members)</b>")
        lines.extend(f"{i}. {mention(p['user_id'], p['name'])}" for i, p in enumerate(members, 1))
        if not members:
            lines.append("— Empty —")
    lines += ["", "Players: /join_a or /join_b", "Host commands: /startmatch /add_a /add_b /swap /remove_player /extend"]
    return "\n".join(lines)

@router.message(Command("newmatch"))
async def newmatch(message: Message):
    # Block a new setup while this group already has a match in setup/live.
    existing = await active_match(message.chat.id)
    if existing:
        await message.reply("🏏 <b>Game already running!</b>\nPlease finish the current match before starting a new one.")
        return

    from bot.keyboards import main_menu_kb
    sent = await send_event_media(message, "welcome_banner", "🏏 <b>TFG CRICKET RIVALRY — Choose game mode:</b>")
    if not sent:
        await message.answer("🏏 <b>TFG CRICKET RIVALRY</b>\nChoose game mode:", reply_markup=main_menu_kb())
    else:
        await message.answer("Choose game mode:", reply_markup=main_menu_kb())

@router.callback_query(F.data == "mode:team")
async def team_mode(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("👥 <b>TEAM MATCH</b>\nWho will host? (Anyone can tap)", reply_markup=host_claim_kb())
    await callback.answer()

@router.callback_query(F.data == "claim_host")
async def claim_host(callback: CallbackQuery):
    chat_id = callback.message.chat.id
    existing = await active_match(chat_id)
    if existing:
        await callback.answer("A match is already active in this group!", show_alert=True)
        return
    now = datetime.now(timezone.utc)
    user = callback.from_user
    doc = {
        "chat_id": chat_id, "chat_title": callback.message.chat.title or "Group",
        "status": "setup", "stage": "lobby", "host_id": user.id,
        "host_name": user.full_name, "created_at": now,
        "join_deadline": now + timedelta(minutes=5),
        "teams": {"A": {"name": "Team A", "members": [], "captain_id": None},
                  "B": {"name": "Team B", "members": [], "captain_id": None}},
        "settings": {}, "innings": [], "current_innings": 0,
    }
    result = await matches.insert_one(doc)
    doc["_id"] = result.inserted_id
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(await roster_text(doc), reply_markup=join_kb())
    await callback.answer("You are the host!")


async def process_team_join(chat_id, user, side):
    if side not in ("A", "B"):
        return "invalid", None

    match = await active_match(chat_id)

    if not match or match.get("stage") != "lobby":
        return "closed", match

    now = datetime.now(timezone.utc)
    deadline = match.get("join_deadline")

    if deadline and now > deadline:
        return "expired", match

    uid = user.id

    # Prevent joining either team more than once.
    for team_side in ("A", "B"):
        if any(
            int(p.get("user_id", 0)) == uid
            for p in match["teams"][team_side]["members"]
        ):
            return "already_joined", match

    # Atomic update: the same user cannot join both teams,
    # even if two Join buttons are tapped almost simultaneously.
    result = await matches.update_one(
        {
            "_id": match["_id"],
            "stage": "lobby",
            "teams.A.members.user_id": {"$ne": uid},
            "teams.B.members.user_id": {"$ne": uid},
        },
        {
            "$push": {
                f"teams.{side}.members": {
                    "user_id": uid,
                    "name": user.full_name,
                    "is_ai": False
                }
            }
        }
    )

    if result.modified_count == 0:
        latest = await matches.find_one({"_id": match["_id"]})

        if latest and any(
            any(int(p.get("user_id", 0)) == uid
                for p in latest["teams"][s]["members"])
            for s in ("A", "B")
        ):
            return "already_joined", latest

        return "closed", latest

    updated_match = await matches.find_one({"_id": match["_id"]})
    return "joined", updated_match


async def send_join_result(message, status, match):
    if status == "joined":
        await message.answer(
            await roster_text(match),
            reply_markup=join_kb()
        )
    elif status == "already_joined":
        await message.answer("⚠️ You have already joined a team!")
    elif status == "expired":
        await message.answer(
            "⏱ Joining time is over. Ask the host to use /extend."
        )
    elif status == "invalid":
        await message.answer("❌ Invalid team selection.")
    else:
        await message.answer("❌ No open team lobby right now.")


@router.message(Command("join_a"))
async def join_a(message: Message):
    status, match = await process_team_join(
        message.chat.id, message.from_user, "A"
    )
    await send_join_result(message, status, match)


@router.message(Command("join_b"))
async def join_b(message: Message):
    status, match = await process_team_join(
        message.chat.id, message.from_user, "B"
    )
    await send_join_result(message, status, match)


@router.callback_query(F.data.startswith("join:"))
async def join_button(callback: CallbackQuery):
    side = callback.data.split(":", 1)[1]

    status, match = await process_team_join(
        callback.message.chat.id,
        callback.from_user,
        side
    )

    await callback.answer(
        "Joined Team A!" if status == "joined" and side == "A"
        else "Joined Team B!" if status == "joined" and side == "B"
        else "Already joined a team!" if status == "already_joined"
        else "Joining is closed!" if status in ("closed", "expired")
        else "Invalid team!",
        show_alert=status != "joined"
    )

    if status == "joined":
        await callback.message.answer(
            await roster_text(match),
            reply_markup=join_kb()
        )

@router.message(Command("leave"))
async def leave_team(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        await message.reply("❌ Use /leave in the match group only.")
        return

    match = await active_match(message.chat.id)

    # Leave is allowed ONLY during team joining lobby.
    if (
        not match
        or match.get("status") != "setup"
        or match.get("stage") != "lobby"
    ):
        await message.reply(
            "❌ You cannot leave after the match joining stage!"
        )
        return

    uid = message.from_user.id
    removed = False

    for side in ("A", "B"):
        members = match["teams"][side]["members"]

        before = len(members)

        match["teams"][side]["members"] = [
            player
            for player in members
            if player["user_id"] != uid
        ]

        if before != len(match["teams"][side]["members"]):
            removed = True

    if not removed:
        await message.reply("❌ You haven't joined any team.")
        return

    await matches.update_one(
        {
            "_id": match["_id"],
            "status": "setup",
            "stage": "lobby"
        },
        {
            "$set": {
                "teams": match["teams"]
            }
        }
    )

    updated = await active_match(message.chat.id)

    await message.answer(
        f"👋 {mention(uid, message.from_user.full_name)} left the team.\n\n"
        + await roster_text(updated),
        reply_markup=join_kb()
    )


@router.message(Command("extend"))
async def extend_join(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!"); return
    match["join_deadline"] = datetime.now(timezone.utc) + timedelta(minutes=1)
    await matches.update_one({"_id": match["_id"]}, {"$set": {"join_deadline": match["join_deadline"]}})
    await message.reply("⏱ Joining time extended by 5 minutes!")

@router.message(Command("startmatch"))
async def startmatch(message: Message):
    match = await active_match(message.chat.id)

    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!")
        return

    if (
        len(match["teams"]["A"]["members"]) < 1
        or len(match["teams"]["B"]["members"]) < 1
    ):
        await message.reply(
            "❌ Both teams must have at least 1 player to start the match."
        )
        return

    await matches.update_one(
        {"_id": match["_id"]},
        {"$set": {"stage": "overs"}}
    )

    await message.answer(
        f"🎮 Host: {mention(match['host_id'], match['host_name'])} choose overs:",
        reply_markup=overs_kb()
    )

@router.callback_query(F.data.startswith("overs:"))
async def choose_overs(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host(callback, match):
        await callback.answer(
            "Only Host Can Control This Game!",
            show_alert=True
        )
        return

    value = int(callback.data.split(":")[1])

    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "settings.overs": value,
                "stage": "wickets"
            }
        }
    )

    # Delete overs selection message and buttons
    await callback.message.delete()

    # Show wickets selection
    await callback.message.answer(
        f"✅ Overs: {value}\n"
        "🎯 Choose wickets per innings:",
        reply_markup=wickets_kb()
    )

    await callback.answer()

@router.callback_query(F.data.startswith("wickets:"))
async def choose_wickets(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host(callback, match):
        await callback.answer(
            "Only Host Can Control This Game!",
            show_alert=True
        )
        return

    raw = callback.data.split(":")[1]
    value = "auto" if raw == "auto" else int(raw)

    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "settings.wickets": value,
                "stage": "no_ball"
            }
        }
    )

    overs = match.get("settings", {}).get("overs", "—")
    wickets = "Auto (All Out)" if value == "auto" else value

    text = (
        f"✅ Overs: {overs}\n"
        f"🎯 Wickets: {wickets}\n\n"
        "🎯 No-Ball Rule ON or OFF?"
    )

    # Delete wickets selection message and buttons
    await callback.message.delete()

    # Show next setup step
    await callback.message.answer(
        text,
        reply_markup=yes_no_kb(
            "noball",
            "✅ No-Ball Rule ON",
            "🚫 No-Ball Rule OFF"
        )
    )

    await callback.answer()

@router.callback_query(F.data.startswith("noball:"))
async def choose_noball(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host(callback, match):
        await callback.answer(
            "Only Host Can Control This Game!",
            show_alert=True
        )
        return

    enabled = callback.data.endswith("on")

    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "settings.no_ball": enabled,
                "stage": "weather"
            }
        }
    )

    # Get previous match settings
    settings = match.get("settings", {})

    overs = settings.get("overs", "—")
    wickets_value = settings.get("wickets", "—")

    wickets = (
        "Auto (All Out)"
        if wickets_value == "auto"
        else wickets_value
    )

    no_ball_status = "ON" if enabled else "OFF"

    # Delete old No-Ball selection message
    await callback.message.delete()

    # Show updated details with Weather selection
    await callback.message.answer(
        f"✅ Overs: {overs}\n"
        f"🎯 Wickets: {wickets}\n"
        f"🎯 No-Ball Rule: {no_ball_status}\n\n"
        f"🌦️ Choose match weather:",
        reply_markup=weather_kb()
    )

    await callback.answer()


@router.callback_query(F.data.startswith("weather:"))
async def choose_weather(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host(callback, match):
        await callback.answer(
            "Only Host Can Control This Game!",
            show_alert=True
        )
        return

    weather = callback.data.split(":")[1]
    settings = match.get("settings", {})

    update = {
        "settings.weather": weather,
        "stage": "powerplay"
    }

    rain_note = ""

    # Rain rule: Reduce overs by 20% for 10-50 over matches
    overs = int(settings.get("overs", 0))

    if weather == "rainy" and 10 <= overs <= 50:
        original = overs
        reduced = max(1, int(original * 0.8))

        update["settings.original_overs"] = original
        update["settings.overs"] = reduced

        overs = reduced
        rain_note = (
            f"\n🌧️ Rain rule: Overs reduced "
            f"from {original} to {reduced}."
        )

    await matches.update_one(
        {"_id": match["_id"]},
        {"$set": update}
    )

    # Get match settings
    wickets_value = settings.get("wickets", "—")
    wickets = (
        "Auto (All Out)"
        if wickets_value == "auto"
        else wickets_value
    )

    no_ball = (
        "ON"
        if settings.get("no_ball", False)
        else "OFF"
    )

    weather_name = weather.title()

    text = (
        f"✅ Overs: {overs}\n"
        f"🎯 Wickets: {wickets}\n"
        f"🎯 No-Ball Rule: {no_ball}\n"
        f"🌦️ Weather: {weather_name}"
        f"{rain_note}\n\n"
        f"⚡ Power Play ON or OFF?"
    )

    # Delete old Weather selection message and buttons
    await callback.message.delete()

    # Show updated settings with Power Play buttons
    await callback.message.answer(
        text,
        reply_markup=yes_no_kb(
            "powerplay",
            "⚡ Power Play ON",
            "🚫 Power Play OFF"
        )
    )

    await callback.answer()


@router.callback_query(F.data.startswith("powerplay:"))
async def choose_powerplay(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host(callback, match):
        await callback.answer(
            "Only Host Can Control This Game!",
            show_alert=True
        )
        return

    enabled = callback.data.endswith("on")

    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "settings.power_play": enabled,
                "stage": "captains"
            }
        }
    )

    # Delete Power Play selection message and buttons
    await callback.message.delete()

    # Automatically show Team A and Team B captain selection
    for side in ("A", "B"):
        await callback.message.answer(
            f"👑 Choose Team {side} Captain:",
            reply_markup=player_select_kb(
                f"captain{side}",
                str(match["_id"]),
                match["teams"][side]["members"]
            )
        )

    await callback.answer()


@router.callback_query(F.data.startswith("captain"))
async def captain_selected(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host(callback, match):
        await callback.answer(
            "Only Host Can Control This Game!",
            show_alert=True
        )
        return

    parts = callback.data.split(":")
    side = parts[0][-1]
    uid = int(parts[-1])

    other = "B" if side == "A" else "A"

    if match["teams"][other].get("captain_id") == uid:
        await callback.answer(
            "One player cannot captain both teams.",
            show_alert=True
        )
        return

    team = match["teams"][side]

    player = next(
        (p for p in team["members"] if p["user_id"] == uid),
        None
    )

    if not player:
        await callback.answer("Player not found!", show_alert=True)
        return

    await matches.update_one(
        {"_id": match["_id"]},
        {"$set": {f"teams.{side}.captain_id": uid}}
    )
    # Remove captain selection buttons
    await callback.message.edit_reply_markup(reply_markup=None)

    match["teams"][side]["captain_id"] = uid

    captain = mention(uid, player["name"])

    await callback.answer("Captain Selected!")

    if side == "A":
        await callback.message.answer(
            f"🔵 <b>TEAM A CAPTAIN: {captain}</b>"
        )
    else:
        await callback.message.answer(
            f"🔴 <b>TEAM B CAPTAIN: {captain}</b>"
        )

    captain_a = match["teams"]["A"].get("captain_id")
    captain_b = match["teams"]["B"].get("captain_id")

    if captain_a and captain_b:
        await callback.message.answer(
            "👑 <b>BOTH TEAM CAPTAINS SELECTED!</b>\n\n"
            "🎲 <b>NOW IT'S TOSS TIME!</b>",
            reply_markup=toss_kb()
        )


def get_toss_side(match, user_id):
    if user_id == match.get("host_id"):
        return "HOST"

    for side in ("A", "B"):
        if match["teams"][side].get("captain_id") == user_id:
            return side

    return None


@router.callback_query(F.data.startswith("toss:"))
async def toss_result(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match:
        await callback.answer("No active match!", show_alert=True)
        return

    side = get_toss_side(match, callback.from_user.id)

    if not side:
        await callback.answer(
            "Only Host and Team Captains can control Toss!",
            show_alert=True
        )
        return

    action = callback.data.split(":")[1]

    # Dice mode
    if action == "dice":
        await callback.message.edit_reply_markup(reply_markup=None)

        if side == "HOST":
            await callback.message.answer(
                "🎲 <b>HOST: SELECT CALLING TEAM</b>",
                reply_markup=toss_team_kb()
            )
        else:
            await callback.message.answer(
                "🎲 <b>CHOOSE YOUR CALL!</b>",
                reply_markup=odd_even_kb(side)
            )

        await callback.answer()
        return

    # Normal Heads / Tails toss
    if action in ("heads", "tails"):
        await callback.message.edit_reply_markup(reply_markup=None)

        winner = random.choice(["A", "B"])

        await matches.update_one(
            {"_id": match["_id"]},
            {"$set": {
                "toss_winner": winner,
                "stage": "decision"
            }}
        )

        winning_team = match["teams"][winner]

        await callback.message.answer(
            f"🪙 Result: <b>{action.upper()}</b>\n\n"
            f"🏆 <b>{winning_team['name']} WON THE TOSS!</b>\n\n"
            "Choose Bat or Bowl:",
            reply_markup=bat_bowl_kb()
        )

        await callback.answer()
        return

    await callback.answer("Invalid toss option!")


@router.callback_query(F.data.startswith("toss_team:"))
async def toss_team_selected(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or callback.from_user.id != match.get("host_id"):
        await callback.answer(
            "Only Host can select the calling team!",
            show_alert=True
        )
        return

    side = callback.data.split(":")[1]

    if side not in ("A", "B"):
        await callback.answer("Invalid team!", show_alert=True)
        return

    await callback.message.edit_reply_markup(reply_markup=None)

    await callback.message.answer(
        f"🎲 <b>{match['teams'][side]['name']} SELECTED!</b>\n\n"
        "Choose ODD or EVEN:",
        reply_markup=odd_even_kb(side)
    )

    await callback.answer()

@router.callback_query(F.data.startswith("toss_call:"))
async def toss_call_result(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match:
        await callback.answer("No active match!", show_alert=True)
        return

    user_side = get_toss_side(match, callback.from_user.id)

    if not user_side:
        await callback.answer(
            "Only Host and Team Captains can control Toss!",
            show_alert=True
        )
        return

    _, side, call = callback.data.split(":")

    if side not in ("A", "B") or call not in ("odd", "even"):
        await callback.answer("Invalid call!", show_alert=True)
        return

    # Captains can only call for their own team.
    # Host can call for either selected team.
    if user_side != "HOST" and user_side != side:
        await callback.answer(
            "You can only call for your own team!",
            show_alert=True
        )
        return

    if match.get("stage") == "decision":
        await callback.answer("Toss already completed!", show_alert=True)
        return

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("🎲 Rolling Dice!")

    # Telegram native animated dice
    dice_message = await callback.bot.send_dice(
        chat_id=callback.message.chat.id,
        emoji="🎲"
    )

    dice_value = dice_message.dice.value

    # Wait for dice animation
    await asyncio.sleep(3)

    is_odd = dice_value % 2 == 1
    call_won = (
        (call == "odd" and is_odd)
        or (call == "even" and not is_odd)
    )

    winner = side if call_won else ("B" if side == "A" else "A")

    await matches.update_one(
        {"_id": match["_id"]},
        {"$set": {
            "toss_winner": winner,
            "toss_dice_value": dice_value,
            "toss_call": call,
            "stage": "decision"
        }}
    )

    winning_team = match["teams"][winner]
    calling_team = match["teams"][side]

    parity = "ODD" if is_odd else "EVEN"

    await callback.message.answer(
        "🎲 <b>TOSS RESULT</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🎯 Calling Team: <b>{calling_team['name']}</b>\n"
        f"📢 Call: <b>{call.upper()}</b>\n"
        f"🎲 Dice Number: <b>{dice_value}</b>\n"
        f"🔢 Result: <b>{parity}</b>\n\n"
        f"🏆 <b>{winning_team['name']} WON THE TOSS!</b>\n\n"
        "🏏 Choose Bat or Bowl:",
        reply_markup=bat_bowl_kb()
    )
    
@router.callback_query(F.data.startswith("decision:"))
async def bat_bowl_decision(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)
    if not match:
        await callback.answer("No active match", show_alert=True); return
    winner = match.get("toss_winner")
    if callback.from_user.id != match["teams"][winner].get("captain_id") and callback.from_user.id != match.get("host_id"):
        await callback.answer("Only Winning Captain Can Choose!", show_alert=True); return
    choice = callback.data.split(":")[1]
    batting = winner if choice == "bat" else ("B" if winner == "A" else "A")
    bowling = "B" if batting == "A" else "A"
    innings = {"number": 1, "batting": batting, "bowling": bowling, "runs": 0, "wickets": 0,
        "legal_balls": 0, "extras": {"wides": 0, "no_balls": 0, "byes": 0, "leg_byes": 0},
        "batters": {}, "bowlers": {}, "fall_of_wickets": [], "partnership": 0,
        "partnership_balls": 0, "partnership_milestones": [], "hat_trick_streak": 0}
    await matches.update_one({"_id": match["_id"]}, {"$set": {"innings": [innings], "current_innings": 1, "status": "live", "stage": "live"}})
    # LIVE SCORECARD: send and pin the first photo. Existing text scorecard remains below.
    try:
        live_match = await matches.find_one({"_id": match["_id"]})
        if live_match:
            await start_live_scorecard(
                callback.bot,
                callback.message.chat.id,
                live_match
            )
    except Exception as exc:
        print(f"Live scorecard start failed: {exc}")
    # Pre-match scorecard and complete team rosters.
    await callback.message.answer(
        "📊 <b>LIVE SCORECARD</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"🏏 {match['teams']['A']['name']}: 0/0 (0.0 ov)\n"
        f"⚾ {match['teams']['B']['name']}: 0/0 (0.0 ov)\n"
        f"\n🏆 <b>TEAM {batting} vs TEAM {bowling}</b>"
    )
    roster_lines = ["👥 <b>TEAM LISTS</b>"]
    for side in ("A", "B"):
        roster_lines.append(f"\n<b>{match['teams'][side]['name']} ({len(match['teams'][side]['members'])} Members)</b>")
        for index, player in enumerate(match["teams"][side]["members"], 1):
            crown = " 👑" if match["teams"][side].get("captain_id") == player["user_id"] else ""
            roster_lines.append(f"{index}. {mention(player['user_id'], player['name'])}{crown}")
    await callback.message.answer("\n".join(roster_lines))
    match_start_caption = (
        "🏏 <b>MATCH STARTS!</b>\n"
        f"Overs: {match['settings'].get('overs')} | "
        f"Wickets: {match['settings'].get('wickets')}\n"
        f"🏏 Batting: Team {batting} | "
        f"⚾ Bowling: Team {bowling}"
    )

    sent = await send_event_media(
        callback.message,
        "match_start",
        caption=match_start_caption
    )

    if not sent:
        await callback.message.answer(match_start_caption)

    from bot.handlers.game import begin_opening_selection
    updated = await matches.find_one({"_id": match["_id"]})
    await begin_opening_selection(callback.message, updated, batting, bowling)
    await callback.answer()

@router.message(Command("swap_innings"))
async def swap_innings(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!"); return
    if len(match.get("innings", [])) != 1 or match.get("stage") != "innings_break":
        await message.reply("First innings must be completed before /swap_innings."); return
    first = match["innings"][0]
    batting = first["bowling"]
    bowling = first["batting"]
    target = first["runs"] + 1
    second = {"number": 2, "batting": batting, "bowling": bowling, "target": target, "runs": 0, "wickets": 0,
        "legal_balls": 0, "extras": {"wides": 0, "no_balls": 0, "byes": 0, "leg_byes": 0},
        "batters": {}, "bowlers": {}, "fall_of_wickets": [], "partnership": 0,
        "partnership_balls": 0, "partnership_milestones": [], "hat_trick_streak": 0}
    await matches.update_one({"_id": match["_id"]}, {"$push": {"innings": second}, "$set": {"current_innings": 2, "stage": "live", "current": {}}})
    # Refresh the same pinned live scorecard for innings 2.
    try:
        await update_live_scorecard(message.bot, match["_id"])
    except Exception as exc:
        print(f"Live scorecard innings update failed: {exc}")
    
    batting_captain_id = match["teams"][batting].get("captain_id")
    bowling_captain_id = match["teams"][bowling].get("captain_id")

    batting_captain = next(
        (
            p for p in match["teams"][batting]["members"]
            if int(p["user_id"]) == int(batting_captain_id)
        ),
        None
    )

    bowling_captain = next(
        (
            p for p in match["teams"][bowling]["members"]
            if int(p["user_id"]) == int(bowling_captain_id)
        ),
        None
    )

    batting_captain_mention = (
        mention(batting_captain["user_id"], batting_captain["name"])
        if batting_captain else "Not set"
    )

    bowling_captain_mention = (
        mention(bowling_captain["user_id"], bowling_captain["name"])
        if bowling_captain else "Not set"
    )

    innings_2_caption = (
        "⚡ <b>INNINGS 2 STARTS!</b>\n\n"
        f"Team {batting} need {target} runs to win\n\n"
        f"🏏 Batting: Team {batting}\n"
        f"👑 Captain: {batting_captain_mention}\n"
        f"⚾ Bowling: Team {bowling}\n"
        f"👑 Captain: {bowling_captain_mention}"
    )

    sent = await send_event_media(
        message,
        "innings_2",
        caption=innings_2_caption
    )

    if not sent:
        await message.answer(
            innings_2_caption,
            parse_mode="HTML"
        )

    updated = await matches.find_one({"_id": match["_id"]})
    from bot.handlers.game import begin_opening_selection
    await begin_opening_selection(message, updated, batting, bowling)

@router.message(Command("change_host"))
async def change_host(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host_or_admin(message, match):
        await message.reply("❌ Only Host or Group Admin Can Change Host!"); return
    players = match["teams"]["A"]["members"] + match["teams"]["B"]["members"]
    await message.answer("👑 Choose new host:", reply_markup=player_select_kb("newhost", str(match["_id"]), players))

@router.callback_query(F.data.startswith("newhost:"))
async def newhost(callback: CallbackQuery):
    match = await active_match(callback.message.chat.id)

    if not match or not await require_host_or_admin(callback, match):
        await callback.answer(
            "Only Host or Group Admin!",
            show_alert=True
        )
        return

    uid = int(callback.data.split(":")[-1])

    player = next(
        (
            p for s in ("A", "B")
            for p in match["teams"][s]["members"]
            if p["user_id"] == uid
        ),
        None
    )

    if not player:
        await callback.answer("Player not found", show_alert=True)
        return

    # Update new host
    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "host_id": uid,
                "host_name": player["name"]
            }
        }
    )

    # Delete Choose new host message and buttons
    try:
        await callback.message.delete()
    except Exception as exc:
        print(f"Host selection message delete failed: {exc}")

    # Announce new host
    await callback.message.answer(
        f"👑 New Host: {mention(uid, player['name'])}"
    )

    await callback.answer()

@router.message(Command("endgame"))
async def endgame(message: Message):
    match = await active_match(message.chat.id)

    if not match:
        await message.reply("❌ No active match.")
        return

    # Keep existing Host / Group Admin permission.
    if not await require_host_or_admin(message, match):
        await message.reply(
            "❌ Only Host or Group Admin Can End This Match!"
        )
        return

    # Generate a random confirmation number.
    number = random.randint(1000, 9999)

    await matches.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "endgame_confirmation": {
                    "user_id": message.from_user.id,
                    "number": number,
                    "verified": False
                }
            }
        }
    )

    await message.reply(
        "⚠️ <b>MATCH END CONFIRMATION</b>\n\n"
        "To end this match, enter the number below:\n\n"
        f"🔐 <code>{number}</code>\n\n"
        "Only the person who requested /endgame can confirm."
    )


@router.message(
    F.chat.type.in_({"group", "supergroup"}),
    F.text.regexp(r"^[0-9]{4}$")
)
async def endgame_number_check(message: Message):
    match = await active_match(message.chat.id)

    if not match:
        return

    pending = match.get("endgame_confirmation")

    if not pending:
        return

    # Only the person who issued /endgame can enter the number.
    if message.from_user.id != pending.get("user_id"):
        return

    entered_number = int(message.text)

    if entered_number != pending.get("number"):
        await message.reply(
            "❌ Wrong confirmation number. Try again."
        )
        return

    await matches.update_one(
        {
            "_id": match["_id"],
            "endgame_confirmation.user_id": message.from_user.id,
            "endgame_confirmation.number": entered_number
        },
        {
            "$set": {
                "endgame_confirmation.verified": True
            }
        }
    )

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ CONFIRM END",
                    callback_data=f"endgame:confirm:{match['_id']}"
                ),
                InlineKeyboardButton(
                    text="❌ CANCEL",
                    callback_data=f"endgame:cancel:{match['_id']}"
                )
            ]
        ]
    )

    await message.reply(
        "⚠️ <b>ARE YOU SURE YOU WANT TO END THIS MATCH?</b>\n\n"
        "Confirm — Match will end.\n"
        "Cancel — Match will continue.",
        reply_markup=keyboard
    )

@router.callback_query(F.data.startswith("endgame:"))
async def endgame_confirmation_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    action = parts[1]
    match_id = parts[2]

    try:
        object_id = ObjectId(match_id)
    except Exception:
        await callback.answer("Invalid match!", show_alert=True)
        return

    match = await matches.find_one({
        "_id": object_id,
        "status": {"$in": ["setup", "live"]}
    })

    if not match:
        await callback.answer("Match is no longer active!", show_alert=True)
        return

    pending = match.get("endgame_confirmation")

    if not pending or not pending.get("verified"):
        await callback.answer("Confirmation expired!", show_alert=True)
        return

    # Only the original /endgame sender can use these buttons.
    if callback.from_user.id != pending.get("user_id"):
        await callback.answer(
            "⛔ Only the person who requested /endgame can use this!",
            show_alert=True
        )
        return

    if action == "cancel":
        await matches.update_one(
            {
                "_id": object_id,
                "endgame_confirmation.user_id": callback.from_user.id
            },
            {
                "$unset": {
                    "endgame_confirmation": ""
                }
            }
        )

        await callback.message.edit_text(
            "❌ <b>ENDGAME CANCELLED!</b>\n\n"
            "🏏 Match will continue."
        )

        await callback.answer("Match ending cancelled!")
        return

    if action == "confirm":
        result = await matches.update_one(
            {
                "_id": object_id,
                "status": {"$in": ["setup", "live"]},
                "endgame_confirmation.user_id": callback.from_user.id,
                "endgame_confirmation.verified": True
            },
            {
                "$set": {
                    "status": "ended",
                    "stage": "ended",
                    "ended_at": datetime.now(timezone.utc),
                    "ended_by": callback.from_user.id
                },
                "$unset": {
                    "endgame_confirmation": ""
                }
            }
        )

        if result.modified_count == 0:
            await callback.answer(
                "Match already ended or confirmation expired!",
                show_alert=True
            )
            return

        await callback.message.edit_text(
            "🏁 <b>MATCH ENDED SUCCESSFULLY!</b>\n\n"
            "✅ Confirmed by the requester.\n"
            "📊 Match history and statistics preserved."
        )

        await callback.answer("Match ended!")

# Host-only roster management. /add_a and /add_b are used by replying to a player's message.
@router.message(Command("add_a", "add_b"))
async def add_player_command(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!")
        return

    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Reply to the player's message with /add_a or /add_b.")
        return

    command = message.text.split(maxsplit=1)[0].split("@")[0].lower()
    side = "A" if command == "/add_a" else "B"

    user = message.reply_to_message.from_user

    if any(
        p["user_id"] == user.id
        for s in ("A", "B")
        for p in match["teams"][s]["members"]
    ):
        await message.reply("That player is already in a team.")
        return

    match["teams"][side]["members"].append({
        "user_id": user.id,
        "name": user.full_name,
        "is_ai": False
    })

    await matches.update_one(
        {"_id": match["_id"]},
        {"$set": {"teams": match["teams"]}}
    )

    await message.answer(
        await roster_text(match),
        reply_markup=join_kb()
    )
    
@router.message(Command("remove_player"))
async def remove_player_command(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!"); return
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Reply to the player's message with /remove_player."); return
    uid = message.reply_to_message.from_user.id
    removed = False
    for side in ("A", "B"):
        before = len(match["teams"][side]["members"])
        match["teams"][side]["members"] = [p for p in match["teams"][side]["members"] if p["user_id"] != uid]
        removed = removed or before != len(match["teams"][side]["members"])
        if match["teams"][side].get("captain_id") == uid:
            match["teams"][side]["captain_id"] = None
    if not removed:
        await message.reply("Player not found in either team."); return
    await matches.update_one({"_id": match["_id"]}, {"$set": {"teams": match["teams"]}})
    await message.answer(await roster_text(match), reply_markup=join_kb())

@router.message(Command("swap"))
async def swap_players_command(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!"); return
    if not message.reply_to_message or not message.reply_to_message.from_user or not message.text.split()[1:]:
        await message.reply("Reply to the first player and use /swap SECOND_PLAYER_ID."); return
    first_id = message.reply_to_message.from_user.id
    try:
        second_id = int(message.text.split()[1])
    except ValueError:
        await message.reply("Use the second player's numeric Telegram ID."); return
    first_side = next((s for s in ("A", "B") if any(p["user_id"] == first_id for p in match["teams"][s]["members"])), None)
    second_side = next((s for s in ("A", "B") if any(p["user_id"] == second_id for p in match["teams"][s]["members"])), None)
    if not first_side or not second_side or first_side == second_side:
        await message.reply("Both players must be in opposite teams."); return
    p1 = next(p for p in match["teams"][first_side]["members"] if p["user_id"] == first_id)
    p2 = next(p for p in match["teams"][second_side]["members"] if p["user_id"] == second_id)
    match["teams"][first_side]["members"].remove(p1); match["teams"][second_side]["members"].remove(p2)
    match["teams"][first_side]["members"].append(p2); match["teams"][second_side]["members"].append(p1)
    await matches.update_one({"_id": match["_id"]}, {"$set": {"teams": match["teams"]}})
    await message.answer("🔄 Players swapped successfully!\n" + await roster_text(match))

@router.message(Command("add_ai_a", "add_ai_b"))
async def add_ai_command(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!"); return
    side = "A" if message.text.split()[0].endswith("add_ai_a") else "B"
    ai_count = sum(1 for p in match["teams"][side]["members"] if p.get("is_ai")) + 1
    ai_id = -random.randint(100000, 999999999)
    match["teams"][side]["members"].append({"user_id": ai_id, "name": f"AI Player {ai_count}", "is_ai": True})
    await matches.update_one({"_id": match["_id"]}, {"$set": {"teams": match["teams"]}})
    await message.answer(await roster_text(match))

@router.message(Command("remove_ai"))
async def remove_ai_command(message: Message):
    match = await active_match(message.chat.id)
    if not match or not await require_host(message, match):
        await message.reply("❌ Only Host Can Control This Game!"); return
    removed = 0
    for side in ("A", "B"):
        before = len(match["teams"][side]["members"])
        match["teams"][side]["members"] = [p for p in match["teams"][side]["members"] if not p.get("is_ai")]
        removed += before - len(match["teams"][side]["members"])
    await matches.update_one({"_id": match["_id"]}, {"$set": {"teams": match["teams"]}})
    await message.answer(f"🤖 Removed {removed} AI player(s).\n" + await roster_text(match))


# ---------------------------------------------------------------------------
# TFG LIVE SCORECARD - additive feature; existing scorecards and messages stay.
# ---------------------------------------------------------------------------

def _live_font(size, bold=False):
    root = Path(__file__).resolve().parents[2]
    name = "Roboto-Bold.ttf" if bold else "Roboto-Regular.ttf"
    try:
        return ImageFont.truetype(str(root / "fonts" / name), size)
    except OSError:
        return ImageFont.load_default()


def _live_text(draw, xy, value, size, fill=(245, 245, 245), bold=False, anchor=None):
    draw.text(xy, str(value), font=_live_font(size, bold), fill=fill, anchor=anchor)


def _live_over(balls):
    balls = int(balls or 0)
    return f"{balls // 6}.{balls % 6}"


def _live_percentages(match, innings):
    if match.get("status") == "ended":
        winner = (match.get("final_result") or {}).get("winner")
        if winner == "A":
            return 100, 0
        if winner == "B":
            return 0, 100
        return 50, 50

    if int(match.get("current_innings", 1) or 1) < 2:
        return 0, 0

    batting = innings.get("batting", "A")
    target = int(innings.get("target", 0) or 0)
    runs = int(innings.get("runs", 0) or 0)
    wickets = int(innings.get("wickets", 0) or 0)
    balls_used = int(innings.get("legal_balls", 0) or 0)
    overs = int(match.get("settings", {}).get("overs", 20) or 20)
    balls_left = max(0, overs * 6 - balls_used)
    wicket_setting = match.get("settings", {}).get("wickets", 10)
    try:
        max_wickets = int(wicket_setting)
    except (TypeError, ValueError):
        max_wickets = max(1, len(match.get("teams", {}).get(batting, {}).get("members", [])) - 1)
    wickets_left = max(0, max_wickets - wickets)
    needed = max(0, target - runs)

    if needed <= 0:
        batting_pct = 100
    elif balls_left == 0 or wickets_left == 0:
        batting_pct = 0
    else:
        required_rate = needed * 6 / balls_left
        rate_factor = (8.0 - required_rate) / 3.0
        wicket_factor = wickets_left / max(1, max_wickets)
        batting_pct = max(1, min(99, round(50 + rate_factor * 22 + (wicket_factor - 0.5) * 25)))

    return (batting_pct, 100 - batting_pct) if batting == "A" else (100 - batting_pct, batting_pct)


def _live_caption(match):
    teams = match.get("teams", {})
    lines = ["📊 TFG CRICKET RIVALRY — LIVE SCORECARD", ""]
    for side in ("A", "B"):
        team = teams.get(side, {})
        lines.append(f"👥 TEAM {side} — {team.get('name', 'Team ' + side)}")
        for player in team.get("members", []):
            lines.append("• " + str(player.get("name", "Player")))
        lines.append("")
    lines.append("📅 " + datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y | %I:%M %p IST"))
    caption = "\n".join(lines)
    return caption if len(caption) <= 1024 else caption[:1000] + "\n… (full roster shown in image)"


def _render_live_scorecard(match):
    innings_list = match.get("innings", [])
    current_no = int(match.get("current_innings", 1) or 1)
    current_innings = innings_list[current_no - 1] if len(innings_list) >= current_no else {}
    teams = match.get("teams", {})
    current = match.get("current") or {}
    batting_side = current_innings.get("batting", "A")
    bowling_side = current_innings.get("bowling", "B")
    batting_team = teams.get(batting_side, {})
    bowling_team = teams.get(bowling_side, {})
    batting_members = batting_team.get("members", [])
    bowling_members = bowling_team.get("members", [])
    batters = current_innings.get("batters") or {}
    bowlers = current_innings.get("bowlers") or {}
    striker_id = str(current.get("striker_id", ""))
    non_striker_id = str(current.get("non_striker_id", ""))
    bowler_id = str(current.get("bowler_id", ""))

    def team_score(side):
        inn = next((x for x in innings_list if x.get("batting") == side), {})
        return f"{inn.get('runs', 0)}/{inn.get('wickets', 0)} ({_live_over(inn.get('legal_balls', 0))} ov)"

    row_h = 42
    height = 650 + max(1, len(batting_members)) * row_h + max(1, len(bowling_members)) * row_h
    width = 1500
    image = Image.new("RGB", (width, height), (8, 8, 13))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((25, 18, width - 25, height - 18), radius=42, fill=(31, 32, 34))

    _live_text(draw, (75, 42), "TFG Cricket Rivalry", 43, (75, 220, 100), True)
    _live_text(draw, (width - 75, 48), "ADMIN", 34, (75, 220, 100), True, "ra")
    _live_text(draw, (75, 112), "LIVE SCORECARD", 58, (245, 245, 245), True)
    draw.line((70, 195, width - 70, 195), fill=(235, 235, 235), width=6)
    _live_text(draw, (75, 235), f"TEAM A: {team_score('A')}", 43)
    _live_text(draw, (75, 300), f"TEAM B: {team_score('B')}", 43)

    y = 385
    _live_text(draw, (75, y), f"BATTING — {batting_team.get('name', 'Team ' + batting_side)}", 34, (255, 195, 55), True)
    y += 55
    for player in batting_members:
        uid = str(player.get("user_id"))
        stats = batters.get(uid)
        if not stats:
            status, color = "DNB", (165, 165, 170)
        elif stats.get("out"):
            status, color = "OUT", (235, 75, 75)
        elif uid == striker_id:
            status, color = "STRIKER", (75, 220, 100)
        elif uid == non_striker_id:
            status, color = "NON-STRIKER", (75, 220, 100)
        else:
            status, color = "BATTED", (245, 245, 245)
        _live_text(draw, (95, y), player.get("name", "Player"), 27)
        _live_text(draw, (width - 95, y), f"{status}  {int((stats or {}).get('runs', 0))} ({int((stats or {}).get('balls', 0))})", 25, color, True, "ra")
        y += row_h

    y += 25
    _live_text(draw, (75, y), f"BOWLING — {bowling_team.get('name', 'Team ' + bowling_side)}", 34, (255, 195, 55), True)
    y += 55
    for player in bowling_members:
        uid = str(player.get("user_id"))
        stats = bowlers.get(uid)
        if uid == bowler_id:
            status, color = "CURRENT BOWLER", (75, 220, 100)
        elif stats:
            status, color = f"{_live_over(stats.get('legal_balls', 0))} ov  {stats.get('wickets', 0)} W", (245, 245, 245)
        else:
            status, color = "WAITING", (165, 165, 170)
        _live_text(draw, (95, y), player.get("name", "Player"), 27)
        _live_text(draw, (width - 95, y), status, 25, color, True, "ra")
        y += row_h

    y += 35
    a_pct, b_pct = _live_percentages(match, current_innings)
    bw = 625
    draw.rounded_rectangle((65, y, 65 + bw, y + 105), radius=24, fill=(20, 70, 35), outline=(75, 220, 100), width=4)
    draw.rounded_rectangle((width - 65 - bw, y, width - 65, y + 105), radius=24, fill=(75, 25, 30), outline=(235, 75, 75), width=4)
    _live_text(draw, (95, y + 52), f"TEAM A  {a_pct:02d}%", 39, (255, 255, 255), True, "lm")
    _live_text(draw, (width - 95, y + 52), f"TEAM B  {b_pct:02d}%", 39, (255, 255, 255), True, "rm")
    footer_y = y + 140
    _live_text(draw, (75, footer_y), f"{teams.get('A', {}).get('name', 'Team A')} vs {teams.get('B', {}).get('name', 'Team B')}", 35, (245, 245, 245), True)
    now = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y | %I:%M %p")
    _live_text(draw, (width - 75, footer_y + 5), now, 25, (165, 165, 170), False, "ra")

    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


async def start_live_scorecard(bot, chat_id, match):
    photo = BufferedInputFile(_render_live_scorecard(match), filename="tfg_live_scorecard.png")
    sent = await bot.send_photo(chat_id=chat_id, photo=photo, caption=html_escape(_live_caption(match)))
    try:
        await bot.pin_chat_message(chat_id=chat_id, message_id=sent.message_id, disable_notification=True)
    except Exception as exc:
        print(f"Live scorecard pin failed: {exc}")
    await matches.update_one(
        {"_id": match["_id"]},
        {"$set": {"live_score_message_id": sent.message_id, "live_score_chat_id": chat_id}}
    )
    return sent


async def update_live_scorecard(bot, match_id):
    latest = await matches.find_one({"_id": match_id})
    if not latest:
        return
    message_id = latest.get("live_score_message_id")
    chat_id = latest.get("live_score_chat_id", latest.get("chat_id"))
    if not message_id or not chat_id:
        return
    photo = BufferedInputFile(_render_live_scorecard(latest), filename="tfg_live_scorecard.png")
    try:
        await bot.edit_message_media(
            chat_id=chat_id,
            message_id=message_id,
            media=InputMediaPhoto(media=photo, caption=html_escape(_live_caption(latest)))
        )
    except Exception as exc:
        print(f"Live scorecard update failed: {exc}")
