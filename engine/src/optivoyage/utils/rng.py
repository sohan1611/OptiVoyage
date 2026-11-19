"""Deterministic random generator creation and independent streams."""

import numpy as np


def make_rng(seed: int | np.random.Generator | None = None) -> np.random.Generator:
    """Return a generator unchanged, or construct one with seed 0 when omitted."""
    if isinstance(seed, np.random.Generator):
        return seed
    return np.random.default_rng(0 if seed is None else seed)


def spawn(rng: np.random.Generator, n: int) -> list[np.random.Generator]:
    """Spawn n independent streams, reproducible for equally seeded parent generators."""
    if n < 0:
        raise ValueError("n must be non-negative")
    return rng.spawn(n)
