"""Later hidden market perturbations cannot change current revealed decisions."""

import shutil
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore
from optivoyage.ops import OpsSession, SimSessionRequest
from optivoyage.ops.market import EVENTS
from optivoyage.pipeline.planning import PlanLine


def test_unrevealed_rows_do_not_affect_current_state(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
    tmp_path: Path,
) -> None:
    store, plan = constructed
    clone_path = tmp_path / "datasets" / store.path.name
    shutil.copytree(store.path, clone_path)
    cutoff = pd.Timestamp("2026-11-23")
    for name, event in EVENTS.items():
        path = clone_path / "hidden" / f"future_{name}.parquet"
        frame = pd.read_parquet(path)
        later = frame[event] > cutoff
        assert later.any() or name == "allotment_offers"
        for column in {
            "bookings": ("units", "avg_price"),
            "cancellations": ("units",),
            "rate_quotes": ("market_rate",),
            "allotment_offers": ("unit_cost", "available_units"),
        }[name]:
            frame.loc[later, column] = frame.loc[later, column] * 17
        if name == "allotment_offers":
            # Add a valid new offer after the cutoff, without changing current rows.
            extra = frame.iloc[[0]].copy()
            extra["offer_id"] = "unseen-new-offer"
            extra["offer_week"] += pd.Timedelta(weeks=1)
            extra["unit_cost"] *= 17
            frame = pd.concat([frame, extra], ignore_index=True)
        frame.to_parquet(path, index=False)
    altered = DatasetStore.open(tmp_path, store.path.name)
    original, changed = (
        OpsSession(s, plan, SimSessionRequest("plan", 7)) for s in (store, altered)
    )
    original.advance()
    changed.advance()
    assert original.to_dict() == changed.to_dict()
    assert original.alerts == changed.alerts
    assert original.ledger() == changed.ledger()
    for line in plan:
        assert original.pickup(line.line_id) == changed.pickup(line.line_id)
    for alert in original.alerts:
        if alert.status == "open":
            left = original.recommendation(alert.alert_id)
            right = changed.recommendation(alert.alert_id)
            assert left == right
            assert original.apply(replace(left, dry_run=True)) == changed.apply(
                replace(right, dry_run=True)
            )
            assert original.apply(left) == changed.apply(right)
    assert original.to_dict() == changed.to_dict()
    assert original.ledger() == changed.ledger()
    original.advance()
    changed.advance()
    assert original.to_dict() != changed.to_dict()


def test_hidden_access_is_confined_to_reveal(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, plan = constructed
    original = DatasetStore.hidden
    accesses: list[str] = []

    def read_hidden(self: DatasetStore, name: str) -> pd.DataFrame:
        assert self.allow_hidden
        assert name in {"product_params"} | {f"future_{name}" for name in EVENTS}
        accesses.append(name)
        return original(self, name)

    monkeypatch.setattr(DatasetStore, "hidden", read_hidden)
    session = OpsSession(store, plan, SimSessionRequest("p", 0))
    initial = list(accesses)
    assert len(initial) == 5
    session.advance()
    _ = (
        session.alerts,
        session.kpis(),
        session.pickup(plan[0].line_id),
        session.to_dict(),
        session.ledger(),
    )
    snapshot = session.to_dict()
    restored = OpsSession.from_dict(snapshot, store)
    assert restored.summary() == session.summary()
    assert restored.prioritized_alerts() == session.prioritized_alerts()
    assert restored.events == session.events
    assert restored.pickup(plan[0].line_id) == session.pickup(plan[0].line_id)
    assert restored.ledger() == session.ledger()
    assert accesses == initial
    assert restored.advance() == session.advance()
    assert accesses == initial * 2
    assert not store.allow_hidden
