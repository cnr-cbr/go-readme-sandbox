from __future__ import annotations

import os
from pathlib import Path
import unittest


REFERENCE_ROOT_VALUE = os.environ.get("README_GO_REFERENCE_ROOT")
REFERENCE_ROOT = (
    Path(REFERENCE_ROOT_VALUE)
    if REFERENCE_ROOT_VALUE
    else None
)
REFERENCE_REASON = (
    "no owner-supplied pinned reference-engine checkout; "
    "production tests remain independent"
)


@unittest.skipUnless(REFERENCE_ROOT is not None, REFERENCE_REASON)
class OptionalReferenceEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        assert REFERENCE_ROOT is not None
        if not (REFERENCE_ROOT / ".git").exists():
            self.skipTest(
                "configured reference root is not a pinned source checkout"
            )
        self.skipTest(
            "a supplied checkout requires license, API, and rules review "
            "before an adapter is enabled"
        )

    def test_ordinary_placement_legality_and_board_match(self) -> None:
        pass

    def test_capture_and_suicide_results_match(self) -> None:
        pass

    def test_immediate_ko_rejection_matches(self) -> None:
        pass


class IncompatibleReferenceCasesTests(unittest.TestCase):
    @unittest.skip(
        "positional superko, pass completion, scoring, owner resignation, "
        "and terminal behavior are intentionally project-specific"
    )
    def test_project_specific_cases_are_not_compared(self) -> None:
        pass


if __name__ == "__main__":
    unittest.main()
