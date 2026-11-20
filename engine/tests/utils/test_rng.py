import numpy as np

from optivoyage.utils.rng import make_rng, spawn


def test_same_seed_identical_draws() -> None:
    np.testing.assert_array_equal(make_rng(7).normal(size=100), make_rng(7).normal(size=100))


def test_default_seed_and_identity() -> None:
    np.testing.assert_array_equal(make_rng().random(10), make_rng(0).random(10))
    rng = make_rng(7)
    assert make_rng(rng) is rng


def test_children_independent_and_reproducible() -> None:
    children = spawn(make_rng(42), 3)
    repeated = spawn(make_rng(42), 3)
    draws = [child.random(100) for child in children]
    for draw, child in zip(draws, repeated, strict=True):
        np.testing.assert_array_equal(draw, child.random(100))
    for i in range(len(draws)):
        for j in range(i):
            assert not np.array_equal(draws[i], draws[j])
