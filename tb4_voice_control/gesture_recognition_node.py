"""Recognition-only MediaPipe adapter that emits versioned ROS events."""
import argparse
import hashlib
from pathlib import Path
import time

from tb4_voice_control.gesture_filter import GestureFilter
from tb4_voice_control.gesture_protocol import (
    encode_event, GestureEvent, GestureEventGate, GestureLabel)


class StringMessage:
    """Small fallback message type for tests without ROS."""

    def __init__(self, data=''):
        self.data = data


class _MemoryPublisher:
    topic = '/detected_gesture'

    def __init__(self):
        self.messages = []

    def publish(self, message):
        self.messages.append(message)


class GestureRecognitionNode:
    """Turn camera frames into versioned events; this class has no motion API."""

    def __init__(self, camera=None, recognizer=None, publisher=None, clock=time.monotonic,
                 message_type=StringMessage, filter_=None, event_gate=None, preview=None):
        self.camera = camera
        self.recognizer = recognizer
        self.publisher = publisher or _MemoryPublisher()
        self.clock = clock
        self.message_type = message_type
        self.filter = filter_ or GestureFilter()
        self.event_gate = event_gate or GestureEventGate()
        self.preview = preview
        self._last_label = GestureLabel.NO_HAND
        self._sequence = 0
        self._closed = False

    def has_publisher(self, topic):
        """Return whether a publisher exists for the given topic."""
        return topic == getattr(self.publisher, 'topic', None)

    def process_frame(self):
        """Classify one frame, returning false after a source failure."""
        if self._closed:
            return False
        try:
            ok, frame = self.camera.read()
            if not ok or frame is None:
                raise RuntimeError('camera read failed')
            now = self.clock()
            label, confidence = self.recognizer.recognize(frame, int(now * 1000))
            if label in (GestureLabel.NO_HAND, GestureLabel.UNKNOWN):
                self.filter.update(label, confidence, now)
                self._preview(frame, label, confidence, None)
                if label != self._last_label:
                    self._publish(GestureEvent(label, self._next_sequence(), now, True))
                    self._last_label = label
                self.event_gate.observe(label, now)
                return True
            stable = self.filter.update(label, confidence, now)
            self._preview(frame, label, confidence, stable)
            if stable is None:
                return True
            event = self.event_gate.observe(stable, now)
            if event:
                self._publish(GestureEvent(event.label, self._next_sequence(),
                                           event.monotonic_stamp, event.source_healthy))
                self._last_label = stable
            return True
        except Exception:
            self._publish(GestureEvent(GestureLabel.UNKNOWN, self._next_sequence(),
                                       self.clock(), False))
            self.close()
            return False

    def _preview(self, frame, label, confidence, stable):
        if self.preview is not None:
            try:
                self.preview(frame, getattr(self.recognizer, 'raw_label', label.value),
                             confidence, stable)
            except Exception:  # noqa: B902 - diagnostics must not stop recognition
                self.preview = None

    def _next_sequence(self):
        self._sequence += 1
        return self._sequence

    def _publish(self, event):
        self.publisher.publish(self.message_type(data=encode_event(event)))

    def close(self):
        """Release resources. Failure events are published by process_frame first."""
        if self._closed:
            return
        self._closed = True
        try:
            if self.recognizer is not None:
                close = getattr(self.recognizer, 'close', None)
                if close:
                    close()
        finally:
            if self.camera is not None:
                self.camera.release()


class MediaPipeGestureRecognizer:
    """Wrap the official MediaPipe Tasks video recognizer."""

    def __init__(self, model_path):
        import mediapipe as mp
        options = mp.tasks.vision.GestureRecognizerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO, num_hands=1)
        self._recognizer = mp.tasks.vision.GestureRecognizer.create_from_options(options)
        self._mp = mp
        self.raw_label = 'NO_HAND'

    def recognize(self, frame, timestamp_ms):
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB,
                               data=frame[:, :, ::-1].copy())
        result = self._recognizer.recognize_for_video(image, timestamp_ms)
        if not result.gestures:
            self.raw_label = 'NO_HAND'
            return GestureLabel.NO_HAND, 1.0
        category = result.gestures[0][0]
        self.raw_label = category.category_name
        labels = {'Thumb_Up': GestureLabel.THUMB_UP, 'Open_Palm': GestureLabel.OPEN_PALM,
                  'Closed_Fist': GestureLabel.CLOSED_FIST}
        return labels.get(category.category_name, GestureLabel.UNKNOWN), category.score

    def close(self):
        self._recognizer.close()


class GesturePreview:
    """Display diagnostic frames without changing gesture recognition."""

    def __init__(self, cv2_module, open_palm_threshold=0.75, hold_seconds=0.3):
        self.cv2 = cv2_module
        self.open_palm_threshold = open_palm_threshold
        self.hold_seconds = hold_seconds
        self.enabled = True
        self.shown = False
        self.title = 'Gesture diagnostics (q: close preview)'

    def __call__(self, frame, raw, confidence, stable):
        if not self.enabled:
            return
        image = frame.copy()
        label = stable.value if stable is not None else 'WAITING / FILTERED'
        lines = (f'MediaPipe: {raw}  score: {confidence:.2f}',
                 f'Filtered: {label}',
                 f'Open_Palm threshold: {self.open_palm_threshold:.2f}; '
                 f'hold: {self.hold_seconds:.2f}s')
        for index, line in enumerate(lines):
            self.cv2.putText(image, line, (12, 30 + index * 30),
                             self.cv2.FONT_HERSHEY_SIMPLEX, 0.65,
                             (0, 255, 0), 2)
        self.cv2.imshow(self.title, image)
        self.shown = True
        if self.cv2.waitKey(1) & 0xFF == ord('q'):
            self.close()

    def close(self):
        """Close only the diagnostic window, keeping recognition active."""
        if self.enabled:
            self.enabled = False
            if self.shown:
                self.cv2.destroyWindow(self.title)


def _load_config(path):
    import yaml
    return yaml.safe_load(Path(path).read_text(encoding='utf-8'))


def _filter_from_config(config):
    """Build the filter from validated numeric runtime settings."""
    return GestureFilter(hold_seconds=config.get('debounce_seconds', 0.3),
                         open_palm_threshold=config.get('open_palm_threshold', 0.75))


def _default_config_path():
    """Find the installed package config, falling back to a source checkout."""
    try:
        from ament_index_python.packages import get_package_share_directory
        return Path(get_package_share_directory('tb4_voice_control')) / 'config' / 'gesture.yaml'
    except (ImportError, LookupError):
        source_root = Path(__file__).resolve().parents[1]
        if (source_root / 'setup.py').is_file():
            return source_root / 'config' / 'gesture.yaml'
        raise RuntimeError('cannot locate installed tb4_voice_control package share')


def _resolve_model_paths(config_path, model_root=None, model_path=None,
                         model_sha256_file=None):
    """Resolve relative model files against one explicit model root."""
    root = Path(model_root) if model_root else Path(config_path).resolve().parent.parent
    model = Path(model_path or '.gesture-model/gesture_recognizer.task')
    checksum = Path(model_sha256_file or
                    '.gesture-model/gesture_recognizer.task.sha256')
    return (model if model.is_absolute() else root / model,
            checksum if checksum.is_absolute() else root / checksum)


def main(args=None):
    """Run the ROS node using V4L2 and publish only /detected_gesture."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--config', default=str(_default_config_path()))
    parsed, ros_args = parser.parse_known_args(args)
    import cv2
    import rclpy
    from rclpy.node import Node
    from std_msgs.msg import String
    config = _load_config(parsed.config)
    gesture_filter = _filter_from_config(config)
    rclpy.init(args=ros_args)

    class RosGestureNode(Node):

        def __init__(self):
            super().__init__('gesture_recognition')
            self.declare_parameter('camera_index', config['camera_index'])
            self.declare_parameter('show_window', False)
            self.declare_parameter('model_root', str(Path(parsed.config).resolve().parent.parent))
            self.declare_parameter('model_path', config['model_path'])
            self.declare_parameter('model_sha256_file', config['model_sha256_file'])
            publisher = self.create_publisher(String, '/detected_gesture', 10)
            camera_index = self.get_parameter('camera_index').value
            model_path, model_hash_file = _resolve_model_paths(
                parsed.config, self.get_parameter('model_root').value,
                self.get_parameter('model_path').value,
                self.get_parameter('model_sha256_file').value)
            camera = recognizer = None
            try:
                expected = model_hash_file.read_text(encoding='ascii').split()[0]
                actual = hashlib.sha256(model_path.read_bytes()).hexdigest()
                if actual != expected:
                    raise RuntimeError('gesture model SHA-256 mismatch')
                camera = cv2.VideoCapture(camera_index, cv2.CAP_V4L2)
                if not camera.isOpened():
                    raise RuntimeError(f'cannot open V4L2 camera {camera_index}')
                recognizer = MediaPipeGestureRecognizer(model_path)
            except Exception:
                publisher.publish(String(data=encode_event(GestureEvent(
                    GestureLabel.UNKNOWN, 1, time.monotonic(), False))))
                if recognizer is not None:
                    recognizer.close()
                if camera is not None:
                    camera.release()
                raise
            self.preview = (GesturePreview(cv2, gesture_filter.open_palm_threshold,
                                           gesture_filter.hold_seconds)
                            if self.get_parameter('show_window').value else None)
            self.adapter = GestureRecognitionNode(camera, recognizer, publisher,
                                                  message_type=String, preview=self.preview,
                                                  filter_=gesture_filter)
            self.timer = self.create_timer(0.03, self._tick)

        def _tick(self):
            if not self.adapter.process_frame():
                self.destroy_node()

        def destroy_node(self):
            if hasattr(self, 'adapter'):
                self.adapter.close()
            if getattr(self, 'preview', None) is not None:
                self.preview.close()
            return super().destroy_node()

    node = None
    try:
        node = RosGestureNode()
        rclpy.spin(node)
    finally:
        if node:
            node.destroy_node()
        rclpy.shutdown()
