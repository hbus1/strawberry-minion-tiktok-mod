#!/usr/bin/env python3
"""PC-helper queue + sender tests. Run: python -m unittest discover tests -v"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import Config
from helper_queue import HelperQueue
from sender import DryRunSender, HelperSender, make_sender


class HelperQueueTests(unittest.TestCase):
    def test_pending_oldest_first_with_ids(self):
        q = HelperQueue()
        a = q.put("first", now=100)
        b = q.put("second", now=101)
        items = q.pending(now=102)
        self.assertEqual([i["id"] for i in items], [a, b])
        self.assertEqual([i["text"] for i in items], ["first", "second"])

    def test_lease_prevents_double_handout_then_lapses(self):
        q = HelperQueue(lease_seconds=20)
        q.put("hello", now=0)
        self.assertEqual(len(q.pending(now=1)), 1)
        self.assertEqual(q.pending(now=2), [])       # leased, not re-offered
        self.assertEqual(len(q.pending(now=22)), 1)  # lease lapsed, retry

    def test_ack_removes_for_good(self):
        q = HelperQueue()
        item = q.put("hello", now=0)
        self.assertTrue(q.ack(item))
        self.assertFalse(q.ack(item))  # already gone, harmless
        self.assertEqual(q.pending(now=100), [])

    def test_expires_after_two_minutes(self):
        q = HelperQueue(expiry_seconds=120)
        q.put("stale", now=0)
        self.assertEqual(len(q.pending(now=119)), 1)
        q2 = HelperQueue(expiry_seconds=120)
        q2.put("stale", now=0)
        self.assertEqual(q2.pending(now=121), [])  # never posts late

    def test_full_queue_drops(self):
        q = HelperQueue(max_pending=2)
        self.assertIsNotNone(q.put("a", now=0))
        self.assertIsNotNone(q.put("b", now=0))
        self.assertIsNone(q.put("c", now=0))


class HelperSenderTests(unittest.TestCase):
    def test_sender_queues_instead_of_posting(self):
        q = HelperQueue()
        sender = HelperSender(queue=q)
        item_id = asyncio.run(sender.send("🍓💎 test — 1,000 coins!"))
        self.assertIsNotNone(item_id)
        self.assertEqual(q.pending()[0]["text"], "🍓💎 test — 1,000 coins!")
        self.assertFalse(asyncio.run(sender.pin(item_id, "x")))  # manual pin

    def test_live_with_token_picks_helper(self):
        cfg = Config(dry_run=False)
        with mock.patch.dict(os.environ, {"HELPER_TOKEN": "test-token"}):
            self.assertIsInstance(make_sender(cfg, client=None), HelperSender)

    def test_dry_run_never_queues(self):
        cfg = Config(dry_run=True)
        with mock.patch.dict(os.environ, {"HELPER_TOKEN": "test-token"}):
            self.assertIsInstance(make_sender(cfg, client=None), DryRunSender)

    def test_live_without_token_or_cookies_falls_back_dry(self):
        cfg = Config(dry_run=False)
        env = {k: v for k, v in os.environ.items()
               if k not in ("HELPER_TOKEN", "TIKTOK_SESSION_ID",
                            "TIKTOK_TARGET_IDC")}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIsInstance(make_sender(cfg, client=None), DryRunSender)


if __name__ == "__main__":
    unittest.main()


class PinPlumbingTests(unittest.TestCase):
    def test_pin_ids_ride_with_item(self):
        q = HelperQueue()
        q.put("gift!", pin_comment_id="123", pin_room_id="456")
        item = q.pending()[0]
        self.assertEqual(item["pin_comment_id"], "123")
        self.assertEqual(item["pin_room_id"], "456")
