"""Versioned, transport-neutral gesture events for the delivery controller."""
from dataclasses import dataclass
from enum import Enum
import json
import math


class GestureLabel(str, Enum):
    """Labels shared by gesture recognition and controller consumers."""

    NO_HAND = 'NO_HAND'
    UNKNOWN = 'UNKNOWN'
    THUMB_UP = 'THUMB_UP'
    OPEN_PALM = 'OPEN_PALM'
    CLOSED_FIST = 'CLOSED_FIST'


@dataclass(frozen=True)
class GestureEvent:
    """A single recognized gesture edge with a monotonic source timestamp."""

    label: GestureLabel
    sequence: int
    monotonic_stamp: float
    source_healthy: bool


_EVENT_VERSION = 1


def encode_event(event: GestureEvent) -> str:
    """Encode one validated event as compact version-one JSON."""
    _validate_event(event)
    return json.dumps({
        'version': _EVENT_VERSION,
        'label': event.label.value,
        'sequence': event.sequence,
        'monotonic_stamp': event.monotonic_stamp,
        'source_healthy': event.source_healthy,
    }, allow_nan=False, separators=(',', ':'))


def decode_event(payload: str) -> GestureEvent:
    """Decode a version-one event, rejecting malformed or unsafe fields."""
    try:
        data = json.loads(payload)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError('invalid gesture event JSON') from exc
    version = data.get('version') if isinstance(data, dict) else None
    if (not isinstance(data, dict) or isinstance(version, bool) or
            not isinstance(version, int) or version != _EVENT_VERSION):
        raise ValueError('unsupported gesture event version')
    try:
        event = GestureEvent(
            label=GestureLabel(data['label']), sequence=data['sequence'],
            monotonic_stamp=data['monotonic_stamp'],
            source_healthy=data['source_healthy'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('invalid gesture event fields') from exc
    _validate_event(event)
    return event


def _validate_event(event: GestureEvent) -> None:
    if not isinstance(event, GestureEvent) or not isinstance(event.label, GestureLabel):
        raise ValueError('invalid gesture event label')
    if (isinstance(event.sequence, bool) or not isinstance(event.sequence, int) or
            event.sequence <= 0):
        raise ValueError('gesture sequence must be a positive integer')
    if (isinstance(event.monotonic_stamp, bool) or
            not isinstance(event.monotonic_stamp, (int, float)) or
            not math.isfinite(event.monotonic_stamp)):
        raise ValueError('gesture timestamp must be finite')
    if not isinstance(event.source_healthy, bool):
        raise ValueError('source_healthy must be boolean')


class GestureEventGate:
    """Convert recognized label levels into one event per held gesture edge."""

    def __init__(self, freshness_timeout=0.75):
        if (isinstance(freshness_timeout, bool) or
                not isinstance(freshness_timeout, (int, float)) or
                not math.isfinite(freshness_timeout) or freshness_timeout <= 0):
            raise ValueError('freshness_timeout must be finite and positive')
        self.freshness_timeout = float(freshness_timeout)
        self._last_label = GestureLabel.NO_HAND
        self._sequence = 0
        self._last_stamp = None

    def observe(self, label, now):
        """Return an event on a new actionable label edge, else None."""
        if not isinstance(label, GestureLabel):
            raise ValueError('label must be a GestureLabel')
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ValueError('now must be finite')
        if self._last_stamp is not None and now < self._last_stamp:
            raise ValueError('now must be monotonic')
        self._last_stamp = float(now)
        if label in (GestureLabel.NO_HAND, GestureLabel.UNKNOWN):
            self._last_label = label
            return None
        if label == self._last_label:
            return None
        self._last_label = label
        self._sequence += 1
        return GestureEvent(label, self._sequence, float(now), True)

    def observe_event(self, event, now):
        """Admit one fresh edge per label; healthy release labels re-arm the gate."""
        try:
            _validate_event(event)
        except ValueError:
            return None
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            return None
        age = float(now) - float(event.monotonic_stamp)
        if not event.source_healthy or age < 0 or age > self.freshness_timeout:
            return None
        if (event.sequence <= self._sequence or
                (self._last_stamp is not None and
                 event.monotonic_stamp < self._last_stamp)):
            return None
        self._sequence = event.sequence
        self._last_stamp = float(event.monotonic_stamp)
        if event.label in (GestureLabel.NO_HAND, GestureLabel.UNKNOWN):
            self._last_label = event.label
            return None
        if event.label == self._last_label:
            return None
        self._last_label = event.label
        return event
