"""Opt-in checks that are excluded from the default release suite."""

from __future__ import annotations

import unittest


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    del standard_tests, pattern
    return loader.suiteClass()
