"""Tests for the versioned gesture event contract and edge latch."""
import json

import pytest

from tb4_voice_control.gesture_protocol import (
    decode_event, encode_event, GestureEvent, GestureEventGate, GestureLabel)


def test_held_thumb_emits_once_until_release():
    gate = GestureEventGate(freshness_timeout=0.75)
    assert gate.observe(GestureLabel.THUMB_UP, 1.0).sequence == 1
    assert gate.observe(GestureLabel.THUMB_UP, 1.1) is None
    gate.observe(GestureLabel.NO_HAND, 1.2)
    assert gate.observe(GestureLabel.THUMB_UP, 1.3).sequence == 2


def test_event_round_trips_version_one_json():
    event = GestureEvent(GestureLabel.THUMB_UP, 4, 12.5, True)
    assert decode_event(encode_event(event)) == event
    assert json.loads(encode_event(event))['version'] == 1


@pytest.mark.parametrize('payload', [
    '{', '[]', '{"version": 2}',
    '{"version":1,"label":"THUMB_UP","sequence":0,'
    '"monotonic_stamp":1,"source_healthy":true}',
])
def test_malformed_or_unsupported_events_are_rejected(payload):
    with pytest.raises(ValueError):
        decode_event(payload)


def test_unhealthy_event_is_never_confirmation():
    event = GestureEvent(GestureLabel.THUMB_UP, 1, 1.0, False)
    decoded = decode_event(encode_event(event))
    gate = GestureEventGate()
    assert decoded.source_healthy is False
    assert gate.observe_event(decoded, now=1.0) is None


def test_stale_event_is_never_confirmation():
    event = GestureEvent(GestureLabel.THUMB_UP, 1, 1.0, True)
    gate = GestureEventGate(freshness_timeout=0.75)
    assert gate.observe_event(event, now=2.0) is None


def test_consumer_suppresses_repeated_same_label_edges_until_release():
    gate = GestureEventGate()
    first = GestureEvent(GestureLabel.THUMB_UP, 1, 1.0, True)
    repeated = GestureEvent(GestureLabel.THUMB_UP, 2, 1.1, True)
    release = GestureEvent(GestureLabel.NO_HAND, 3, 1.2, True)
    next_thumb = GestureEvent(GestureLabel.THUMB_UP, 4, 1.3, True)
    assert gate.observe_event(first, 1.0) == first
    assert gate.observe_event(repeated, 1.1) is None
    assert gate.observe_event(release, 1.2) is None
    assert gate.observe_event(next_thumb, 1.3) == next_thumb


def test_bool_schema_version_is_rejected():
    with pytest.raises(ValueError):
        decode_event('{"version":true,"label":"THUMB_UP",'
                     '"sequence":1,"monotonic_stamp":1,"source_healthy":true}')


def test_consumer_rejects_duplicate_sequence_and_future_timestamp():
    gate = GestureEventGate()
    assert gate.observe_event(GestureEvent(GestureLabel.THUMB_UP, 2, 1.0, True), 1.0)
    assert gate.observe_event(GestureEvent(GestureLabel.NO_HAND, 2, 1.1, True), 1.1) is None
    assert gate.observe_event(GestureEvent(GestureLabel.NO_HAND, 3, 1.3, True), 1.2) is None


def test_producer_rejects_backwards_timestamp():
    gate = GestureEventGate()
    first = gate.observe(GestureLabel.THUMB_UP, 2.0)
    assert first.monotonic_stamp == 2.0
    with pytest.raises(ValueError, match='monotonic'):
        gate.observe(GestureLabel.NO_HAND, 1.9)
