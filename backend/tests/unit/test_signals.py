"""Counter arithmetic used by the evidence builder: resets, gaps (no-data, never zero) and diurnal baselines."""

from __future__ import annotations

from ops.domain.signals import deltas, first_sustained_rise, increase


def test_reset_uses_the_new_value_as_the_delta():
    assert deltas([10, 20, 5, 9]) == [None, 10, 5, 4]


def test_gap_is_none_not_zero_and_is_counted():
    inc = increase([0, 10, None, None, 40, 50], 0, 5)
    assert inc.gaps == 2 and inc.value == 20  # deltas across the gap are unknown, not interpolated


def test_increase_counts_resets():
    inc = increase([100, 110, 3, 8], 0, 3)
    assert inc.value == 18 and inc.resets == 1


def test_sustained_rise_ignores_a_single_blip():
    d = [0] * 30 + [1] + [0] * 10 + [50] * 10
    assert first_sustained_rise(d, 0, len(d), baseline=[0] * len(d), ratio=3.0, floor=3) == 41


def test_rise_must_beat_the_baseline_ratio():
    d = [10] * 20
    assert first_sustained_rise(d, 0, 20, baseline=[10] * 20, ratio=3.0, floor=3) is None
