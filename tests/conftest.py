import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import gc

import pytest


@pytest.fixture(autouse=True)
def _nex10_cleanup():
    """NEX-10: collect Qt/Python reference cycles between tests so closed MainWindow trees are
    reclaimed instead of accumulating in the single test process (the whole-suite hang cause).

    MainWindow sets WA_DeleteOnClose, so close() reclaims the window tree via deleteLater, which the
    event loop drains during the test event pumps; gc.collect() here breaks any remaining signal/slot
    cycles so the wrappers are freed promptly.

    No processEvents() here on purpose: it would drain the test's queued deleteLater *before* the
    window fixture teardown runs, making that teardown's close() hit an already-deleted C++ object
    (RuntimeError). No forced deleteLater on top-level widgets either: that caused use-after-free
    segfaults in tests whose windows fixtures still reference.
    """
    yield
    gc.collect()
