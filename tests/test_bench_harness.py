"""The benchmark's wait-for-a-quiet-machine logic, driven by a fake clock and fake CPU readings."""

from __future__ import annotations

import sys
from itertools import chain, cycle, islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from harness import wait_for_quiet  # noqa: E402


class FakeMachine:
    """Each sample takes one second and returns the next scripted CPU-busy reading."""

    def __init__(self, readings):
        # After the scripted readings run out, keep repeating the last one.
        self._readings = chain(readings, cycle([readings[-1]]))
        self.now = 0.0
        self.messages: list[str] = []

    def sample(self) -> float:
        self.now += 1.0
        return next(self._readings)

    def clock(self) -> float:
        return self.now


def run(readings, **kwargs):
    machine = FakeMachine(readings)
    result = wait_for_quiet(
        sample=machine.sample, clock=machine.clock, say=machine.messages.append, **kwargs
    )
    return result, machine


def test_a_machine_that_is_quiet_long_enough_is_reported_quiet():
    result, machine = run([10] * 20, max_busy_percent=25, sustain_seconds=5, timeout_seconds=100)
    assert result is True
    assert 5 <= machine.now <= 8  # about the sustain time, not the whole timeout


def test_a_busy_machine_times_out():
    result, machine = run([90] * 100, max_busy_percent=25, sustain_seconds=5, timeout_seconds=20)
    assert result is False
    assert machine.now >= 20


def test_a_spike_restarts_the_quiet_window():
    # quiet for 4 s, a spike, then quiet again: the 5 s window only counts from after the spike
    readings = [10, 10, 10, 10, 95, *islice(cycle([10]), 30)]
    result, machine = run(readings, max_busy_percent=25, sustain_seconds=5, timeout_seconds=100)
    assert result is True
    assert machine.now >= 5 + 5  # five seconds before the spike plus a full window after it


def test_exactly_at_the_threshold_counts_as_quiet():
    result, _ = run([25] * 20, max_busy_percent=25, sustain_seconds=3, timeout_seconds=50)
    assert result is True


def test_just_over_the_threshold_does_not():
    result, _ = run([25.1] * 60, max_busy_percent=25, sustain_seconds=3, timeout_seconds=30)
    assert result is False


def test_it_reports_progress_while_waiting():
    _, machine = run([90] * 100, max_busy_percent=25, sustain_seconds=5, timeout_seconds=70)
    assert len(machine.messages) >= 2
    assert "waiting for a quiet machine" in machine.messages[0]
