"""Configuration loader for Ariadne's frozen parameter table."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def find_project_root(start: Path | None = None) -> Path:
    """Locate the Ariadne repository root containing config/parameters.yaml."""
    origin = (start or Path(__file__).resolve()).resolve()
    candidates = [origin, *origin.parents]
    for candidate in candidates:
        if (candidate / "config" / "parameters.yaml").is_file():
            return candidate
    raise FileNotFoundError(
        f"Could not locate Ariadne project root containing config/parameters.yaml from {origin}"
    )


def load_config(config_path: Path | str | None = None) -> dict[str, Any]:
    """Load and validate the frozen Ariadne YAML parameter configuration."""
    if config_path is None:
        path = find_project_root() / "config" / "parameters.yaml"
    else:
        path = Path(config_path)

    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)

    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping at root of {path}, got {type(data).__name__}")

    required_sections = (
        "meta",
        "network_rules",
        "speeds_kmh",
        "linehaul_cost_usd_per_tkm",
        "transfers",
        "capacity",
        "congestion_bpr",
        "business",
        "simulation",
    )
    missing = [key for key in required_sections if key not in data]
    if missing:
        raise ValueError(f"Missing required config sections in {path}: {missing}")

    return data
