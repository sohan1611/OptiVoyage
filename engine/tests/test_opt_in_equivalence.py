"""Experimental settings left at their published defaults are indistinguishable from omitting them.

Every experimental switch is listed below with its published default. Discovery tests fail when a
new switch appears on the backtest request or the simulator configuration without being listed,
so each new switch must come with an equivalence check.
"""

import json
import typing
from dataclasses import fields, replace

import pandas as pd
import pytest
from pydantic import BaseModel

import optivoyage.config.models as config_models
from optivoyage.backtest import BacktestRequest
from optivoyage.config import config_hash, dataset_config, load_preset
from optivoyage.twin.catalog import Catalog
from optivoyage.twin.simulator import TwinOutput, simulate

BUDGET = 50_000_000.0

# Backtest request switches and their published defaults.
BACKTEST_SWITCHES: dict[str, object] = {
    "long_lead_pickup": False,
    "sale_price_calibration": True,
}

# Simulator configuration switches: (model name, field) -> published default.
SIMULATOR_SWITCHES: dict[tuple[str, str], object] = {
    ("DynamicsConfig", "hotel_lead_profile"): "gamma",
    ("DynamicsConfig", "hotel_offer_leads"): None,
}


def _discovered_backtest_switches() -> set[str]:
    hints = typing.get_type_hints(BacktestRequest)
    return {field.name for field in fields(BacktestRequest) if hints[field.name] is bool}


def _discovered_simulator_switches() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for name, model in vars(config_models).items():
        if not (
            isinstance(model, type)
            and issubclass(model, BaseModel)
            and model.__module__ == config_models.__name__
        ):
            continue
        for field_name, info in model.model_fields.items():
            annotation = info.annotation
            # Choice-valued settings and settings that default to "absent" are experiment switches.
            if typing.get_origin(annotation) is typing.Literal or (
                info.default is None and not info.is_required()
            ):
                found.add((name, field_name))
    return found


def test_every_backtest_switch_is_listed() -> None:
    assert _discovered_backtest_switches() == set(BACKTEST_SWITCHES)


def test_every_simulator_switch_is_listed() -> None:
    assert _discovered_simulator_switches() == set(SIMULATOR_SWITCHES)


@pytest.mark.parametrize(("name", "default"), sorted(BACKTEST_SWITCHES.items()))
@pytest.mark.parametrize("lead", [8, 12, 15])
def test_backtest_switch_at_default_matches_omission(name: str, default: object, lead: int) -> None:
    omitted = BacktestRequest(budget=BUDGET, seed=7, decision_lead_weeks=lead)
    explicit = replace(omitted, **{name: default})
    assert getattr(omitted, name) == default
    assert explicit == omitted
    # The serialized request is the report and cache fingerprint input.
    assert json.dumps(explicit.to_dict(), sort_keys=True) == json.dumps(
        omitted.to_dict(), sort_keys=True
    )
    assert name not in explicit.to_dict()


@pytest.mark.parametrize(("key", "default"), sorted(SIMULATOR_SWITCHES.items()))
def test_simulator_switch_at_default_matches_omission(
    key: tuple[str, str], default: object
) -> None:
    model_name, field_name = key
    assert model_name == "DynamicsConfig"
    omitted = load_preset("tiny")
    explicit = omitted.model_copy(
        update={"dynamics": omitted.dynamics.model_copy(update={field_name: default})}
    )
    assert getattr(omitted.dynamics, field_name) == default
    assert explicit == omitted
    assert dataset_config(explicit) == dataset_config(omitted)
    assert config_hash(explicit) == config_hash(omitted)


def test_explicit_simulator_defaults_generate_identical_data(
    tiny_catalog: Catalog, tiny_twin: TwinOutput
) -> None:
    config = tiny_catalog.config
    explicit = config.model_copy(
        update={
            "dynamics": config.dynamics.model_copy(
                update={field: default for (_, field), default in SIMULATOR_SWITCHES.items()}
            )
        }
    )
    regenerated = simulate(explicit, tiny_catalog)
    assert regenerated.observed.keys() == tiny_twin.observed.keys()
    for name, frame in tiny_twin.observed.items():
        pd.testing.assert_frame_equal(regenerated.observed[name], frame, obj=name)
    for name, frame in tiny_twin.hidden.items():
        pd.testing.assert_frame_equal(regenerated.hidden[name], frame, obj=name)
