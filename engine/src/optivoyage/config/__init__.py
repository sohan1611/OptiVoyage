"""Packaged simulation presets and stable configuration fingerprints."""

import hashlib
import json
from importlib.resources import files

import yaml

from optivoyage.config.models import DynamicsConfig, SimulationConfig

__all__ = ["DynamicsConfig", "SimulationConfig", "config_hash", "load_preset"]


def load_preset(name: str) -> SimulationConfig:
    """Load a packaged tiny, small or full YAML preset without wall-clock defaults."""
    if name not in {"tiny", "small", "full"}:
        raise ValueError(f"Unknown preset {name!r}; choose tiny, small or full")
    source = files("optivoyage.config").joinpath("presets", f"{name}.yaml")
    return SimulationConfig.model_validate(yaml.safe_load(source.read_text(encoding="utf-8")))


def config_hash(config: SimulationConfig) -> str:
    """Return 12 hex SHA-256 characters of canonical JSON containing every config field."""
    payload = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
