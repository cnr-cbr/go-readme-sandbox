from __future__ import annotations

from dataclasses import dataclass
import random
import unittest

from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    Board,
    CommandSource,
    GameRecord,
    GameStatus,
    Move,
    Pass,
    Position,
    Stone,
    position_key,
)
from readme_go.rules import (
    AcceptedMove,
    RejectedMove,
    apply_move,
    apply_pass,
    connected_group,
    liberties,
)
from readme_go.state import (
    AcceptedStateTransition,
    append_command,
    parse_game_state,
    replay_game,
    serialize_game_state,
)


OWNER = "cnr-cbr"


@dataclass(frozen=True, slots=True)
class RulesSimulation:
    trace: tuple[str, ...]
    position: Position
    accepted_placements: int
    rejected_candidates: int


def assert_position_invariants(
    case: unittest.TestCase,
    position: Position,
) -> None:
    visited: set[Point] = set()
    for row in range(position.board.size):
        for column in range(position.board.size):
            point = Point(row, column)
            if point in visited or position.board.at(point) is None:
                continue
            group = connected_group(position.board, point)
            visited.update(group)
            case.assertTrue(liberties(position.board, group))
    case.assertIn(position_key(position.board), position.seen_position_keys)


def assert_accepted_move(
    case: unittest.TestCase,
    before: Position,
    result: AcceptedMove,
) -> None:
    after = result.position
    case.assertIs(after.to_play, before.to_play.opponent)
    case.assertEqual(after.consecutive_passes, 0)
    case.assertEqual(
        len(after.seen_position_keys),
        len(before.seen_position_keys) + 1,
    )
    case.assertNotIn(
        position_key(after.board),
        before.seen_position_keys,
    )
    for captured in result.captured:
        case.assertIs(before.board.at(captured), before.to_play.opponent)
        case.assertIsNone(after.board.at(captured))
    if before.to_play is Stone.BLACK:
        case.assertEqual(
            after.black_captures - before.black_captures,
            len(result.captured),
        )
        case.assertEqual(
            after.white_captures,
            before.white_captures,
        )
    else:
        case.assertEqual(
            after.white_captures - before.white_captures,
            len(result.captured),
        )
        case.assertEqual(
            after.black_captures,
            before.black_captures,
        )
    assert_position_invariants(case, after)


def legal_moves(
    case: unittest.TestCase,
    position: Position,
) -> tuple[list[tuple[Point, AcceptedMove]], int]:
    accepted: list[tuple[Point, AcceptedMove]] = []
    rejected = 0
    for row in range(position.board.size):
        for column in range(position.board.size):
            point = Point(row, column)
            result = apply_move(position, Move(point))
            if isinstance(result, AcceptedMove):
                accepted.append((point, result))
            else:
                case.assertIsInstance(result, RejectedMove)
                case.assertIs(result.position, position)
                rejected += 1
    outside = apply_move(
        position,
        Move(Point(position.board.size, position.board.size)),
    )
    case.assertIsInstance(outside, RejectedMove)
    case.assertIs(outside.position, position)
    return accepted, rejected + 1


def simulate_rules_game(
    case: unittest.TestCase,
    *,
    seed: int,
    size: int,
    move_cap: int,
) -> RulesSimulation:
    generator = random.Random(seed)
    position = Position(board=Board.empty(size), to_play=Stone.BLACK)
    trace: list[str] = []
    accepted_placements = 0
    rejected_candidates = 0

    for action_index in range(move_cap):
        candidates, rejected = legal_moves(case, position)
        rejected_candidates += rejected
        force_pass = action_index >= move_cap - 2
        choose_pass = force_pass or not candidates or generator.randrange(7) == 0
        if choose_pass:
            before = position
            position = apply_pass(position).position
            case.assertIs(position.to_play, before.to_play.opponent)
            case.assertIs(position.board, before.board)
            case.assertEqual(
                position.seen_position_keys,
                before.seen_position_keys,
            )
            trace.append("pass")
            if position.consecutive_passes == 2:
                break
            continue

        point, result = generator.choice(candidates)
        assert_accepted_move(case, position, result)
        position = result.position
        accepted_placements += 1
        trace.append(f"{point.row},{point.column}")

    case.assertEqual(position.consecutive_passes, 2)
    return RulesSimulation(
        trace=tuple(trace),
        position=position,
        accepted_placements=accepted_placements,
        rejected_candidates=rejected_candidates,
    )


def issue_command(
    command: Move | Pass,
    identity: int,
) -> AcceptedCommand:
    return AcceptedCommand(
        command=command,
        source=CommandSource.ISSUE,
        actor_login=f"seeded-{identity}",
        actor_id=identity,
        issue_id=identity,
        issue_number=identity,
    )


def simulate_record_game(
    case: unittest.TestCase,
    *,
    seed: int,
    move_cap: int,
    random_passes: bool = True,
) -> GameRecord:
    generator = random.Random(seed)
    record = GameRecord(
        game_id=f"seed-{seed}",
        board_size=9,
        komi="7.5",
    )

    for action_index in range(move_cap):
        current = replay_game(record)
        if current.status is not GameStatus.ACTIVE:
            break
        candidates, _ = legal_moves(case, current.position)
        force_pass = action_index >= move_cap - 2
        choose_pass = (
            force_pass
            or not candidates
            or (random_passes and generator.randrange(6) == 0)
        )
        command: Move | Pass
        if choose_pass:
            command = Pass()
        else:
            point, candidate = generator.choice(candidates)
            assert_accepted_move(case, current.position, candidate)
            command = Move(point)

        identity = seed * 1_000 + action_index + 1
        transition = append_command(
            record,
            issue_command(command, identity),
            OWNER,
        )
        case.assertIsInstance(transition, AcceptedStateTransition)
        record = transition.record

        replayed = replay_game(record)
        case.assertEqual(replayed, transition.game)
        serialized = serialize_game_state(record, OWNER)
        case.assertEqual(parse_game_state(serialized, OWNER), record)

    case.assertIs(replay_game(record).status, GameStatus.FINISHED)
    case.assertLessEqual(record.revision, move_cap)
    return record


class SeededRulesSimulationTests(unittest.TestCase):
    def test_64_fixed_5x5_seeds_are_deterministic_and_finite(self) -> None:
        total_placements = 0
        total_rejections = 0
        for seed in range(64):
            with self.subTest(seed=seed):
                first = simulate_rules_game(
                    self,
                    seed=seed,
                    size=5,
                    move_cap=50,
                )
                second = simulate_rules_game(
                    self,
                    seed=seed,
                    size=5,
                    move_cap=50,
                )
                self.assertEqual(first, second)
                total_placements += first.accepted_placements
                total_rejections += first.rejected_candidates
        self.assertGreater(total_placements, 0)
        self.assertGreater(total_rejections, 0)

    def test_rejected_random_candidates_preserve_input_identity(self) -> None:
        simulation = simulate_rules_game(
            self,
            seed=8_675_309,
            size=5,
            move_cap=50,
        )

        self.assertGreater(simulation.rejected_candidates, 25)


class SeededCanonicalSimulationTests(unittest.TestCase):
    def test_16_fixed_9x9_histories_are_deterministic_and_finite(self) -> None:
        for seed in range(16):
            with self.subTest(seed=seed):
                first = simulate_record_game(
                    self,
                    seed=seed,
                    move_cap=100,
                )
                second = simulate_record_game(
                    self,
                    seed=seed,
                    move_cap=100,
                )
                self.assertEqual(
                    serialize_game_state(first, OWNER),
                    serialize_game_state(second, OWNER),
                )

    def test_move_cap_forces_two_distinct_actor_passes(self) -> None:
        record = simulate_record_game(
            self,
            seed=999,
            move_cap=30,
            random_passes=False,
        )

        self.assertEqual(record.revision, 30)
        self.assertIsInstance(record.moves[-2].command, Pass)
        self.assertIsInstance(record.moves[-1].command, Pass)
        self.assertNotEqual(
            record.moves[-2].actor_id,
            record.moves[-1].actor_id,
        )


if __name__ == "__main__":
    unittest.main()
