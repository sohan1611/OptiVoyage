"""Memory reclamation and resource admission for the small demo instance."""

import ctypes
import gc
import logging
import sys
from threading import Lock

from optivoyage_api.errors import ProblemError

logger = logging.getLogger(__name__)
COMPUTE_BUSY = "Another computation is running. Wait for it to finish and retry."


def release_memory() -> None:
    """Release unreachable objects, Arrow's native pool and free glibc arenas after computation."""
    gc.collect()
    # Parquet reads use Arrow's own allocator, which malloc_trim cannot reclaim.
    import pyarrow as pa

    pa.default_memory_pool().release_unused()
    if sys.platform == "linux":
        libc = ctypes.CDLL(None)
        trim = getattr(libc, "malloc_trim", None)
        if trim is not None:
            trim.argtypes = [ctypes.c_size_t]
            trim.restype = ctypes.c_int
            trim(0)


class ComputeGate:
    """Admit only one memory-intensive operation, rejecting overlap before allocation."""

    def __init__(self) -> None:
        self._lock = Lock()

    def __enter__(self) -> None:
        if not self._lock.acquire(blocking=False):
            raise ProblemError(
                503,
                "Demo server busy",
                COMPUTE_BUSY,
            )

    def __exit__(self, *args: object) -> None:
        try:
            release_memory()
        finally:
            self._lock.release()
