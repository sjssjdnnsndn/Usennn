"""
First Bot Workflow - Middleman bot integration for the userbot.

User -> First Bot (this) -> Userbot -> 3rd party downloader bot
                                          |
                                          v
User <- First Bot (delivers video) <- Userbot (gets video from 3rd bot)

Public-facing bot that accepts YouTube/Instagram links from users.
Userbot acts as a hidden middleman that talks to BotYouTubeDownloadBot
and instasavegrambot to fetch the actual video, then delivers it back
to the original user via this bot.

Admin panel with: Broadcast (text+media), Statistics, Support (two-way).
"""
import asyncio
import contextlib
import json
import os
import re
import time
from datetime import datetime
from typing import Optional

from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession
from telethon.tl.custom import Message

# ====================== CONFIG ======================
BOT_TOKEN = os.getenv(
    "FIRST_BOT_TOKEN",
    "8849895266:AAFBH6zar7rY7j-USuC1FRnEPT9ehPUMil4",
)
ADMIN_ID = int(os.getenv("FIRST_BOT_ADMIN_ID", "6812561508"))

YT_DL_BOT = "BotYouTubeDownloadBot"
IG_DL_BOT = "instasavegrambot"

YT_MAX_WAIT_SECONDS = 150          # up to ~2.5 min for YouTube
IG_MAX_WAIT_SECONDS = 120          # 2 min for Instagram
PROGRESS_TICK_SECONDS = 3          # refresh "Downloading… %" every 3s

# ====================== STORAGE ======================
BASE_DIR = os.path.join(os.getcwd(), "sessions")
os.makedirs(BASE_DIR, exist_ok=True)

USERS_FILE = os.path.join(BASE_DIR, "first_bot_users.json")
STATS_FILE = os.path.join(BASE_DIR, "first_bot_stats.json")
SUPPORT_MAP_FILE = os.path.join(BASE_DIR, "first_bot_support_map.json")


def _load(path: str, default):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return default


def _save(path: str, data) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
    except Exception as e:
        print(f"[first_bot] save error {path}: {e}")


def load_users() -> dict:
    return _load(USERS_FILE, {})


def save_users(data: dict) -> None:
    _save(USERS_FILE, data)


def load_stats() -> dict:
    s = _load(STATS_FILE, {})
    s.setdefault("youtube", 0)
    s.setdefault("instagram", 0)
    s.setdefault("failed", 0)
    return s


def save_stats(data: dict) -> None:
    _save(STATS_FILE, data)


def load_support_map() -> dict:
    """admin_msg_id (str) -> user_id (int)"""
    return _load(SUPPORT_MAP_FILE, {})


def save_support_map(data: dict) -> None:
    _save(SUPPORT_MAP_FILE, data)


def register_user(user) -> None:
    users = load_users()
    uid = str(user.id)
    if uid not in users:
        users[uid] = {
            "first_name": getattr(user, "first_name", "") or "",
            "username": getattr(user, "username", "") or "",
            "joined_at": datetime.now().isoformat(),
        }
        save_users(users)


# In-memory state (per-process)
user_state: dict = {}  # user_id -> {"mode": "support" | "broadcast"}


# ====================== LINK DETECTION ======================
YT_RE = re.compile(
    r"(https?://[^\s]*?(?:youtube\.com/(?:watch\?v=|shorts/|live/|embed/)|youtu\.be/)[^\s]+)",
    re.I,
)
IG_RE = re.compile(
    r"(https?://(?:www\.)?instagram\.com/(?:reel|reels|p|tv|stories)/[^\s]+)",
    re.I,
)


def detect_link(text: str):
    if not text:
        return None, None
    m = YT_RE.search(text)
    if m:
        return "youtube", m.group(1)
    m = IG_RE.search(text)
    if m:
        return "instagram", m.group(1)
    return None, None


# ====================== DOWNLOAD HELPERS (uses userbot client) ======================
def _is_video_message(msg) -> bool:
    """Robust video detection — handles document, video, video_note, and file.mime_type."""
    if msg is None:
        return False
    # Direct attributes (Telethon convenience props)
    if getattr(msg, "video", None):
        return True
    if getattr(msg, "video_note", None):
        return True
    # Generic .file accessor
    f = getattr(msg, "file", None)
    if f is not None:
        mt = getattr(f, "mime_type", "") or ""
        if mt.startswith("video/"):
            return True
    # Raw document inside media
    media = getattr(msg, "media", None)
    if media is not None:
        doc = getattr(media, "document", None)
        if doc is not None:
            mt = getattr(doc, "mime_type", "") or ""
            if mt.startswith("video/"):
                return True
    # Document object on the message itself
    doc = getattr(msg, "document", None)
    if doc is not None:
        mt = getattr(doc, "mime_type", "") or ""
        if mt.startswith("video/"):
            return True
    return False


def _has_quality_button(msg, qualities=("144p", "240p", "360p", "480p", "720p", "1080p")) -> bool:
    if not getattr(msg, "buttons", None):
        return False
    for row in msg.buttons:
        for b in row:
            t = (getattr(b, "text", "") or "").lower()
            if any(q in t for q in qualities):
                return True
    return False


async def _wait_for_bot_message(userbot_client, bot_entity, since_ts: float, match_fn, timeout: float, poll: float = 2.0):
    """Poll the bot's chat for a message matching `match_fn(msg) -> bool` arriving after `since_ts`.

    Polling reads the latest messages from the chat so EDITED messages (e.g. bot
    adds buttons after editing its placeholder) are also detected.
    """
    deadline = time.time() + timeout
    seen_ids = set()
    while time.time() < deadline:
        try:
            async for m in userbot_client.iter_messages(bot_entity, limit=10):
                if not m or not getattr(m, "date", None):
                    continue
                if m.date.timestamp() + 1 < since_ts:
                    continue
                # Always re-evaluate match_fn even on seen ids (handles edits)
                try:
                    if match_fn(m):
                        return m
                except Exception:
                    pass
                seen_ids.add(m.id)
        except Exception as e:
            print(f"[first_bot] iter_messages error: {e}")
        await asyncio.sleep(poll)
    return None


async def _click_quality(quality_msg, target="480p") -> bool:
    """Click the button matching `target` (e.g. '480p'), with sensible fallbacks."""
    if not getattr(quality_msg, "buttons", None):
        return False
    rows = quality_msg.buttons
    # Build flat list of (row, col, text)
    flat = []
    for r_idx, row in enumerate(rows):
        for c_idx, b in enumerate(row):
            t = (getattr(b, "text", "") or "").lower().strip()
            flat.append((r_idx, c_idx, t))

    # Priority order — exact target first, then close fallbacks
    priority = [target, target.replace("p", ""), "360p", "360", "720p", "720", "240p", "240", "1080p", "1080", "144p", "144"]
    for p in priority:
        for r, c, t in flat:
            if p and p in t:
                try:
                    await quality_msg.click(r, c)
                    return True
                except Exception as e:
                    print(f"[first_bot] click {p!r} failed: {e}")
    # Final fallback: first button
    try:
        await quality_msg.click(0, 0)
        return True
    except Exception as e:
        print(f"[first_bot] fallback click failed: {e}")
        return False


async def _fetch_youtube_video(userbot_client, yt_url: str):
    """Send link to BotYouTubeDownloadBot, auto-click 480p, return video msg."""
    try:
        bot_entity = await userbot_client.get_entity(YT_DL_BOT)
    except Exception as e:
        print(f"[first_bot] resolve YT bot failed: {e}")
        return None

    try:
        sent = await userbot_client.send_message(bot_entity, yt_url)
        send_ts = sent.date.timestamp()
    except Exception as e:
        print(f"[first_bot] send YT link failed: {e}")
        return None

    # Wait up to 60s for either a video (cached) OR a message with quality buttons.
    def _match_quality_or_video(m):
        return _is_video_message(m) or _has_quality_button(m)

    target = await _wait_for_bot_message(userbot_client, bot_entity, send_ts, _match_quality_or_video, timeout=60, poll=2.0)
    if target is None:
        print("[first_bot] YT: no quality buttons or video within 60s")
        return None

    if _is_video_message(target):
        print("[first_bot] YT: bot returned cached video directly")
        return target

    print(f"[first_bot] YT: quality msg id={target.id}, clicking 480p")
    clicked = await _click_quality(target, target="480p")
    if not clicked:
        print("[first_bot] YT: failed to click any quality button")
        return None

    click_ts = time.time()
    video = await _wait_for_bot_message(
        userbot_client, bot_entity, click_ts,
        lambda m: _is_video_message(m),
        timeout=YT_MAX_WAIT_SECONDS, poll=3.0,
    )
    if video is None:
        print("[first_bot] YT: no video received after click")
    else:
        print(f"[first_bot] YT: got video id={video.id}")
    return video


async def _fetch_instagram_video(userbot_client, ig_url: str):
    """Send link to instasavegrambot, wait for video, return video msg."""
    try:
        bot_entity = await userbot_client.get_entity(IG_DL_BOT)
    except Exception as e:
        print(f"[first_bot] resolve IG bot failed: {e}")
        return None

    try:
        sent = await userbot_client.send_message(bot_entity, ig_url)
        send_ts = sent.date.timestamp()
    except Exception as e:
        print(f"[first_bot] send IG link failed: {e}")
        return None

    video = await _wait_for_bot_message(
        userbot_client, bot_entity, send_ts,
        lambda m: _is_video_message(m),
        timeout=IG_MAX_WAIT_SECONDS, poll=2.0,
    )
    if video is None:
        print("[first_bot] IG: no video received in time")
    else:
        print(f"[first_bot] IG: got video id={video.id}")
    return video


# ====================== UI HELPERS ======================
def main_menu_buttons():
    return [
        [Button.inline("Support", b"support")],
        [Button.url("Owner", "https://t.me/Someonewhoisdied")],
    ]


def admin_menu_buttons():
    return [
        [Button.inline("Broadcast", b"adm_broadcast"),
         Button.inline("Statistics", b"adm_stats")],
        [Button.inline("Close", b"adm_close")],
    ]


def back_button():
    return [[Button.inline("Cancel", b"cancel")]]


WELCOME_TEXT = (
    "👋 **Welcome!**\n\n"
    "Send me a **YouTube** or **Instagram** link "
    "and I'll fetch the video for you — clean, no watermark.\n\n"
    "Supported:\n"
    "• YouTube video / Shorts links\n"
    "• Instagram Reel / Post / Video links\n\n"
    "Use **Support** below to contact the admin."
)


async def _safe_edit(msg, text, **kwargs):
    try:
        await msg.edit(text, **kwargs)
    except Exception:
        with contextlib.suppress(Exception):
            await msg.reply(text, **kwargs)


def _progress_bar(pct: int, width: int = 20) -> str:
    pct = max(0, min(100, pct))
    fill = int(pct / 100 * width)
    return "█" * fill + "░" * (width - fill)


# ====================== HANDLERS ======================
async def _handle_link(bot_client, userbot_client, event, link_type: str, url: str):
    user_id = event.sender_id
    register_user(await event.get_sender())

    # show downloading message with progress
    if link_type == "youtube":
        status = await event.reply(
            f"⏬ **Downloading YouTube video…**\n`{_progress_bar(0)}` 0%\n_Quality: 480p (auto)_"
        )
    else:
        status = await event.reply(
            f"⏬ **Downloading Instagram video…**\n`{_progress_bar(0)}` 0%"
        )

    # start a progress ticker task
    progress_state = {"running": True, "pct": 0}
    max_wait = YT_MAX_WAIT_SECONDS if link_type == "youtube" else IG_MAX_WAIT_SECONDS

    async def ticker():
        start = time.time()
        while progress_state["running"]:
            await asyncio.sleep(PROGRESS_TICK_SECONDS)
            elapsed = time.time() - start
            # estimate up to 95% during wait
            pct = min(95, int(elapsed / max_wait * 100))
            progress_state["pct"] = pct
            label = "YouTube" if link_type == "youtube" else "Instagram"
            with contextlib.suppress(Exception):
                await status.edit(
                    f"⏬ **Downloading {label} video…**\n`{_progress_bar(pct)}` {pct}%"
                )

    ticker_task = asyncio.create_task(ticker())

    media_msg = None
    try:
        if link_type == "youtube":
            media_msg = await _fetch_youtube_video(userbot_client, url)
        else:
            media_msg = await _fetch_instagram_video(userbot_client, url)
    except Exception as e:
        print(f"[first_bot] download error: {e}")

    progress_state["running"] = False
    with contextlib.suppress(Exception):
        ticker_task.cancel()

    if not media_msg:
        stats = load_stats()
        stats["failed"] = stats.get("failed", 0) + 1
        save_stats(stats)
        await _safe_edit(
            status,
            "❌ **Sorry, couldn't download that video.**\n"
            "It may be private, region-locked, or the source bot is busy.\n"
            "Please try again in a few minutes."
        )
        return

    # download bytes from userbot session, re-upload via bot
    try:
        await _safe_edit(status, f"✅ **Got it!** Uploading to you…\n`{_progress_bar(98)}` 98%")
        path = await userbot_client.download_media(media_msg, file=os.path.join(BASE_DIR, f"dl_{user_id}_{int(time.time())}.mp4"))
    except Exception as e:
        print(f"[first_bot] download_media error: {e}")
        await _safe_edit(status, "❌ Failed to fetch the video file. Please try again.")
        return

    try:
        await bot_client.send_file(
            user_id,
            path,
            caption="",
            supports_streaming=True,
        )
        await bot_client.send_message(
            user_id,
            "✅ **Video downloaded successfully 🥳🎉**\n\nThank you for using me."
        )
        # update stats
        stats = load_stats()
        stats[link_type] = stats.get(link_type, 0) + 1
        save_stats(stats)
    except Exception as e:
        print(f"[first_bot] bot send_file error: {e}")
        await _safe_edit(status, f"❌ Couldn't deliver the video: {e}")
        return
    finally:
        with contextlib.suppress(Exception):
            await status.delete()
        with contextlib.suppress(Exception):
            os.remove(path)


# ====================== BOT STARTUP ======================
async def start_bot_workflow(userbot_client, api_id: int, api_hash: str):
    """Initialize and start the first bot in the same event loop."""
    print("[first_bot] Starting first bot…")

    bot_session = os.path.join(BASE_DIR, "first_bot")
    bot_client = TelegramClient(bot_session, api_id, api_hash)
    await bot_client.start(bot_token=BOT_TOKEN)
    me = await bot_client.get_me()
    print(f"[first_bot] Logged in as @{me.username} ({me.id})")

    # -------- /start --------
    @bot_client.on(events.NewMessage(pattern=r"^/start(\s|$)"))
    async def on_start(event):
        register_user(await event.get_sender())
        user_state.pop(event.sender_id, None)
        await event.reply(WELCOME_TEXT, buttons=main_menu_buttons())

    # -------- /admin --------
    @bot_client.on(events.NewMessage(pattern=r"^/admin(\s|$)"))
    async def on_admin(event):
        if event.sender_id != ADMIN_ID:
            return
        await event.reply("🛠 **Admin Panel**", buttons=admin_menu_buttons())

    # -------- /stats (admin shortcut) --------
    @bot_client.on(events.NewMessage(pattern=r"^/stats(\s|$)"))
    async def on_stats(event):
        if event.sender_id != ADMIN_ID:
            return
        users = load_users()
        s = load_stats()
        await event.reply(
            f"📊 **Statistics**\n\n"
            f"👥 Total users: `{len(users)}`\n"
            f"▶️ YouTube downloads: `{s.get('youtube',0)}`\n"
            f"📸 Instagram downloads: `{s.get('instagram',0)}`\n"
            f"❌ Failed: `{s.get('failed',0)}`"
        )

    # -------- /cancel --------
    @bot_client.on(events.NewMessage(pattern=r"^/cancel(\s|$)"))
    async def on_cancel(event):
        user_state.pop(event.sender_id, None)
        await event.reply("Cancelled.")

    # -------- callbacks --------
    @bot_client.on(events.CallbackQuery())
    async def on_cb(event):
        data = event.data.decode("utf-8", errors="ignore")
        uid = event.sender_id

        if data == "support":
            user_state[uid] = {"mode": "support"}
            await event.answer()
            await event.reply(
                "✍️ **Send your message** for the admin.\n"
                "It can be text or media — the admin will reply here.\n"
                "Send /cancel to abort.",
                buttons=back_button(),
            )
            return

        if data == "cancel":
            user_state.pop(uid, None)
            await event.answer("Cancelled")
            with contextlib.suppress(Exception):
                await event.delete()
            return

        if data == "adm_close":
            if uid != ADMIN_ID:
                return
            await event.answer()
            with contextlib.suppress(Exception):
                await event.delete()
            return

        if data == "adm_stats":
            if uid != ADMIN_ID:
                return
            users = load_users()
            s = load_stats()
            await event.answer()
            await event.edit(
                f"📊 **Statistics**\n\n"
                f"👥 Total users: `{len(users)}`\n"
                f"▶️ YouTube downloads: `{s.get('youtube',0)}`\n"
                f"📸 Instagram downloads: `{s.get('instagram',0)}`\n"
                f"❌ Failed: `{s.get('failed',0)}`",
                buttons=[[Button.inline("◀ Back", b"adm_back")]],
            )
            return

        if data == "adm_back":
            if uid != ADMIN_ID:
                return
            await event.answer()
            await event.edit("🛠 **Admin Panel**", buttons=admin_menu_buttons())
            return

        if data == "adm_broadcast":
            if uid != ADMIN_ID:
                return
            user_state[uid] = {"mode": "broadcast"}
            await event.answer()
            await event.edit(
                "📢 **Broadcast mode**\n\n"
                "Send the message you want to broadcast (text, photo, or video).\n"
                "Send /cancel to abort.",
                buttons=back_button(),
            )
            return

    # -------- main message handler --------
    @bot_client.on(events.NewMessage(incoming=True))
    async def on_message(event):
        # ignore commands (handled above)
        text = event.raw_text or ""
        if text.startswith("/start") or text.startswith("/admin") or text.startswith("/stats") or text.startswith("/cancel"):
            return

        uid = event.sender_id

        # ----- Admin replying to a forwarded support message -----
        if uid == ADMIN_ID and event.is_reply:
            try:
                replied = await event.get_reply_message()
                if replied:
                    smap = load_support_map()
                    target = smap.get(str(replied.id))
                    if target:
                        # forward admin's message content to target user via bot
                        try:
                            if event.media:
                                await bot_client.send_file(
                                    int(target),
                                    event.media,
                                    caption=(text + "\n\n— _Admin_") if text else "— _Admin_",
                                )
                            else:
                                await bot_client.send_message(
                                    int(target),
                                    f"💬 **Admin:** {text}",
                                )
                            await event.reply("✅ Sent to user.")
                        except Exception as e:
                            await event.reply(f"❌ Failed to deliver: {e}")
                        return
            except Exception as e:
                print(f"[first_bot] admin reply error: {e}")

        register_user(await event.get_sender())
        state = user_state.get(uid)

        # ----- Broadcast input from admin -----
        if state and state.get("mode") == "broadcast" and uid == ADMIN_ID:
            user_state.pop(uid, None)
            users = load_users()
            sent_ok = 0
            sent_fail = 0
            status = await event.reply(f"📢 Broadcasting to **{len(users)}** users…")
            for u_id in list(users.keys()):
                try:
                    if event.media:
                        await bot_client.send_file(
                            int(u_id),
                            event.media,
                            caption=text or None,
                        )
                    else:
                        await bot_client.send_message(int(u_id), text)
                    sent_ok += 1
                except Exception:
                    sent_fail += 1
                await asyncio.sleep(0.05)  # gentle rate-limit
            await status.edit(
                f"📢 **Broadcast complete**\n\n"
                f"✅ Sent: `{sent_ok}`\n"
                f"❌ Failed: `{sent_fail}`"
            )
            return

        # ----- Support input from user -----
        if state and state.get("mode") == "support":
            user_state.pop(uid, None)
            sender = await event.get_sender()
            uname = f"@{sender.username}" if getattr(sender, "username", None) else "—"
            header = (
                f"📩 **Support message**\n"
                f"From: {sender.first_name or ''} ({uname})\n"
                f"ID: `{uid}`\n"
                f"Reply to this message to respond."
            )
            try:
                await bot_client.send_message(ADMIN_ID, header)
                if event.media:
                    fwd = await bot_client.send_file(
                        ADMIN_ID,
                        event.media,
                        caption=text or None,
                    )
                else:
                    fwd = await bot_client.send_message(ADMIN_ID, text or "_(empty)_")
                smap = load_support_map()
                smap[str(fwd.id)] = uid
                save_support_map(smap)
                await event.reply("✅ Your message has been delivered to the admin. You'll get a reply soon.")
            except Exception as e:
                await event.reply(f"❌ Couldn't deliver your message: {e}")
            return

        # ----- Link detection -----
        ltype, url = detect_link(text)
        if ltype:
            await _handle_link(bot_client, userbot_client, event, ltype, url)
            return

        # ----- Fallback -----
        if uid == ADMIN_ID:
            return
        await event.reply(
            "❓ I didn't catch that.\n"
            "Send me a **YouTube** or **Instagram** link, or tap **Support** below.",
            buttons=main_menu_buttons(),
        )

    print("[first_bot] Handlers registered. Bot is live ✅")
    return bot_client
