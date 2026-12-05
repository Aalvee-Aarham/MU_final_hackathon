"""Load config/*.yaml (plan.md D24). Validation happens here, at the boundary."""

from __future__ import annotations

import copy
import functools
from pathlib import Path
from typing import Any

import yaml

from ops.domain.slo import ExclusionRule, Tier

from .paths import CONFIG_DIR


@functools.lru_cache(maxsize=64)
def _parsed(path: str, mtime_ns: int) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise TypeError(f"{Path(path).name} must be a mapping")
    return data


def load(name: str, config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    """Parsed config/<name>.yaml. Cached by (path, mtime) so an edit is re-read at once; a deep copy is returned so a
    caller mutating it cannot change what the next caller gets. Files only: decision state is never cached here."""
    path = config_dir / f"{name}.yaml"
    return copy.deepcopy(_parsed(str(path), path.stat().st_mtime_ns))


def exclusion_rules(slo_cfg: dict[str, Any]) -> list[ExclusionRule]:
    return [ExclusionRule.from_config(d) for d in slo_cfg.get("exclusions", [])]


def ladder(slo_cfg: dict[str, Any]) -> list[Tier]:
    tiers = [Tier.from_config(d) for d in slo_cfg["burn_rate_ladder"]]
    if len(tiers) != 4:
        raise ValueError("burn_rate_ladder must define the four statement tiers")
    return tiers
