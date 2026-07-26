from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from readme_go.coordinates import Point
from readme_go.model import GameRecord, GameStatus, Pass, Stone
from readme_go.state import (
    InvalidState,
    load_game_state,
    parse_game_state,
    replay_game,
    serialize_game_state,
)


REPOSITORY = Path(__file__).resolve().parents[2]
EXAMPLE_STATE = REPOSITORY / "docs" / "state-v1.example.json"
REPOSITORY_OWNER = "cnr-cbr"


def example_document() -> dict[str, object]:
    return json.loads(EXAMPLE_STATE.read_text(encoding="utf-8"))


def encoded(document: dict[str, object]) -> str:
    return json.dumps(document)


class CanonicalStateTests(unittest.TestCase):
    def test_example_loads_and_serializes_byte_for_byte(self) -> None:
        record = load_game_state(EXAMPLE_STATE, REPOSITORY_OWNER)

        self.assertEqual(
            serialize_game_state(record, REPOSITORY_OWNER),
            EXAMPLE_STATE.read_bytes(),
        )

    def test_example_replays_to_expected_derived_state(self) -> None:
        record = load_game_state(EXAMPLE_STATE, REPOSITORY_OWNER)

        replayed = replay_game(record)

        self.assertEqual(replayed.revision, 3)
        self.assertEqual(replayed.position.to_play, Stone.WHITE)
        self.assertEqual(replayed.position.black_captures, 0)
        self.assertEqual(replayed.position.white_captures, 0)
        self.assertEqual(replayed.position.consecutive_passes, 1)
        self.assertEqual(replayed.status, GameStatus.ACTIVE)
        self.assertEqual(
            replayed.position.board.at(Point(row=5, column=3)),
            Stone.BLACK,
        )
        self.assertEqual(
            replayed.position.board.at(Point(row=5, column=4)),
            Stone.WHITE,
        )
        self.assertEqual(replayed.position.last_move, Point(row=5, column=4))
        self.assertIsInstance(replayed.last_action.command, Pass)
        self.assertEqual(replayed.last_action.actor_login, "black-player")

    def test_unknown_schema_rules_top_or_move_field_is_invalid(self) -> None:
        cases: list[dict[str, object]] = []
        unknown_schema = example_document()
        unknown_schema["schema_version"] = 2
        cases.append(unknown_schema)
        unknown_rules = example_document()
        unknown_rules["ruleset"] = "unknown"
        cases.append(unknown_rules)
        unknown_top = example_document()
        unknown_top["surprise"] = True
        cases.append(unknown_top)
        unknown_move = example_document()
        moves = unknown_move["moves"]
        assert isinstance(moves, list)
        assert isinstance(moves[0], dict)
        moves[0]["surprise"] = True
        cases.append(unknown_move)

        for document in cases:
            with self.subTest(document=document):
                with self.assertRaises(InvalidState):
                    parse_game_state(encoded(document), REPOSITORY_OWNER)

    def test_duplicate_issue_id_is_invalid(self) -> None:
        document = example_document()
        moves = document["moves"]
        assert isinstance(moves, list)
        assert isinstance(moves[0], dict)
        assert isinstance(moves[1], dict)
        moves[1]["issue_id"] = moves[0]["issue_id"]

        with self.assertRaises(InvalidState):
            parse_game_state(encoded(document), REPOSITORY_OWNER)

    def test_illegal_move_in_history_is_invalid(self) -> None:
        document = example_document()
        moves = document["moves"]
        assert isinstance(moves, list)
        assert isinstance(moves[1], dict)
        moves[1]["coordinate"] = "D4"

        with self.assertRaises(InvalidState):
            parse_game_state(encoded(document), REPOSITORY_OWNER)

    def test_noncanonical_game_id_komi_or_coordinate_is_invalid(self) -> None:
        cases: list[dict[str, object]] = []
        bad_game_id = example_document()
        bad_game_id["game_id"] = "-sandbox-001"
        cases.append(bad_game_id)
        bad_komi = example_document()
        bad_komi["komi"] = "7.50"
        cases.append(bad_komi)
        bad_coordinate = example_document()
        moves = bad_coordinate["moves"]
        assert isinstance(moves, list)
        assert isinstance(moves[0], dict)
        moves[0]["coordinate"] = "d4"
        cases.append(bad_coordinate)

        for document in cases:
            with self.subTest(document=document):
                with self.assertRaises(InvalidState):
                    parse_game_state(encoded(document), REPOSITORY_OWNER)

    def test_duplicate_json_object_key_is_invalid(self) -> None:
        raw = EXAMPLE_STATE.read_text(encoding="utf-8").replace(
            '"schema_version": 1,',
            '"schema_version": 1,\n  "schema_version": 1,',
            1,
        )

        with self.assertRaises(InvalidState):
            parse_game_state(raw, REPOSITORY_OWNER)

    def test_command_fields_are_exact_for_each_shape(self) -> None:
        document = example_document()
        moves = document["moves"]
        assert isinstance(moves, list)
        pass_record = deepcopy(moves[2])
        assert isinstance(pass_record, dict)
        pass_record["coordinate"] = "A1"
        moves[2] = pass_record

        with self.assertRaises(InvalidState):
            parse_game_state(encoded(document), REPOSITORY_OWNER)

    def test_supported_board_sizes_round_trip_and_replay(self) -> None:
        for size in (9, 13, 19):
            with self.subTest(size=size):
                record = GameRecord(
                    game_id=f"state-{size}",
                    board_size=size,
                    komi="7.5",
                )
                serialized = serialize_game_state(
                    record,
                    REPOSITORY_OWNER,
                )
                parsed = parse_game_state(
                    serialized,
                    REPOSITORY_OWNER,
                )
                replayed = replay_game(parsed)

                self.assertEqual(parsed, record)
                self.assertEqual(replayed.position.board.size, size)
                self.assertEqual(
                    len(replayed.position.board.cells),
                    size * size,
                )


if __name__ == "__main__":
    unittest.main()
