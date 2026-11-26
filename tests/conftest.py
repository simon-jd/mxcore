"""Result-staleness tests that are expected to fail until the refactor reruns their results.

The refactor (docs/review/refactor-review.md, "Refactor plan") changes inputs of recorded results before step 8
reruns them: moving the phase-3 vectors to vectors/p3/ (step 1) edits uvm/tile/, which is in the phase-3 mutation
staleness list (tests/test_mutants.py P3_PATHS). Each test in STALE_UNTIL_RERUN is marked xfail(strict=True), so
it must keep failing while its results are stale; a pass is reported as an error. No other test may be listed here,
and the set holds node ids, not patterns. Step 8 reruns the results and deletes this file.
"""
import pytest

STALE_UNTIL_RERUN = {
    "tests/test_mutants.py::test_p3_mutation_results_match_head",
}


def pytest_collection_modifyitems(config, items):
    for item in items:
        if item.nodeid in STALE_UNTIL_RERUN:
            item.add_marker(pytest.mark.xfail(strict=True, reason="results rerun in refactor step 8 "
                                                                  "(docs/review/refactor-review.md)"))
