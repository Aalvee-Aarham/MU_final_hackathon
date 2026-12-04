"""Load config/*.yaml (plan.md D24). Validation happens here, at the boundary."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ops.domain.slo import ExclusionRule, Tier

from .paths import CONFIG_DIR


def load(name: str, config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    with open(config_dir / f"{name}.yaml", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise TypeError(f"config/{name}.yaml must be a mapping")
    return data


def exclusion_rules(slo_cfg: dict[str, Any]) -> list[ExclusionRule]:
    return [ExclusionRule.from_config(d) for d in slo_cfg.get("exclusions", [])]


def ladder(slo_cfg: dict[str, Any]) -> list[Tier]:
    tiers = [Tier.from_config(d) for d in slo_cfg["burn_rate_ladder"]]
    if len(tiers) != 4:
        raise ValueError("burn_rate_ladder must define the four statement tiers")
    return tiers
