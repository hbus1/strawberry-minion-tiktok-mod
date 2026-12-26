#!/usr/bin/env python3
"""Pending-announcement queue for the free PC helper (Chrome extension).

Why this exists: EulerStream's send-chat is a paid add-on (401 on the free
key), so the Render bot cannot post by itself for free. Instead it queues
each announcement here, and a Chrome extension on the user's PC — signed in
as @strawberry.minion4, sitting in the live — polls this queue, types the
message into TikTok's own web chat box, and acks it.

Rules baked in:
  - Every announcement gets a unique id + timestamp.
  - Announcements expire after EXPIRY_SECONDS (default 120): a stale
    "just sent Galaxy" must never post minutes late.
  - Polling leases items for LEASE_SECONDS so a second poll (or a second
    tab) doesn't hand out the same announcement twice; if the helper dies
    mid-type and never acks, the lease lapses and the item is offered again
    (until it expires). The extension also remembers ids it already typed.
  - Ack removes the item for good. Acking an unknown/expired id is fine.
  - Thread-safe: the HTTP server runs in its own thread, the bot's event
    loop enqueues from another.
"""

import threading
import time
import uuid

EXPIRY_SECONDS = 120.0
LEASE_SECONDS = 20.0
MAX_PENDING = 50


class HelperQueue:
    def __init__(self, expiry_seconds=EXPIRY_SECONDS,
                 lease_seconds=LEASE_SECONDS, max_pending=MAX_PENDING):
        self.expiry_seconds = expiry_seconds
        self.lease_seconds = lease_seconds
        self.max_pending = max_pending
        self._lock = threading.Lock()
        self._items = {}  # id -> {id, text, created_at, leased_until}

    def _prune_locked(self, now):
        expired = [i for i, it in self._items.items()
                   if now - it["created_at"] > self.expiry_seconds]
        for i in expired:
            del self._items[i]
        return len(expired)

    def put(self, text, now=None, pin_comment_id="", pin_room_id=""):
        """Queue one announcement. Returns its id, or None if full."""
        now = time.time() if now is None else now
        with self._lock:
            self._prune_locked(now)
            if len(self._items) >= self.max_pending:
                print(f"[helper] queue full, dropping: {text}", flush=True)
                return None
            item_id = uuid.uuid4().hex[:16]
            self._items[item_id] = {
                "id": item_id,
                "text": text,
                "created_at": now,
                "leased_until": 0.0,
                "pin_comment_id": str(pin_comment_id or ""),
                "pin_room_id": str(pin_room_id or ""),
            }
            return item_id

    def pending(self, now=None):
        """Announcements ready to type, oldest first. Leases what it returns
        so overlapping polls don't double-hand the same item."""
        now = time.time() if now is None else now
        with self._lock:
            self._prune_locked(now)
            ready = [it for it in self._items.values()
                     if it["leased_until"] <= now]
            ready.sort(key=lambda it: it["created_at"])
            for it in ready:
                it["leased_until"] = now + self.lease_seconds
            return [{"id": it["id"], "text": it["text"],
                     "created_at": it["created_at"],
                     "pin_comment_id": it.get("pin_comment_id", ""),
                     "pin_room_id": it.get("pin_room_id", "")}
                    for it in ready]

    def ack(self, item_id):
        """Helper typed it: remove for good. True if it was still queued."""
        with self._lock:
            return self._items.pop(item_id, None) is not None

    def __len__(self):
        with self._lock:
            self._prune_locked(time.time())
            return len(self._items)


# One shared queue for the whole process (bot enqueues, HTTP serves).
HELPER_QUEUE = HelperQueue()
