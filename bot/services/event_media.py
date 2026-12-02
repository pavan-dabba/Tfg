
"""User-editable media slots. Use Telegram file_id strings or local paths in media/."""
from pathlib import Path
from aiogram.types import FSInputFile

MEDIA = {
    # WELCOME BANNER PHOTO
    "welcome_banner": None,

    # MATCH VIDEOS - unchanged
    "match_start": None,
    "innings_break": None,
    "innings_2": None,

    # MP3 SOUND EFFECTS
    "dot": "media/dot.mp3",
    "run_1": "media/run_1.mp3",
    "run_2": "media/run_2.mp3",
    "run_3": "media/run_3.mp3",
    "four": "media/four.mp3",
    "run_5": "media/run_5.mp3",
    "six": "media/six.mp3",
    "wicket": "media/wicket.mp3",
    "no_ball": "media/no_ball.mp3",
    "fifty": "media/fifty.mp3",
    "hundred": "media/hundred.mp3",
    "one_fifty": "media/one_fifty.mp3",
    "two_hundred": "media/two_hundred.mp3",
    "partnership_50": "media/partnership_50.mp3",
    "partnership_100": "media/partnership_100.mp3",
    "partnership_150": "media/partnership_150.mp3",
    "hat_trick": "media/hat_trick.mp3",

    # MATCH RESULT VIDEO - unchanged
    "match_result": None,
}

# Telegram file_id media types
MEDIA_KIND = {
    "welcome_banner": "photo",
    "innings_2": "video",

    "dot": "audio",
    "run_1": "audio",
    "run_2": "audio",
    "run_3": "audio",
    "four": "audio",
    "run_5": "audio",
    "six": "audio",
    "wicket": "audio",
    "no_ball": "audio",
    "fifty": "audio",
    "hundred": "audio",
    "one_fifty": "audio",
    "two_hundred": "audio",
    "partnership_50": "audio",
    "partnership_100": "audio",
    "partnership_150": "audio",
    "hat_trick": "audio",
}


async def send_event_media(message, key: str, caption: str | None = None):
    value = MEDIA.get(key)

    if not value:
        return False

    try:
        path = Path(value) if isinstance(value, str) else None
        file = FSInputFile(path) if path and path.is_file() else value

        kind = MEDIA_KIND.get(key, "video")

        if path and path.suffix.lower() == ".mp3":
            kind = "audio"
        elif path and path.suffix.lower() in (".gif", ".webp"):
            kind = "animation"
        elif path and path.suffix.lower() in (".jpg", ".jpeg", ".png"):
            kind = "photo"

        if kind == "audio":
            await message.answer_audio(file, caption=caption)
        elif kind == "animation":
            await message.answer_animation(file, caption=caption)
        elif kind == "photo":
            await message.answer_photo(file, caption=caption)
        else:
            await message.answer_video(file, caption=caption)

        return True

    except Exception as exc:
        print(f"Media slot '{key}' failed: {exc}")
        return False
