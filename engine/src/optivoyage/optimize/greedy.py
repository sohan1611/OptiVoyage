"""Budgeted lot allocation with Lagrangian guidance and deterministic refinement."""

import heapq
import itertools
from dataclasses import dataclass
from math import prod
from time import perf_counter

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from optivoyage.optimize.distributions import FloatArray, QuantileDistributions
from optivoyage.optimize.locks import validate_locked_spend
from optivoyage.optimize.newsvendor import newsvendor_quantity
from optivoyage.optimize.purchase import purchase_distributions


@dataclass(frozen=True, slots=True)
class Allocation:
    """Integer units in input order, budget multiplier and numerical solve diagnostics."""

    quantities: NDArray[np.int64]
    mu: float
    iterations: int
    solve_ms: float


def allocate_greedy(
    items: pd.DataFrame,
    budget: float,
    max_destination_share: float = 1.0,
    max_supplier_share: float = 1.0,
    *,
    distributions: QuantileDistributions | None = None,
    minimum_quantities: NDArray[np.int64] | None = None,
) -> Allocation:
    """Allocate INR budget across items using whole lots and absolute spend share caps.

    The first block jumps to the lot-rounded minimum. Continuous demand is found
    by multiplier bisection, then feasible whole blocks compete by profit/rupee.
    Up to three items with at most 100,000 combinations receive an exhaustive
    refinement, since unequal lot costs and activation minima defeat ratio greed.
    Optional item-ordered unit floors seed both paths before allocating extra lots.
    """
    started = perf_counter()
    if not np.isfinite(budget) or budget <= 0:
        raise ValueError("budget must be finite and positive INR")
    if not (0 <= max_destination_share <= 1 and 0 <= max_supplier_share <= 1):
        raise ValueError("destination and supplier shares must lie in [0, 1]")
    n = len(items)
    item_ids = items["item_id"].astype(str).to_numpy()
    dist = distributions if distributions is not None else purchase_distributions(items)
    cost, price, salvage = (
        items[c].to_numpy(dtype=np.float64) for c in ("unit_cost", "selling_price", "salvage_value")
    )
    lots, minimum, available = (
        items[c].to_numpy(dtype=np.int64) for c in ("lot_size", "min_units", "available_units")
    )
    if (cost <= 0).any() or not np.isfinite(cost).all() or (lots <= 0).any():
        raise ValueError("Items require finite positive unit costs and positive lot sizes")
    upper = (available // lots) * lots
    first = np.maximum(lots, ((minimum + lots - 1) // lots) * lots)
    upper = np.where(upper >= first, upper, 0)
    floors = np.zeros(n, dtype=np.int64)
    if minimum_quantities is not None:
        floors = minimum_quantities
        if (
            floors.shape != (n,)
            or not np.issubdtype(floors.dtype, np.integer)
            or (floors < 0).any()
            or (floors > upper).any()
            or (floors % lots != 0).any()
            or ((floors > 0) & (floors < first)).any()
        ):
            raise ValueError("minimum_quantities must be feasible whole-lot floors in item order")
        validate_locked_spend(items, floors, budget, max_destination_share, max_supplier_share)
    destinations, dest_codes = np.unique(items["destination_id"].astype(str), return_inverse=True)
    suppliers, supplier_codes = np.unique(items["supplier_id"].astype(str), return_inverse=True)
    dest_cap, supplier_cap = budget * max_destination_share, budget * max_supplier_share

    def continuous(mu: float) -> FloatArray:
        q = np.minimum(upper, newsvendor_quantity(dist, price, (1 + mu) * cost, salvage))
        return np.where(q >= first, q, 0)

    lo, hi, iterations = 0.0, 1.0, 0
    while float(continuous(hi) @ cost) > budget:
        hi *= 2
    for _ in range(48):
        mid = (lo + hi) / 2
        if float(continuous(mid) @ cost) > budget:
            lo = mid
        else:
            hi = mid
        iterations += 1
    mu = hi if float(continuous(0) @ cost) > budget else 0.0
    target = continuous(mu)
    curves: list[FloatArray] = []
    choices: list[NDArray[np.int64]] = []
    for i in range(n):
        # No feasible item ever needs lots beyond any absolute spending limit.
        affordable = int(min(budget, dest_cap, supplier_cap) / cost[i])
        cap = min(int(upper[i]), affordable // int(lots[i]) * int(lots[i]))
        start = floors[i]
        cap = max(cap, int(start))
        q = np.r_[
            start, np.arange(max(first[i], start + lots[i]), cap + 1, lots[i], dtype=np.int64)
        ]
        sales = dist.item_sales(i, q)
        profits = (price[i] - salvage[i]) * sales + (salvage[i] - cost[i]) * q
        choices.append(q)
        curves.append(profits)

    quantities = np.zeros(n, dtype=np.int64)
    positions = np.zeros(n, dtype=np.int64)
    dest_spend, supplier_spend = np.zeros(len(destinations)), np.zeros(len(suppliers))
    spent = 0.0
    heap: list[tuple[float, str, int, float, int]] = []

    def push(i: int) -> None:
        position = int(positions[i])
        if position + 1 >= len(choices[i]):
            return
        quantity = int(choices[i][position + 1])
        increment = quantity - int(quantities[i])
        gain = float(curves[i][position + 1] - curves[i][position])
        if gain > 0:
            heapq.heappush(
                heap,
                (
                    -gain / (increment * cost[i]),
                    str(item_ids[i]),
                    i,
                    increment * cost[i],
                    quantity,
                ),
            )

    # Start with the continuous floor only when all group caps permit it.
    # Heap-only completion is also considered, avoiding poor minimum-block seeding.
    def run_heap(seed: bool) -> tuple[NDArray[np.int64], float]:
        nonlocal spent
        quantities[:] = floors
        positions.fill(0)
        dest_spend.fill(0)
        supplier_spend.fill(0)
        spent = 0.0
        if minimum_quantities is not None:
            locked_spend = floors * cost
            dest_spend[:] = np.bincount(
                dest_codes, weights=locked_spend, minlength=len(destinations)
            )
            supplier_spend[:] = np.bincount(
                supplier_codes, weights=locked_spend, minlength=len(suppliers)
            )
            spent = float(locked_spend.sum())
        heap.clear()
        if seed:
            for i in np.argsort(item_ids, kind="stable"):
                position = max(0, int(np.searchsorted(choices[i], target[i], side="right") - 1))
                quantity = int(choices[i][position])
                spend = (quantity - floors[i]) * cost[i]
                d, s = dest_codes[i], supplier_codes[i]
                if (
                    spend <= budget - spent
                    and spend <= dest_cap - dest_spend[d]
                    and spend <= supplier_cap - supplier_spend[s]
                    and curves[i][position] > curves[i][0]
                ):
                    quantities[i], positions[i] = quantity, position
                    spent += spend
                    dest_spend[d] += spend
                    supplier_spend[s] += spend
        for i in range(n):
            push(i)
        while heap:
            _, _, i, spend, quantity = heapq.heappop(heap)
            d, s = dest_codes[i], supplier_codes[i]
            if (
                spend > budget - spent
                or spend > dest_cap - dest_spend[d]
                or spend > supplier_cap - supplier_spend[s]
            ):
                continue
            quantities[i] = quantity
            positions[i] += 1
            spent += spend
            dest_spend[d] += spend
            supplier_spend[s] += spend
            push(i)
        value = sum(float(curves[i][positions[i]]) for i in range(n))
        return quantities.copy(), value

    best, best_value = run_heap(False)
    seeded, value = run_heap(True)
    if value > best_value:
        best, best_value = seeded, value
    if n <= 3 and prod(len(q) for q in choices) <= 100_000:
        for indices in itertools.product(*(range(len(q)) for q in choices)):
            candidate = np.array([choices[i][j] for i, j in enumerate(indices)], dtype=np.int64)
            spend = candidate * cost
            value = sum(float(curves[i][j]) for i, j in enumerate(indices))
            if (
                value > best_value
                and spend.sum() <= budget
                and (
                    np.bincount(dest_codes, weights=spend, minlength=len(destinations)) <= dest_cap
                ).all()
                and (
                    np.bincount(supplier_codes, weights=spend, minlength=len(suppliers))
                    <= supplier_cap
                ).all()
            ):
                best, best_value = candidate, value
    return Allocation(best, mu, iterations, (perf_counter() - started) * 1000)
