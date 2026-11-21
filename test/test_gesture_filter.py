"""Tests for temporal confidence filtering of gesture labels."""
import pytest

from tb4_voice_control.gesture_filter import GestureFilter
from tb4_voice_control.gesture_protocol import GestureLabel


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
