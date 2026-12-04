"""Tests for temporal confidence filtering of gesture labels."""
import pytest

from tb4_voice_control.gesture_filter import GestureFilter
from tb4_voice_control.gesture_protocol import GestureEventGate, GestureLabel


def test_label_must_hold_for_three_tenths_before_acceptance():
    filter_ = GestureFilter()
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 1.0) is None
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 1.29) is None
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 1.3) is GestureLabel.THUMB_UP


def test_thumb_uses_lower_threshold_than_general_labels():
    thumb, open_palm = GestureFilter(), GestureFilter()
    assert thumb.update(GestureLabel.THUMB_UP, 0.56, 0.0) is None
    assert thumb.update(GestureLabel.THUMB_UP, 0.56, 0.3) is GestureLabel.THUMB_UP
    assert open_palm.update(GestureLabel.OPEN_PALM, 0.74, 0.0) is None
    assert open_palm.update(GestureLabel.OPEN_PALM, 0.74, 0.3) is None


def test_stop_label_uses_stop_threshold():
    filter_ = GestureFilter()
    assert filter_.update(GestureLabel.CLOSED_FIST, 0.61, 0.0) is None
    assert filter_.update(GestureLabel.CLOSED_FIST, 0.61, 0.3) is GestureLabel.CLOSED_FIST


def test_low_confidence_or_unhealthy_frame_resets_hold():
    filter_ = GestureFilter()
    filter_.update(GestureLabel.THUMB_UP, 0.8, 1.0)
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 1.2, source_healthy=False) is None
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 1.3) is None
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 1.6) is GestureLabel.THUMB_UP


def test_invalid_time_and_confidence_are_rejected():
    filter_ = GestureFilter()
    with pytest.raises(ValueError):
        filter_.update(GestureLabel.THUMB_UP, float('nan'), 0.0)
    with pytest.raises(ValueError):
        filter_.update(GestureLabel.THUMB_UP, 0.8, float('inf'))


def test_confidence_threshold_boundaries_are_inclusive():
    cases = [
        (GestureLabel.THUMB_UP, 0.55),
        (GestureLabel.OPEN_PALM, 0.75),
        (GestureLabel.CLOSED_FIST, 0.60),
    ]
    for label, threshold in cases:
        filter_ = GestureFilter()
        assert filter_.update(label, threshold, 0.0) is None
        assert filter_.update(label, threshold, 0.3) is label


def test_values_just_below_each_threshold_do_not_pass_hold():
    cases = [
        (GestureLabel.THUMB_UP, 0.55),
        (GestureLabel.OPEN_PALM, 0.75),
        (GestureLabel.CLOSED_FIST, 0.60),
    ]
    for label, threshold in cases:
        filter_ = GestureFilter()
        assert filter_.update(label, threshold - 0.001, 0.0) is None
        assert filter_.update(label, threshold - 0.001, 0.3) is None


def test_filter_repeats_stable_label_and_gate_provides_one_shot_protection():
    filter_ = GestureFilter()
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 0.0) is None
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 0.3) is GestureLabel.THUMB_UP
    assert filter_.update(GestureLabel.THUMB_UP, 0.8, 0.4) is GestureLabel.THUMB_UP

    gate = GestureEventGate()
    first = gate.observe(GestureLabel.THUMB_UP, 0.3)
    assert first is not None
    assert gate.observe(GestureLabel.THUMB_UP, 0.4) is None


def test_configured_open_palm_threshold_preserves_hold_and_other_labels():
    """A lower palm threshold does not alter hold time or fist thresholds."""
    palm = GestureFilter(open_palm_threshold=0.55)
    assert palm.update(GestureLabel.OPEN_PALM, 0.60, 0.0) is None
    assert palm.update(GestureLabel.OPEN_PALM, 0.60, 0.29) is None
    assert palm.update(GestureLabel.OPEN_PALM, 0.60, 0.31) is GestureLabel.OPEN_PALM
    below = GestureFilter(open_palm_threshold=0.55)
    assert below.update(GestureLabel.OPEN_PALM, 0.54, 0.0) is None
    assert below.update(GestureLabel.OPEN_PALM, 0.54, 0.31) is None
    fist = GestureFilter(open_palm_threshold=0.55)
    assert fist.update(GestureLabel.CLOSED_FIST, 0.59, 0.0) is None
    assert fist.update(GestureLabel.CLOSED_FIST, 0.59, 0.31) is None


@pytest.mark.parametrize('threshold', [-0.1, 1.1, float('nan'), True, '0.55'])
def test_invalid_open_palm_threshold_is_rejected(threshold):
    """Invalid or ambiguous confidence settings cannot start the recognizer."""
    with pytest.raises(ValueError):
        GestureFilter(open_palm_threshold=threshold)
