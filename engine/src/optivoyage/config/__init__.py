"""Packaged simulation presets and stable configuration fingerprints."""

import hashlib
import json
from importlib.resources import files

import yaml

from optivoyage.config.models import (
    DGCA_FLIGHT_MONTHLY_MULTIPLIERS,
    NEUTRAL_FLIGHT_MONTHLY_MULTIPLIERS,
    DynamicsConfig,
    SimulationConfig,
)

__all__ = ["DynamicsConfig", "SimulationConfig", "config_hash", "dataset_config", "load_preset"]


def load_preset(name: str) -> SimulationConfig:
    """Load a packaged tiny, small or full YAML preset without wall-clock defaults."""
    if name not in {"tiny", "small", "full"}:
        raise ValueError(f"Unknown preset {name!r}; choose tiny, small or full")
    source = files("optivoyage.config").joinpath("presets", f"{name}.yaml")
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    data.setdefault("dynamics", {}).setdefault(
        "domestic_flight_monthly_multipliers", DGCA_FLIGHT_MONTHLY_MULTIPLIERS
    )
    return SimulationConfig.model_validate(data)


def dataset_config(config: SimulationConfig) -> dict[str, object]:
    """Serialize dataset settings while keeping the legacy representation for defaults."""
    data = config.model_dump(mode="json")
    if config.dynamics.hotel_lead_profile == "gamma":
        del data["dynamics"]["hotel_lead_profile"]
    if config.dynamics.hotel_offer_leads is None:
        del data["dynamics"]["hotel_offer_leads"]
    return data


def config_hash(config: SimulationConfig) -> str:
    """Return the 12-character SHA-256 prefix of the canonical simulation configuration."""
    data = dataset_config(config)
    if config.dynamics.domestic_flight_monthly_multipliers == NEUTRAL_FLIGHT_MONTHLY_MULTIPLIERS:
        # Preserve dataset and import fingerprints written before the neutral field existed.
        dynamics = data["dynamics"]
        assert isinstance(dynamics, dict)
        del dynamics["domestic_flight_monthly_multipliers"]
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
