#!/usr/bin/env python3
"""
Strawberry Minion — TikTok mod bot prototype (@strawberry.minion4).

Watches @hadesgamingx's TikTok LIVE (TARGET_HANDLE) and announces:
  - Heart Me / Fan Club level-ups (exact level from the barrage event,
    badge-tracking fallback)
  - Big gifts: combo total >= 1,000 coins, announced once at combo end
    with the final total

The bot posts its own announcement in chat, then tries to pin it.
Pinning has no documented API yet (see sender.py) — that step is a stub
that logs, so for now announcements post in chat and hold a queue slot.

SAFETY DEFAULTS:
  - DRY_RUN=true unless explicitly set false: announcements only log.
  - Session cookies + EulerStream key come from environment variables
    (pasted into Render by the user), never from code or chat.
  - Uses the unofficial TikTokLive library + EulerStream signing.

Run locally (dry-run):  python bot.py
"""

import asyncio
import os
import time

from core import (Announcement, AnnouncementQueue, ComboTracker, Config,
                  GiftInput, LevelTracker)
from sender import make_sender

CONFIG = Config.from_env()
combos = ComboTracker(threshold=CONFIG.gift_threshold,
                      idle_seconds=CONFIG.combo_idle_seconds)
levels = LevelTracker()
queue = None  # created once we have a sender (needs the connected client)
LIVE_STATE = {"live": False, "room_id": ""}  # for helper auto-join


# ------------------------------------------------------------- keep-alive ---
# Same pattern as the Discord bots: Render free plan needs a web port, and
# UptimeRobot pings it (HEAD or GET) so the service doesn't sleep.

def _start_keep_alive():
    """Keep-alive page for UptimeRobot + the PC-helper queue endpoints.

    Helper endpoints (only when HELPER_TOKEN is set in the environment):
      GET  /helper/pending   -> {"announcements": [{id, text, created_at}]}
      GET  /helper/status    -> {"live": bool, "room_id": str} (auto-join)
      POST /helper/ack       -> {"id": "..."} removes it after typing
    Both require the token in the X-Helper-Token header (or Bearer auth).
    Without HELPER_TOKEN the endpoints answer 404: disabled, not open.
    """
    import hmac
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from helper_queue import HELPER_QUEUE

    class Handler(BaseHTTPRequestHandler):
        def _cors(self):
            # The extension's content script fetches cross-origin from
            # tiktok.com; the token is the actual lock, CORS just lets the
            # browser make the request at all.
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers",
                             "Content-Type, X-Helper-Token, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

        def _json(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            token = os.environ.get("HELPER_TOKEN") or ""
            if not token:
                return None  # endpoint disabled
            given = self.headers.get("X-Helper-Token") or ""
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                given = auth[7:].strip()
            return hmac.compare_digest(given, token)

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_HEAD(self):
            self.send_response(200)
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/helper/status":
                ok = self._authorized()
                if ok is None:
                    return self._json(404, {"error": "helper disabled"})
                if not ok:
                    return self._json(401, {"error": "bad token"})
                return self._json(200, dict(LIVE_STATE))
            if path == "/helper/pending":
                ok = self._authorized()
                if ok is None:
                    return self._json(404, {"error": "helper disabled"})
                if not ok:
                    return self._json(401, {"error": "bad token"})
                return self._json(200, {"announcements": HELPER_QUEUE.pending()})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Strawberry Minion TikTok mod bot is running.")

        def do_POST(self):
            path = self.path.split("?")[0]
            if path != "/helper/ack":
                return self._json(404, {"error": "not found"})
            ok = self._authorized()
            if ok is None:
                return self._json(404, {"error": "helper disabled"})
            if not ok:
                return self._json(401, {"error": "bad token"})
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 4096)
                data = json.loads(self.rfile.read(length) or b"{}")
            except Exception:
                return self._json(400, {"error": "bad json"})
            ids = data.get("ids") or ([data["id"]] if data.get("id") else [])
            acked = [i for i in ids if HELPER_QUEUE.ack(str(i))]
            print(f"[helper] acked {len(acked)} announcement(s)", flush=True)
            if data.get("pin_result") is not None:
                print(f"[helper] pin result: {data['pin_result']}",
                      flush=True)
            return self._json(200, {"acked": acked})

        def log_message(self, *args):
            pass

    port = int(os.environ["PORT"])
    server = HTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[keep-alive] listening on port {port}", flush=True)


# ------------------------------------------------------------ tiktok client --

def _make_client():
    """TikTokLiveClient with the no_proxy scrub the other bots needed:
    some hosts set NO_PROXY with a bracketed IPv6 entry httpx can't parse,
    which makes client construction throw."""
    from TikTokLive import TikTokLiveClient

    proxy_keys = [k for k in os.environ if k.lower() == "no_proxy"]
    saved = {k: os.environ.pop(k) for k in proxy_keys}
    try:
        client = TikTokLiveClient(unique_id=f"@{CONFIG.target_handle}")
    finally:
        os.environ.update(saved)

    # Optional EulerStream API key: library reads SIGN_API_KEY itself, but
    # accept EULER_API_KEY as an alias and map it before connecting.
    if not os.environ.get("SIGN_API_KEY") and os.environ.get("EULER_API_KEY"):
        os.environ["SIGN_API_KEY"] = os.environ["EULER_API_KEY"]

    # Session cookies only matter for sending; set them if present so the
    # connection is authenticated (also helps receive all comments).
    session_id = os.environ.get(CONFIG.session_id_env)
    target_idc = os.environ.get(CONFIG.target_idc_env)
    if session_id and target_idc and not CONFIG.dry_run:
        # The library refuses to send a session anywhere except the
        # allowlisted signing host. Setting this is the acknowledgement
        # that EulerStream receives the session id (see README risks).
        os.environ.setdefault("WHITELIST_AUTHENTICATED_SESSION_ID_HOST",
                              "api.eulerstream.com")
        client.web.set_session(session_id, target_idc)
        print("[bot] session cookies set from environment (values not logged)",
              flush=True)
    return client


def _user_fields(user):
    """(user_key, unique_id, display_name, fan_level) from a TikTokLive
    user object, defensively: field shapes vary between versions.
    Announcements use the display name (nickname), not the @handle."""
    if user is None:
        return None, "someone", "someone", None
    unique_id = getattr(user, "unique_id", None) or getattr(user, "username", None) \
        or "someone"
    display_name = getattr(user, "nickname", None) or getattr(user, "display_name", None) \
        or unique_id
    user_key = str(getattr(user, "id", None) or unique_id)
    level = None
    info = getattr(user, "fans_club_info", None)
    if info is not None:
        level = getattr(info, "fans_level", None)
    if not level:
        level = getattr(user, "member_level", None)  # FANS badge level
    return user_key, unique_id, display_name, level or None


def _enqueue(ann):
    if ann is not None and queue is not None:
        queue.put(ann)


def _register_handlers(client):
    from TikTokLive.events import (BarrageEvent, CommentEvent, ConnectEvent,
                                   DisconnectEvent, GiftEvent, RoomPinEvent)

    @client.on(ConnectEvent)
    async def on_connect(event):
        LIVE_STATE.update(live=True, room_id=str(client.room_id or ""))
        print(f"[bot] connected to @{CONFIG.target_handle}'s live "
              f"(room {client.room_id})", flush=True)

    @client.on(DisconnectEvent)
    async def on_disconnect(event):
        LIVE_STATE.update(live=False, room_id="")
        print("[bot] disconnected from live", flush=True)

    @client.on(GiftEvent)
    async def on_gift(event):
        user_key, unique_id, display_name, fan_level = _user_fields(getattr(event, "user", None))
        gift = getattr(event, "gift", None)
        ann = combos.feed(GiftInput(
            user_key=user_key or unique_id,
            unique_id=unique_id,
            display_name=display_name,
            gift_id=int(getattr(event, "gift_id", 0) or 0),
            gift_name=getattr(gift, "name", None) or "a gift",
            diamond_count=int(getattr(gift, "diamond_count", 0) or 0),
            repeat_count=int(getattr(event, "repeat_count", 1) or 1),
            repeat_end=bool(getattr(event, "repeat_end", 1)),
            streakable=bool(getattr(gift, "streakable", False)),
            group_id=int(getattr(event, "group_id", 0) or 0),
            msg_id=str(getattr(getattr(event, "common", None),
                               "msg_id", "") or ""),
            room_id=str(getattr(client, "room_id", "") or ""),
        ))
        _enqueue(ann)
        # Badge fallback: a gift also carries the sender's fan-club level.
        # Pin test without waiting for a 1K gift (2026-12-26): user or
        # the bot account types !pintest in chat; she tries to pin that
        # very message. Only these handles can trigger it.
        content = (getattr(event, "content", "") or "").strip().lower()
        if content == "!pintest" and unique_id in (
                CONFIG.bot_handle, "hunterbaier"):
            msg_id = getattr(getattr(event, "common", None), "msg_id", None)
            print(f"[bot] pin test triggered by @{unique_id} "
                  f"(msg_id={msg_id})", flush=True)
            _enqueue(Announcement(
                kind="gift", text="🍓 pin test",
                user_unique_id=unique_id,
                pin_comment_id=str(msg_id or ""),
                pin_room_id=str(client.room_id or "")))
            return
        if user_key:
            _enqueue(levels.observe_badge(user_key, unique_id, fan_level, display_name))

    @client.on(BarrageEvent)
    async def on_barrage(event):
        msg_type = getattr(getattr(event, "msg_type", None), "name", "") or ""
        user_key, unique_id, display_name, _ = _user_fields(getattr(event, "user", None))
        if "FANS_LEVEL_UPGRADE" in msg_type and user_key:
            param = getattr(event, "fans_level_param", None)
            level = getattr(param, "current_grade", None) if param else None
            print(f"[bot] fan level upgrade barrage: @{unique_id} -> {level}",
                  flush=True)
            _enqueue(levels.observe_upgrade(user_key, unique_id, int(level or 0), display_name))
        elif msg_type:
            # Log other barrage types during testing so we learn what
            # TikTok actually sends in this room.
            print(f"[bot] barrage {msg_type} from @{unique_id}", flush=True)

    @client.on(CommentEvent)
    async def on_comment(event):
        user_key, unique_id, display_name, fan_level = _user_fields(getattr(event, "user", None))
        if unique_id == CONFIG.bot_handle:
            # Our own announcement echoed back = delivery actually worked.
            msg_id = getattr(getattr(event, "common", None), "msg_id", None)
            print(f"[bot] own message seen in chat (msg_id={msg_id}): "
                  f"{getattr(event, 'content', '')}", flush=True)
            return
        # Pin test without waiting for a 1K gift (2026-12-26): user or
        # the bot account types !pintest in chat; she tries to pin that
        # very message. Only these handles can trigger it.
        content = (getattr(event, "content", "") or "").strip().lower()
        if content == "!pintest" and unique_id in (
                CONFIG.bot_handle, "hunterbaier"):
            msg_id = getattr(getattr(event, "common", None), "msg_id", None)
            print(f"[bot] pin test triggered by @{unique_id} "
                  f"(msg_id={msg_id})", flush=True)
            _enqueue(Announcement(
                kind="gift", text="🍓 pin test",
                user_unique_id=unique_id,
                pin_comment_id=str(msg_id or ""),
                pin_room_id=str(client.room_id or "")))
            return
        if user_key:
            _enqueue(levels.observe_badge(user_key, unique_id, fan_level, display_name))

    @client.on(RoomPinEvent)
    async def on_pin(event):
        # Notification only — this proves pins happen in the room and shows
        # what a successful pin looks like, it does not create one.
        operator = getattr(event, "operator", None)
        who = getattr(operator, "unique_id", None) or "someone"
        action = getattr(getattr(event, "action", None), "name", "?")
        print(f"[bot] room pin event: {action} by @{who} "
              f"(pin_msg_id={getattr(event, 'pin_msg_id', None)})", flush=True)


async def _idle_flush_loop():
    while True:
        await asyncio.sleep(5)
        for ann in combos.flush_idle():
            _enqueue(ann)


async def run_forever():
    global queue
    print(f"[bot] watching @{CONFIG.target_handle} as @{CONFIG.bot_handle} "
          f"(threshold {CONFIG.gift_threshold:,} coins, "
          f"dry_run={CONFIG.dry_run})", flush=True)
    asyncio.get_event_loop().create_task(_idle_flush_loop())

    while True:
        client = _make_client()
        _register_handlers(client)
        try:
            is_live = client.is_live()
            if asyncio.iscoroutine(is_live):
                is_live = await is_live
        except Exception as e:
            # Signing/rate-limit failures land here (the 2026-12-09 overlay
            # test hit EulerStream 401 without an API key). Log and retry;
            # never crash-loop fast enough to get throttled harder.
            print(f"[bot] live check failed ({e}); retrying in "
                  f"{CONFIG.poll_seconds:.0f}s. If this is a signing/401 "
                  f"error, set SIGN_API_KEY (free EulerStream key).",
                  flush=True)
            await asyncio.sleep(CONFIG.poll_seconds)
            continue

        if not is_live:
            print(f"[bot] @{CONFIG.target_handle} not live; "
                  f"checking again in {CONFIG.poll_seconds:.0f}s", flush=True)
            await asyncio.sleep(CONFIG.poll_seconds)
            continue

        # Live: build the sender/queue for this connection, then connect.
        queue = AnnouncementQueue(make_sender(CONFIG, client),
                                  pin_seconds=CONFIG.pin_seconds)
        queue.start()
        try:
            await client.connect(fetch_gift_info=True)
            await client.wait_for_complete()
        except Exception as e:
            print(f"[bot] connection ended with error: {e}", flush=True)
        finally:
            queue.stop()
            queue = None
        print("[bot] live session over; back to polling", flush=True)
        await asyncio.sleep(CONFIG.poll_seconds)


def main():
    if os.environ.get("PORT"):
        _start_keep_alive()
    try:
        asyncio.run(run_forever())
    except KeyboardInterrupt:
        print("[bot] stopped", flush=True)


if __name__ == "__main__":
    main()
