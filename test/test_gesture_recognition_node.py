"""Hardware-free tests for the recognition-only ROS adapter."""
import os
from pathlib import Path
import subprocess

from tb4_voice_control.gesture_protocol import decode_event, GestureLabel
from tb4_voice_control.gesture_recognition_node import GestureRecognitionNode


class FakeCamera:

    def __init__(self, frame='frame'):
        self.frame = frame
        self.released = False

    def read(self):
        return (self.frame is not None, self.frame)

    def release(self):
        self.released = True


class FakeRecognizer:

    def __init__(self, result=None, error=None):
        self.result = result or (GestureLabel.THUMB_UP, 0.9)
        self.error = error
        self.closed = False

    def recognize(self, frame, timestamp_ms):
        if self.error:
            raise self.error
        return self.result

    def close(self):
        self.closed = True


class ImmediateFilter:

    def update(self, label, confidence, now):
        return label


def test_recognizer_publishes_only_versioned_gesture_events():
    camera, recognizer = FakeCamera(), FakeRecognizer()
    node = GestureRecognitionNode(camera=camera, recognizer=recognizer,
                                  clock=lambda: 10.0, filter_=ImmediateFilter())
    node.process_frame()
    event = decode_event(node.publisher.messages[-1].data)
    assert event.label is GestureLabel.THUMB_UP
    assert event.source_healthy is True
    assert not node.has_publisher('/cmd_vel')
    assert node.publisher.topic == '/detected_gesture'


def test_failure_publishes_unhealthy_event_before_resource_cleanup():
    order = []

    class OrderedCamera(FakeCamera):

        def release(self):
            order.append('camera-release')
            super().release()

    class OrderedRecognizer(FakeRecognizer):

        def close(self):
            order.append('recognizer-close')
            super().close()

    class OrderedPublisher:
        topic = '/detected_gesture'
        messages = []

        def publish(self, message):
            order.append('publish')
            self.messages.append(message)

    camera, recognizer = OrderedCamera(frame=None), OrderedRecognizer()
    node = GestureRecognitionNode(camera=camera, recognizer=recognizer,
                                  publisher=OrderedPublisher(), clock=lambda: 11.0,
                                  filter_=ImmediateFilter())
    assert node.process_frame() is False
    event = decode_event(node.publisher.messages[-1].data)
    assert event.source_healthy is False
    assert order == ['publish', 'recognizer-close', 'camera-release']


def test_held_gesture_publishes_once_until_release():
    recognizer = FakeRecognizer()
    node = GestureRecognitionNode(camera=FakeCamera(), recognizer=recognizer,
                                  clock=iter([1.0, 1.1, 1.2, 1.3]).__next__,
                                  filter_=ImmediateFilter())
    node.process_frame()
    node.process_frame()
    recognizer.result = (GestureLabel.NO_HAND, 0.0)
    node.process_frame()
    recognizer.result = (GestureLabel.THUMB_UP, 0.9)
    node.process_frame()
    events = [decode_event(msg.data) for msg in node.publisher.messages]
    assert [event.label for event in events] == [
        GestureLabel.THUMB_UP, GestureLabel.NO_HAND, GestureLabel.THUMB_UP]
    assert [event.sequence for event in events] == [1, 2, 3]


def test_no_hand_release_reaches_consumer_with_default_filter():
    recognizer = FakeRecognizer()
    node = GestureRecognitionNode(
        camera=FakeCamera(), recognizer=recognizer,
        clock=iter([1.0, 1.31, 1.4]).__next__)
    node.process_frame()
    node.process_frame()
    recognizer.result = (GestureLabel.NO_HAND, 0.0)
    node.process_frame()
    events = [decode_event(msg.data) for msg in node.publisher.messages]
    assert [event.label for event in events] == [
        GestureLabel.THUMB_UP, GestureLabel.NO_HAND]


def test_recognizer_exception_publishes_unhealthy_then_cleans_up():
    camera, recognizer = FakeCamera(), FakeRecognizer(error=RuntimeError('model failed'))
    node = GestureRecognitionNode(camera=camera, recognizer=recognizer,
                                  clock=lambda: 12.0, filter_=ImmediateFilter())
    assert node.process_frame() is False
    assert decode_event(node.publisher.messages[-1].data).source_healthy is False
    assert camera.released and recognizer.closed


def test_runner_checks_ros_prerequisites_before_launching():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ['bash', str(root / 'scripts' / 'run_gesture_recognition.sh')],
        capture_output=True, text=True,
        env={**os.environ, 'ROS_SETUP': str(root / 'missing-ros-setup')})
    assert result.returncode == 1
    assert 'Gesture prerequisite not found:' in result.stderr
    assert 'missing-ros-setup' in result.stderr
