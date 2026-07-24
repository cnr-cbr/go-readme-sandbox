from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import random
import sys
from time import perf_counter


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from readme_go.coordinates import Point
from readme_go.model import (
    AcceptedCommand,
    Board,
    CommandSource,
    GameRecord,
    Move,
    Position,
    Stone,
)
from readme_go.rules import AcceptedMove, apply_move
from readme_go.state import replay_game


OWNER = "cnr-cbr"
BOARD_SIZE = 19
SEED = 20_260_724


@dataclass(frozen=True, slots=True)
class Measurement:
    revision: int
    legal_moves: int
    replay_seconds: float
    enumeration_seconds: float


def build_record(move_count: int) -> GameRecord:
    if (
        isinstance(move_count, bool)
        or not isinstance(move_count, int)
        or not 1 <= move_count <= 200
    ):
        raise ValueError("move count must be between 1 and 200")

    generator = random.Random(SEED)
    position = Position(
        board=Board.empty(BOARD_SIZE),
        to_play=Stone.BLACK,
    )
    points = [
        Point(row, column)
        for row in range(BOARD_SIZE)
        for column in range(BOARD_SIZE)
    ]
    history: list[AcceptedCommand] = []

    for identity in range(1, move_count + 1):
        candidates = points.copy()
        generator.shuffle(candidates)
        for point in candidates:
            result = apply_move(position, Move(point))
            if not isinstance(result, AcceptedMove):
                continue
            history.append(
                AcceptedCommand(
                    command=Move(point),
                    source=CommandSource.ISSUE,
                    actor_login=f"benchmark-{identity}",
                    actor_id=identity,
                    issue_id=identity,
                    issue_number=identity,
                )
            )
            position = result.position
            break
        else:
            raise RuntimeError("unable to construct benchmark history")

    record = GameRecord(
        game_id="benchmark-19x19",
        board_size=BOARD_SIZE,
        komi="7.5",
        moves=tuple(history),
    )
    if replay_game(record).position != position:
        raise RuntimeError("benchmark construction did not replay exactly")
    return record


def measure_record(record: GameRecord) -> Measurement:
    replay_start = perf_counter()
    replayed = replay_game(record)
    replay_seconds = perf_counter() - replay_start

    enumeration_start = perf_counter()
    legal_moves = sum(
        isinstance(
            apply_move(replayed.position, Move(Point(row, column))),
            AcceptedMove,
        )
        for row in range(record.board_size)
        for column in range(record.board_size)
    )
    enumeration_seconds = perf_counter() - enumeration_start
    return Measurement(
        revision=record.revision,
        legal_moves=legal_moves,
        replay_seconds=replay_seconds,
        enumeration_seconds=enumeration_seconds,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Measure representative 19x19 replay and legality"
    )
    parser.add_argument("--moves", type=int, default=120)
    parser.add_argument(
        "--investigate-seconds",
        type=float,
        default=2.0,
    )
    arguments = parser.parse_args()

    measurement = measure_record(build_record(arguments.moves))
    document = asdict(measurement)
    document["investigate"] = (
        measurement.replay_seconds > arguments.investigate_seconds
        or measurement.enumeration_seconds
        > arguments.investigate_seconds
    )
    print(
        json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
