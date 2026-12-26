#!/usr/bin/env python3
"""
Core logic for the Strawberry Minion TikTok mod bot (no TikTok imports here,
so everything in this file is unit-testable with mocked events).

What it does:
  - ComboTracker: watches gift events. A streakable gift arrives as a series
    of events with a cumulative repeat_count and a final repeat_end=1 event.
    We wait for the end, then announce ONCE if the combo total
    (repeat_count x diamond_count) is >= the threshold (default 1,000 coins).
    If the final event never arrives (a known TikTok quirk), an idle flush
    announces the last seen total instead.
  - LevelTracker: Heart Me / Fan Club level-ups. Primary path is the
    barrage FANS_LEVEL_UPGRADE event with its exact level. Fallback path
    tracks the fan-club badge level attached to chat/gift events and
    announces when a known viewer's level goes up.
  - AnnouncementQueue: sends announcements one at a time and holds each
    "pin slot" for PIN_SECONDS so announcements don't overwrite each other
    instantly. The actual send/pin is delegated to a sender object
    (see sender.py); dry-run is the default everywhere.
"""

import asyncio
import os
import time
from dataclasses import dataclass, field


# ------------------------------------------------------------------ config --

@dataclass
class Config:
    target_handle: str = "hadesgamingx"       # whose live to watch
    bot_handle: str = "strawberry.minion4"    # the mod bot account
    gift_threshold: int = 1000                # coins (diamonds), combo total
    dry_run: bool = True                      # True = log only, never post
    pin_seconds: float = 20.0                 # hold each announcement this long
    combo_idle_seconds: float = 15.0          # flush a combo that never "ends"
    poll_seconds: float = 30.0                # how often to check for live
    # Secret NAMES only. Values come from the environment (Render), never code.
    session_id_env: str = "TIKTOK_SESSION_ID"
    target_idc_env: str = "TIKTOK_TARGET_IDC"
    sign_api_key_env: str = "SIGN_API_KEY"    # EulerStream key (optional-ish)

    @classmethod
    def from_env(cls) -> "Config":
        def _bool(name, default):
            raw = os.environ.get(name)
            if raw is None:
                return default
            return raw.strip().lower() in ("1", "true", "yes", "on")

        return cls(
            target_handle=os.environ.get("TARGET_HANDLE", "hadesgamingx").lstrip("@"),
            bot_handle=os.environ.get("BOT_HANDLE", "strawberry.minion4").lstrip("@"),
            gift_threshold=int(os.environ.get("GIFT_THRESHOLD", "1000")),
            dry_run=_bool("DRY_RUN", True),
            pin_seconds=float(os.environ.get("PIN_SECONDS", "20")),
            combo_idle_seconds=float(os.environ.get("COMBO_IDLE_SECONDS", "15")),
            poll_seconds=float(os.environ.get("POLL_SECONDS", "30")),
        )


# ------------------------------------------------------------- announcements --

@dataclass
class Announcement:
    kind: str            # "gift" or "level_up"
    text: str            # the chat message the bot will post (and try to pin)
    user_unique_id: str = ""
    coins: int = 0       # gift total, for gift announcements
    level: int = 0       # new fan-club level, for level-up announcements
    pin_comment_id: str = ""  # gift notice msg_id to pin (user wants the
                              # gift itself pinned, 2026-12-26)
    pin_room_id: str = ""


def gift_text(unique_id: str, gift_name: str, repeat_count: int, total_coins: int,
              display_name: str = "") -> str:
    combo = f" x{repeat_count}" if repeat_count > 1 else ""
    who = display_name or f"@{unique_id}"
    # No coin amount in the announcement (user, 2026-12-26): thank them
    # for the gift, don't announce what it cost. total_coins is still
    # tracked internally for the threshold.
    return f"🍓💎 {who} just sent {gift_name}{combo}! Thank you!"


def level_text(unique_id: str, level: int, display_name: str = "") -> str:
    who = display_name or f"@{unique_id}"
    return f"🍓❤️ {who} just hit Heart Me level {level}! Thank you for the love!"


# -------------------------------------------------------------- gift combos --

@dataclass
class GiftInput:
    """One gift event, flattened from TikTokLive's GiftEvent by bot.py."""
    user_key: str                 # stable id for the sender (user id or handle)
    unique_id: str                # @handle of the sender
    display_name: str = ""        # display name shown in announcements
    gift_id: int = 0
    gift_name: str = "a gift"
    diamond_count: int = 0        # coins per single gift
    repeat_count: int = 1         # cumulative count within the streak
    repeat_end: bool = True       # True on the final event of a streak
    streakable: bool = False      # gift.type == 1
    group_id: int = 0             # streak group id, when TikTok sends one
    msg_id: str = ""              # gift notice message id (for pinning it)
    room_id: str = ""


@dataclass
class _Combo:
    gift: GiftInput
    max_repeat: int
    last_seen: float
    announced: bool = False


class ComboTracker:
    """Announce a gift/combo once, at the end, if its total >= threshold."""

    def __init__(self, threshold: int = 1000, idle_seconds: float = 15.0):
        self.threshold = threshold
        self.idle_seconds = idle_seconds
        self._combos: dict = {}   # key -> _Combo (in-flight streaks)
        self._finished: dict = {} # key -> finish time (dedupe repeat finals)

    def _key(self, g: GiftInput):
        # group_id identifies one streak; fall back to sender+gift.
        return (g.user_key, g.group_id) if g.group_id else (g.user_key, g.gift_id)

    def _announce(self, g: GiftInput, repeat_count: int):
        total = repeat_count * g.diamond_count
        if total < self.threshold:
            return None
        return Announcement(
            kind="gift",
            text=gift_text(g.unique_id, g.gift_name, repeat_count, total, g.display_name),
            user_unique_id=g.unique_id,
            coins=total,
            # Pinning scrapped 2026-12-26 after v4-v12 attempts all
            # failed (TikTok web signing); announcements only.
        )

    def feed(self, g: GiftInput, now: float = None):
        """Return an Announcement when a combo ends over threshold, else None."""
        now = time.monotonic() if now is None else now
        if not g.streakable:
            # Single-shot gift: it is already final.
            return self._announce(g, max(g.repeat_count, 1))

        key = self._key(g)
        if not g.repeat_end:
            combo = self._combos.get(key)
            if combo is None:
                self._combos[key] = _Combo(g, g.repeat_count, now)
            else:
                combo.max_repeat = max(combo.max_repeat, g.repeat_count)
                combo.gift = g
                combo.last_seen = now
            return None  # still streaking: wait for the final total

        # Final event of the streak. repeat_count here is the combo total.
        combo = self._combos.pop(key, None)
        final_repeat = max(g.repeat_count, combo.max_repeat if combo else 0)
        if key in self._finished and now - self._finished[key] < 60:
            return None  # duplicate final frame; already handled
        self._finished[key] = now
        return self._announce(g, final_repeat)

    def flush_idle(self, now: float = None):
        """Announce streaks whose final event never arrived.

        TikTok occasionally drops the repeat_end frame; without this a big
        combo could be swallowed. Returns a list of Announcements.
        """
        now = time.monotonic() if now is None else now
        out = []
        for key, combo in list(self._combos.items()):
            if now - combo.last_seen >= self.idle_seconds:
                del self._combos[key]
                self._finished[key] = now
                ann = self._announce(combo.gift, combo.max_repeat)
                if ann:
                    out.append(ann)
        return out


# ------------------------------------------------------------- level tracker --

class LevelTracker:
    """Heart Me / Fan Club level-ups, barrage event first, badge fallback."""

    def __init__(self):
        self._known: dict = {}       # user_key -> last known level
        self._announced: dict = {}   # user_key -> highest level announced

    def observe_upgrade(self, user_key: str, unique_id: str, level: int, display_name: str = ""):
        """FANS_LEVEL_UPGRADE barrage: exact new level. Announce it once."""
        if not level or level <= 0:
            return None
        self._known[user_key] = max(level, self._known.get(user_key, 0))
        if self._announced.get(user_key, 0) >= level:
            return None  # badge fallback already announced this level
        self._announced[user_key] = level
        return Announcement(kind="level_up", text=level_text(unique_id, level, display_name),
                            user_unique_id=unique_id, level=level)

    def observe_badge(self, user_key: str, unique_id: str, level, display_name: str = ""):
        """Badge level seen on a chat/gift. First sight = baseline (no
        announcement, they may have been that level for ages); a later
        increase = they leveled up, announce it."""
        if not level or level <= 0:
            return None
        known = self._known.get(user_key)
        self._known[user_key] = max(level, known or 0)
        if known is None or level <= known:
            return None
        if self._announced.get(user_key, 0) >= level:
            return None
        self._announced[user_key] = level
        return Announcement(kind="level_up", text=level_text(unique_id, level, display_name),
                            user_unique_id=unique_id, level=level)


# --------------------------------------------------------- announcement queue --

class AnnouncementQueue:
    """Serializes announcements: post one, try to pin it, hold the slot for
    pin_seconds, then move to the next. Sender must provide:
        async send(text) -> message_id or None
        async pin(message_id, text) -> bool   (best-effort; may be a stub)
    """

    def __init__(self, sender, pin_seconds: float = 20.0, max_queue: int = 20):
        self.sender = sender
        self.pin_seconds = pin_seconds
        self.max_queue = max_queue
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task = None
        self.history: list = []  # (announcement, message_id, pinned) for tests/logs

    def put(self, ann: Announcement) -> bool:
        if self._queue.qsize() >= self.max_queue:
            print(f"[queue] full, dropping: {ann.text}", flush=True)
            return False
        self._queue.put_nowait(ann)
        return True

    async def _worker(self):
        while True:
            ann = await self._queue.get()
            try:
                msg_id = await self.sender.send(
                    ann.text, pin_comment_id=ann.pin_comment_id,
                    pin_room_id=ann.pin_room_id)
                pinned = False
                if msg_id is not None:
                    try:
                        pinned = bool(await self.sender.pin(msg_id, ann.text))
                    except Exception as e:
                        print(f"[queue] pin failed (announcement still posted): {e}",
                              flush=True)
                self.history.append((ann, msg_id, pinned))
                print(f"[announce] {ann.text} (pinned={pinned})", flush=True)
            except Exception as e:
                print(f"[queue] send failed for {ann.text!r}: {e}", flush=True)
                self.history.append((ann, None, False))
            finally:
                self._queue.task_done()
            if self.pin_seconds > 0:
                await asyncio.sleep(self.pin_seconds)

    def start(self):
        if self._task is None:
            self._task = asyncio.get_event_loop().create_task(self._worker())
        return self._task

    async def join(self):
        await self._queue.join()

    def stop(self):
        if self._task:
            self._task.cancel()
            self._task = None
