#!/usr/bin/env python3
"""
EXPERIMENTAL sender for the Strawberry Minion TikTok mod bot.

Evidence status (researched 2026-12-26, sources in README):
  - SENDING chat as a logged-in account IS documented in TikTokLive:
    `await client.send_room_chat(content)` posts through the EulerStream
    chat endpoint using the account's `sessionid` + `tt-target-idc`
    cookies. It also needs the WHITELIST_AUTHENTICATED_SESSION_ID_HOST
    allowlist env var and (in practice) an EulerStream API key.
    HTTP 200 means TikTok acknowledged it; room delivery is only proven
    when the message shows up in chat (we watch for our own CommentEvent).
  - PINNING a message has NO documented method: TikTokLive exposes only
    RoomPinEvent (a notification that someone pinned), and EulerStream's
    moderation group covers kicks/bans/mutes, not pins. No public pin
    endpoint was found, so pin() below is a clearly-marked stub that logs
    what it WOULD pin. Do not invent an endpoint; the pin step needs a
    real-live experiment (see README test plan, stage 3).

Dry-run is the default: DryRunSender only logs. Nothing here logs in or
posts unless the bot is started with DRY_RUN=false AND session cookies
are present in the environment.
"""

import os

from helper_queue import HELPER_QUEUE


class DryRunSender:
    """Logs announcements instead of posting them. Safe default."""

    def __init__(self):
        self.sent: list = []
        self.pin_attempts: list = []
        self._next_id = 1

    async def send(self, text: str, pin_comment_id: str = "", pin_room_id: str = ""):
        msg_id = f"dry-run-{self._next_id}"
        self._next_id += 1
        self.sent.append(text)
        print(f"[dry-run] would post in chat: {text}", flush=True)
        return msg_id

    async def pin(self, message_id, text: str) -> bool:
        self.pin_attempts.append((message_id, text))
        print(f"[dry-run] would pin message {message_id}: {text}", flush=True)
        return False  # nothing was really pinned in dry-run


class TikTokLiveSender:
    """Real sender via TikTokLive's send_room_chat. EXPERIMENTAL.

    The client must already be connected to the target room (send_room_chat
    uses client.room_id). Session cookies are set on the client by bot.py
    from environment variables; they are never read from code or chat.
    """

    def __init__(self, client):
        self.client = client
        self.last_response = None

    async def send(self, text: str, pin_comment_id: str = "", pin_room_id: str = ""):
        # Raises ValueError if session/room missing, and
        # AuthenticatedWebSocketConnectionError if the allowlist env var
        # does not name the signing host. Let those surface in the logs.
        response = await self.client.send_room_chat(text)
        self.last_response = response
        print(f"[sender] send_room_chat response: {response}", flush=True)
        # EulerStream returns data.data.msg_id when TikTok acks; that id is
        # what a future pin call would need. Delivery is still unproven
        # until our own CommentEvent echoes back (bot.py watches for it).
        try:
            return str(response["data"]["data"]["msg_id"])
        except Exception:
            return None

    async def pin(self, message_id, text: str) -> bool:
        # TODO(pin-experiment): no documented pin endpoint exists in
        # TikTokLive or EulerStream as of 2026-12-26. This stub keeps the
        # announcement flow working (message posts, queue holds the slot)
        # while making it obvious in the logs that no pin happened.
        print(f"[sender] PIN NOT IMPLEMENTED (no documented endpoint); "
              f"would pin message {message_id}: {text}", flush=True)
        return False


class HelperSender:
    """Free route: queue the announcement for the PC Chrome extension,
    which types it into TikTok's web chat box as @strawberry.minion4.
    No EulerStream send (that is the paid add-on that returned 401)."""

    def __init__(self, queue=None):
        self.queue = queue if queue is not None else HELPER_QUEUE

    async def send(self, text: str, pin_comment_id: str = "", pin_room_id: str = ""):
        item_id = self.queue.put(text, pin_comment_id=pin_comment_id,
                                 pin_room_id=pin_room_id)
        if item_id is None:
            print(f"[helper] could not queue announcement: {text}", flush=True)
            return None
        print(f"[helper] queued for PC helper ({item_id}): {text}", flush=True)
        return item_id

    async def pin(self, message_id, text: str) -> bool:
        # The pin rides along with the queued item: the extension tries
        # TikTok's unofficial webcast pin_comment endpoint from the live
        # page (found in Streamerz's open-source code, 2026-12-26; they
        # warn TikTok may reject it). Result shows in the badge/logs.
        print(f"[helper] pin attempt rides with queued item: {text}",
              flush=True)
        return False


def make_sender(config, client=None):
    """Dry-run unless explicitly disabled. Live mode prefers the free PC
    helper when HELPER_TOKEN is set; otherwise the EulerStream sender
    (needs cookies, and a paid plan to actually post)."""
    if config.dry_run:
        print("[sender] DRY_RUN is on: announcements will only be logged.",
              flush=True)
        return DryRunSender()
    if os.environ.get("HELPER_TOKEN"):
        print("[sender] LIVE MODE (free PC helper): announcements queue for "
              "the Chrome extension to type. Pin step is manual.", flush=True)
        return HelperSender()
    missing = [name for name in (config.session_id_env, config.target_idc_env)
               if not os.environ.get(name)]
    if missing:
        print(f"[sender] DRY_RUN=false but {', '.join(missing)} not set; "
              f"falling back to dry-run so nothing posts half-configured.",
              flush=True)
        return DryRunSender()
    if client is None:
        raise ValueError("TikTokLiveSender needs a connected client")
    print("[sender] LIVE MODE: announcements will post as "
          f"@{config.bot_handle}. Pin step is still a stub.", flush=True)
    return TikTokLiveSender(client)
