"""User-editable media slots. Use Telegram file_id strings or local paths in media/."""
from pathlib import Path
from aiogram.types import FSInputFile

MEDIA = {
    # WELCOME BANNER PHOTO
    "welcome_banner": None,

    # MATCH VIDEOS
    "match_start": "media/match_start.mp4",
    "innings_break": "media/innings_break.mp4",
    "innings_2": "media/innings_2.mp4",

    # MP4 EVENT VIDEOS
    "dot": "media/dot.mp4",
    "run_1": "media/run_1.mp4",
    "run_2": "media/run_2.mp4",
    "run_3": "media/run_3.mp4",
    "four": "media/four.mp4",
    "run_5": "media/run_5.mp4",
    "six": "media/six.mp4",
    "bowler_sent": "media/bowler_sent.mp4",
    "wicket": "media/wicket.mp4",
    "no_ball": "media/no_ball.mp4",
    "fifty": "media/fifty.mp4",
    "hundred": "media/hundred.mp4",
    "one_fifty": "media/one_fifty.mp4",
    "host_calling": "media/host_calling.mp4",
    "two_hundred": "media/two_hundred.mp4",
    "partnership_50": "media/partnership_50.mp4",
    "partnership_100": "media/partnership_100.mp4",
    "partnership_150": "media/partnership_150.mp4",
    "hat_trick": "media/hat_trick.mp4",

    # MATCH RESULT VIDEO
    "match_result": "media/match_result.mp4",
}

MEDIA_KIND = {
    "welcome_banner": "photo",
    "match_start": "video",
    "innings_break": "video",
    "innings_2": "video",
    "match_result": "video",

    "dot": "video",
    "run_1": "video",
    "run_2": "video",
    "run_3": "video",
    "four": "video",
    "run_5": "video",
    "six": "video",
    "bowler_sent": "video",
    "wicket": "video",
    "no_ball": "video",
    "fifty": "video",
    "hundred": "video",
    "one_fifty": "video",
    "host_calling": "video",
    "two_hundred": "video",
    "partnership_50": "video",
    "partnership_100": "video",
    "partnership_150": "video",
    "hat_trick": "video",
}



async def send_event_media(message, key: str, caption: str | None = None, chat_id=None):
    value = MEDIA.get(key)

    if not value:
        return False

    try:
        path = Path(value) if isinstance(value, str) else None
        file = FSInputFile(path) if path and path.is_file() else value

        kind = MEDIA_KIND.get(key, "video")

        if path and path.suffix.lower() in (".jpg", ".jpeg", ".png"):
            kind = "photo"
        elif path and path.suffix.lower() in (".gif", ".webp"):
            kind = "animation"
        elif path and path.suffix.lower() == ".mp4":
            kind = "video"

        target = chat_id or message.chat.id

        if kind == "animation":
            await message.bot.send_animation(
                chat_id=target,
                animation=file,
                caption=caption
            )
        elif kind == "photo":
            await message.bot.send_photo(
                chat_id=target,
                photo=file,
                caption=caption
            )
        else:
            await message.bot.send_video(
                chat_id=target,
                video=file,
                caption=caption
            )

        return True

    except Exception as exc:
        print(f"Media slot '{key}' failed: {exc}")
        return False
