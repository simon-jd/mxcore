"""Mutation-result staleness that stays expected-fail until WP07 reruns mutation.

Coverage and formal freshness are checked for real (tests/test_results_fresh.py). Only the mutation cases are
listed here: their inputs changed in earlier refactor steps and WP07 owns the rerun. Each id is xfail(strict=True),
so a pass is an error. The set holds node ids, not patterns. WP07 clears it.
"""
import pytest

STALE_UNTIL_RERUN = {
    "tests/test_results_fresh.py::test_results_match_head[mutation-phase2]",
    "tests/test_results_fresh.py::test_results_match_head[mutation-phase3]",
}


def pytest_collection_modifyitems(config, items):
    for item in items:
        if item.nodeid in STALE_UNTIL_RERUN:
            item.add_marker(pytest.mark.xfail(strict=True, reason="results rerun in refactor step 8 "
                                                                  "(docs/review/refactor-review.md)"))
