from __future__ import annotations

import unittest

from readme_go.model import GameStatus
from readme_go.state import replay_game
from scripts.benchmark_rules import build_record, measure_record


class PerformanceProbeTests(unittest.TestCase):
    def test_19x19_replay_and_legal_enumeration_are_reproducible(self) -> None:
        record = build_record(move_count=120)

        self.assertEqual(record.board_size, 19)
        self.assertEqual(record.revision, 120)
        self.assertIs(replay_game(record).status, GameStatus.ACTIVE)

        first = measure_record(record)
        second = measure_record(record)

        self.assertEqual(first.revision, 120)
        self.assertEqual(first.legal_moves, second.legal_moves)
        self.assertGreater(first.legal_moves, 0)
        self.assertGreaterEqual(first.replay_seconds, 0)
        self.assertGreaterEqual(first.enumeration_seconds, 0)


if __name__ == "__main__":
    unittest.main()
