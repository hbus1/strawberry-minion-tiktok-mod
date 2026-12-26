#!/usr/bin/env python3
"""Unit tests with mocked events. Run: python -m unittest discover tests -v"""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import (Announcement, AnnouncementQueue, ComboTracker, GiftInput,
                  LevelTracker)
from sender import DryRunSender


def gift(repeat=1, end=True, diamonds=100, streakable=True, group=1,
         user="u1", handle="fan1", name="Rose"):
    return GiftInput(user_key=user, unique_id=handle, gift_id=5655,
                     gift_name=name, diamond_count=diamonds,
                     repeat_count=repeat, repeat_end=end,
                     streakable=streakable, group_id=group)


class ComboTests(unittest.TestCase):
    def test_combo_reaching_1k_announces_final_total_once(self):
        t = ComboTracker(threshold=1000)
        # 100-coin gift streaking: 5 (500), 10 (1,000), final 30 (3,000).
        self.assertIsNone(t.feed(gift(repeat=5, end=False), now=0))
        self.assertIsNone(t.feed(gift(repeat=10, end=False), now=1))
        ann = t.feed(gift(repeat=30, end=True), now=2)
        self.assertIsNotNone(ann)
        self.assertEqual(ann.coins, 3000)
        self.assertNotIn("coins", ann.text)
        self.assertIn("@fan1", ann.text)
        # Duplicate final frame must not announce twice.
        self.assertIsNone(t.feed(gift(repeat=30, end=True), now=3))

    def test_under_threshold_combo_no_announce(self):
        t = ComboTracker(threshold=1000)
        self.assertIsNone(t.feed(gift(repeat=5, end=False), now=0))
        self.assertIsNone(t.feed(gift(repeat=9, end=True), now=1))  # 900 coins

    def test_exactly_1k_announces(self):
        t = ComboTracker(threshold=1000)
        ann = t.feed(gift(repeat=1, end=True, diamonds=1000, streakable=False),
                     now=0)
        self.assertIsNotNone(ann)
        self.assertEqual(ann.coins, 1000)

    def test_single_big_gift_announces_immediately(self):
        t = ComboTracker(threshold=1000)
        ann = t.feed(gift(diamonds=5000, streakable=False, name="Galaxy"), now=0)
        self.assertIsNotNone(ann)
        self.assertIn("Galaxy", ann.text)
        self.assertNotIn("coins", ann.text)

    def test_single_small_gift_no_announce(self):
        t = ComboTracker(threshold=1000)
        self.assertIsNone(t.feed(gift(diamonds=1, streakable=False,
                                      name="Heart Me"), now=0))

    def test_missing_final_frame_flushes_after_idle(self):
        t = ComboTracker(threshold=1000, idle_seconds=15)
        t.feed(gift(repeat=20, end=False), now=0)   # 2,000 coins, no final
        self.assertEqual(t.flush_idle(now=10), [])  # not idle yet
        flushed = t.flush_idle(now=16)
        self.assertEqual(len(flushed), 1)
        self.assertEqual(flushed[0].coins, 2000)
        self.assertEqual(t.flush_idle(now=99), [])  # only once

    def test_two_users_combos_do_not_mix(self):
        t = ComboTracker(threshold=1000)
        t.feed(gift(repeat=6, end=False, user="a", handle="alice"), now=0)
        t.feed(gift(repeat=6, end=False, user="b", handle="bob"), now=0)
        self.assertIsNone(t.feed(gift(repeat=6, end=True, user="a",
                                      handle="alice"), now=1))  # 600 each
        self.assertIsNone(t.feed(gift(repeat=6, end=True, user="b",
                                      handle="bob"), now=1))


class LevelTests(unittest.TestCase):
    def test_barrage_upgrade_announces_exact_level_once(self):
        lt = LevelTracker()
        ann = lt.observe_upgrade("u1", "fan1", 25)
        self.assertIsNotNone(ann)
        self.assertEqual(ann.level, 25)
        self.assertIn("level 25", ann.text)
        self.assertIsNone(lt.observe_upgrade("u1", "fan1", 25))  # dupe

    def test_badge_first_sight_is_baseline_then_increase_announces(self):
        lt = LevelTracker()
        self.assertIsNone(lt.observe_badge("u1", "fan1", 24))  # baseline
        self.assertIsNone(lt.observe_badge("u1", "fan1", 24))  # same
        ann = lt.observe_badge("u1", "fan1", 25)               # leveled up
        self.assertIsNotNone(ann)
        self.assertEqual(ann.level, 25)
        self.assertIsNone(lt.observe_badge("u1", "fan1", 25))

    def test_barrage_and_badge_do_not_double_announce(self):
        lt = LevelTracker()
        self.assertIsNotNone(lt.observe_upgrade("u1", "fan1", 25))
        self.assertIsNone(lt.observe_badge("u1", "fan1", 25))

    def test_no_level_no_announce(self):
        lt = LevelTracker()
        self.assertIsNone(lt.observe_badge("u1", "fan1", None))
        self.assertIsNone(lt.observe_upgrade("u1", "fan1", 0))


class QueueTests(unittest.TestCase):
    def test_queue_order_and_pin_attempts(self):
        async def run():
            sender = DryRunSender()
            q = AnnouncementQueue(sender, pin_seconds=0)
            q.start()
            for i in range(3):
                q.put(Announcement(kind="gift", text=f"announcement {i}"))
            await q.join()
            q.stop()
            return sender, q

        sender, q = asyncio.run(run())
        self.assertEqual(sender.sent,
                         ["announcement 0", "announcement 1", "announcement 2"])
        self.assertEqual(len(sender.pin_attempts), 3)
        self.assertEqual([a.text for a, _, _ in q.history], sender.sent)

    def test_queue_holds_pin_slot_between_announcements(self):
        async def run():
            sender = DryRunSender()
            q = AnnouncementQueue(sender, pin_seconds=0.2)
            q.start()
            start = asyncio.get_event_loop().time()
            q.put(Announcement(kind="gift", text="first"))
            q.put(Announcement(kind="gift", text="second"))
            await q.join()
            elapsed = asyncio.get_event_loop().time() - start
            q.stop()
            return elapsed

        # Second announcement waits for the first one's pin slot.
        self.assertGreaterEqual(asyncio.run(run()), 0.2)


if __name__ == "__main__":
    unittest.main()
