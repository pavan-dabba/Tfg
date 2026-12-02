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
                    url="https://t.me/your_link",
                ),
                InlineKeyboardButton(
                    text="👑 OWNER",
                    url="https://t.me/your_link",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💬 SUPPORT",
                    url="https://t.me/your_link",
                ),
                InlineKeyboardButton(
                    text="📢 UPDATES",
                    url="https://t.me/your_link",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💻 SOURCE",
                    url="https://t.me/your_link",
                ),
                InlineKeyboardButton(
                    text="🌐 PV NETWORK",
                    url="https://t.me/your_link",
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
            "🏏 <b>WELCOME TO TFG CRICKET RIVALRY!</b>\n\n"
            "🔥 Your Ultimate Telegram Hand Cricket Experience!\n\n"
            "⚔️ Create Teams\n"
            "🏆 Play Matches\n"
            "🎯 Live Score Updates\n"
            "🎥 Cricket Videos & Celebrations\n\n"
            "⚡ <b>Powered by Telugu</b> ⚡"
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
