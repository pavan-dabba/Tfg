from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.filters.command import CommandObject

from bot.services.formatting import help_text

router = Router()

PHOTO_URL = "https://graph.org/file/95f62e5a1022db7400623-543a935a26d44e8de3.jpg"


def start_menu_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📖 HELP & COMMANDS",
                    callback_data="start:help",
                )
            ],
            [
                InlineKeyboardButton(
                    text="➕ ADD ME IN GROUP",
                    url="https://t.me/Cricketzdemobot?startgroup=true",
                ),
                InlineKeyboardButton(
                    text="👑 OWNER",
                    url="https://t.me/FuckTelegramDa",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="TCR GROUP",
                    url="https://t.me/Telugu_Cricket_Rivalry_Group",
                ),
                InlineKeyboardButton(
                    text="TFG GROUP",
                    url="https://t.me/Telugu_groups_friends_chattings",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="TCR",
                    url="https://t.me/Telugu_Cricket_Rivalry",
                ),
                InlineKeyboardButton(
                    text="🌐 PV NETWORK",
                    url="https://t.me/pv_network901",
                ),
            ],
        ]
    )


@router.message(CommandStart())
async def start_cmd(message: Message, command: CommandObject):
    args = command.args or ""

    # Bowler DM deep link
    if args.startswith("bowl_"):
        from bot.handlers.game import bowl_deep_link
        await bowl_deep_link(message, command)
        return

    # Welcome screen only in private DM
    if message.chat.type != "private":
        return

    await message.answer_photo(
        photo=PHOTO_URL,
        caption=(
            "🏏 <b>WELCOME TO TELUGU CRICKET RIVALRY!</b>\n\n"
            "🔥 𝖸𝗈𝗎𝗋 𝖴𝗅𝗍𝗂𝗆𝖺𝗍𝖾 𝖳𝖾𝗅𝖾𝗀𝗋𝖺𝗆 𝖧𝖺𝗇𝖽 𝖢𝗋𝗂𝖼𝗄𝖾𝗍 𝖤𝗑𝗉𝖾𝗋𝗂𝖾𝗇𝖼𝖾!\n\n"
            "⚔️ 𝖢𝗋𝖾𝖺𝗍𝖾 𝖳𝖾𝖺𝗆𝗌\n"
            "🏆 𝖯𝗅𝖺𝗒 𝖬𝖺𝗍𝖼𝗁𝖾𝗌\n"
            "🎯 𝖫𝗂𝗏𝖾 𝖲𝖼𝗈𝗋𝖾 𝖴𝗉𝖽𝖺𝗍𝖾𝗌\n"
            "🎥 𝖢𝗋𝗂𝖼𝗄𝖾𝗍 𝖵𝗂𝖽𝖾𝗈𝗌 & 𝖢𝖾𝗅𝖾𝖻𝗋𝖺𝗍𝗂𝗈𝗇𝗌\n\n"
            "⚡ <b>𝖯𝗈𝗐𝖾𝗋𝖾𝖽 𝖻𝗒 𝖳𝖾𝗅𝗎𝗀𝗎</b> ⚡"
        ),
        reply_markup=start_menu_kb(),
    )


@router.callback_query(F.data == "start:help")
async def start_help_callback(callback: CallbackQuery):
    await callback.message.answer(help_text())
    await callback.answer()


@router.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(help_text())
