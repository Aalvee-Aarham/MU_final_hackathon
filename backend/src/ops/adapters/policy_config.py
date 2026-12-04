"""Load and validate config/policy.yaml into the domain Policy (D24). Invalid policy fails startup, never silently."""

from __future__ import annotations

from pathlib import Path

import yaml

from ops.domain.policy import Policy

from .paths import CONFIG_DIR


def load(config_dir: Path = CONFIG_DIR) -> Policy:
    with open(config_dir / "policy.yaml", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise TypeError("config/policy.yaml must be a mapping")
    return Policy.from_mapping(data)
