"""F-08: cross-chamber rules. Stdlib unittest: python -m unittest discover tests

(a) The second chamber opens only after the other chamber passed or adopted
    the measure.
(b) Enactment or a veto needs both chambers to have passed or adopted it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import replay_harness as h  # noqa: E402
from scripts.bulk_replay import load  # noqa: E402
from scripts.check import _executive, chamber_deletions  # noqa: E402

ENACTING = ("enacted", "enacted_line_item_veto", "vetoed")

_, BY_2025 = load("2025R1")


def ends_enacted(rows):
    item, halt, _ = h.replay("x", rows)
    return halt is None and any(entry[3] in ENACTING for entry in item.history)


class CrossChamber(unittest.TestCase):
    def test_sb976_replays_whole(self):
        self.assertTrue(ends_enacted(BY_2025["SB976"]))

    def test_vetoed_bill_with_origin_chamber_deleted_is_rejected(self):
        # SB976 (2025) was vetoed; the veto row is the Senate's, so it is kept.
        rows = [r for r in BY_2025["SB976"] if r["Chamber"] != "S" or _executive(r)]
        halt = h.replay("SB976", rows)[1]
        self.assertIsNotNone(halt)
        self.assertIn("both chambers", halt)

    def test_vetoed_bill_with_second_chamber_deleted_is_rejected(self):
        rows = [r for r in BY_2025["SB976"] if r["Chamber"] != "H" or _executive(r)]
        halt = h.replay("SB976", rows)[1]
        self.assertIsNotNone(halt)
        self.assertIn("both chambers", halt)

    def test_second_chamber_cannot_open_before_the_first_passes(self):
        rows = BY_2025["SB976"]
        first_house = next(i for i, r in enumerate(rows) if r["Chamber"] == "H")
        # Move the House's first row ahead of the Senate's vote.
        senate_pass = next(
            i for i, r in enumerate(rows)
            if r["Chamber"] == "S" and "Passed" in r["ActionText"]
        )
        moved = rows[:senate_pass] + [rows[first_house]] + [
            r for i, r in enumerate(rows[senate_pass:], senate_pass) if i != first_house
        ]
        halt = h.replay("SB976", moved)[1]
        self.assertIsNotNone(halt)
        self.assertIn("before", halt)

    def test_every_chamber_deletion_is_rejected_in_every_session(self):
        for session in ("2019R1", "2021R1", "2023R1", "2025R1"):
            by = BY_2025 if session == "2025R1" else load(session)[1]
            tried, rejected = chamber_deletions(by)
            self.assertGreater(tried, 0, session)
            self.assertEqual(rejected, tried, session)


if __name__ == "__main__":
    unittest.main()
