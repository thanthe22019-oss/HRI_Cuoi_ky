"""Pure temporal confidence filter for recognized hand gesture labels."""
import math

from tb4_voice_control.gesture_protocol import GestureLabel


class GestureFilter:
    """Require confidence and a stable label for the configured hold interval."""

    THUMB_THRESHOLD = 0.55
    GENERAL_THRESHOLD = 0.75
    STOP_THRESHOLD = 0.60
    HOLD_SECONDS = 0.3

    def __init__(self, hold_seconds=HOLD_SECONDS):
        if (isinstance(hold_seconds, bool) or
                not isinstance(hold_seconds, (int, float)) or
                not math.isfinite(hold_seconds) or hold_seconds <= 0):
            raise ValueError('hold_seconds must be finite and positive')
        self.hold_seconds = float(hold_seconds)
        self._candidate = None
        self._since = None
        self._last_time = None

    @classmethod
    def threshold_for(cls, label):
        if label is GestureLabel.THUMB_UP:
            return cls.THUMB_THRESHOLD
        if label is GestureLabel.CLOSED_FIST:
            return cls.STOP_THRESHOLD
        return cls.GENERAL_THRESHOLD

    def update(self, label, confidence, now, source_healthy=True):
        """Return a label once it has met its confidence threshold for 0.3s."""
        if not isinstance(label, GestureLabel):
            raise ValueError('label must be a GestureLabel')
        if (isinstance(confidence, bool) or
                not isinstance(confidence, (int, float)) or
                not math.isfinite(confidence) or not 0 <= confidence <= 1):
            raise ValueError('confidence must be finite and between zero and one')
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ValueError('now must be finite')
        if not isinstance(source_healthy, bool):
            raise ValueError('source_healthy must be boolean')
        now = float(now)
        if self._last_time is not None and now < self._last_time:
            self._candidate = self._since = None
        self._last_time = now
        if (label in (GestureLabel.NO_HAND, GestureLabel.UNKNOWN) or
                not source_healthy or confidence < self.threshold_for(label)):
            self._candidate = self._since = None
            return None
        if label != self._candidate:
            self._candidate, self._since = label, now
        if now - self._since >= self.hold_seconds:
            return label
        return None
