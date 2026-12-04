"""Pure temporal confidence filter for recognized hand gesture labels."""
import math

from tb4_voice_control.gesture_protocol import GestureLabel


class GestureFilter:
    """Return every frame's label after confidence and stable hold are met."""

    THUMB_THRESHOLD = 0.55
    GENERAL_THRESHOLD = 0.75
    STOP_THRESHOLD = 0.60
    HOLD_SECONDS = 0.3

    def __init__(self, hold_seconds=HOLD_SECONDS, open_palm_threshold=GENERAL_THRESHOLD):
        if (isinstance(hold_seconds, bool) or
                not isinstance(hold_seconds, (int, float)) or
                not math.isfinite(hold_seconds) or hold_seconds <= 0):
            raise ValueError('hold_seconds must be finite and positive')
        self.hold_seconds = float(hold_seconds)
        if (isinstance(open_palm_threshold, bool) or
                not isinstance(open_palm_threshold, (int, float)) or
                not math.isfinite(open_palm_threshold) or
                not 0 <= open_palm_threshold <= 1):
            raise ValueError('open_palm_threshold must be finite and between 0 and 1')
        self.open_palm_threshold = float(open_palm_threshold)
        self._candidate = None
        self._since = None
        self._last_time = None

    def threshold_for(self, label):
        if label is GestureLabel.OPEN_PALM:
            return self.open_palm_threshold
        if label is GestureLabel.THUMB_UP:
            return self.THUMB_THRESHOLD
        if label is GestureLabel.CLOSED_FIST:
            return self.STOP_THRESHOLD
        return self.GENERAL_THRESHOLD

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
