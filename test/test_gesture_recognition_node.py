"""Hardware-free tests for the recognition-only ROS adapter."""
import hashlib
import os
from pathlib import Path
import subprocess

from tb4_voice_control.gesture_protocol import decode_event, GestureLabel
from tb4_voice_control.gesture_recognition_node import (
    _default_config_path, _filter_from_config, _resolve_model_paths, GestureRecognitionNode)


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


def test_configured_palm_filter_is_used_by_recognition_node():
    """The shipped setting allows a 0.60 palm after the configured hold."""
    import yaml
    root = Path(__file__).resolve().parents[1]
    config = yaml.safe_load((root / 'config' / 'gesture.yaml').read_text())
    filter_ = _filter_from_config(config)
    recognizer = FakeRecognizer((GestureLabel.OPEN_PALM, 0.60))
    node = GestureRecognitionNode(camera=FakeCamera(), recognizer=recognizer,
                                  filter_=filter_, clock=iter([1.0, 1.31]).__next__)
    node.process_frame()
    assert not node.publisher.messages
    node.process_frame()
    assert decode_event(node.publisher.messages[-1].data).label is GestureLabel.OPEN_PALM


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


def test_preview_observes_raw_score_and_filtered_output_without_changing_events():
    """Preview receives raw and filtered labels while ROS events stay unchanged."""
    camera, recognizer = FakeCamera(), FakeRecognizer((GestureLabel.OPEN_PALM, 0.8))
    recognizer.raw_label = 'Open_Palm'
    previews = []
    node = GestureRecognitionNode(
        camera=camera, recognizer=recognizer, clock=lambda: 10.0,
        filter_=ImmediateFilter(),
        preview=lambda *args: previews.append(args))
    assert node.process_frame()
    assert previews == [('frame', 'Open_Palm', 0.8, GestureLabel.OPEN_PALM)]
    assert decode_event(node.publisher.messages[-1].data).label is GestureLabel.OPEN_PALM


def test_preview_shows_unknown_raw_label_without_inventing_gesture():
    """Unsupported raw labels remain UNKNOWN in the diagnostic view and event."""
    recognizer = FakeRecognizer((GestureLabel.UNKNOWN, 0.91))
    recognizer.raw_label = 'Pointing_Up'
    previews = []
    node = GestureRecognitionNode(
        camera=FakeCamera(), recognizer=recognizer, clock=lambda: 10.0,
        preview=lambda *args: previews.append(args))
    assert node.process_frame()
    assert previews == [('frame', 'Pointing_Up', 0.91, None)]
    assert decode_event(node.publisher.messages[-1].data).label is GestureLabel.UNKNOWN


def test_preview_failure_does_not_stop_recognition():
    """A broken diagnostic callback cannot suppress the gesture event."""
    def fail(*args):
        raise RuntimeError('display failure')

    node = GestureRecognitionNode(camera=FakeCamera(), recognizer=FakeRecognizer(),
                                  clock=lambda: 10.0, filter_=ImmediateFilter(), preview=fail)
    assert node.process_frame()
    assert decode_event(node.publisher.messages[-1].data).label is GestureLabel.THUMB_UP
    assert node.preview is None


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


def test_default_config_uses_ament_package_share(monkeypatch, tmp_path):
    share = tmp_path / 'installed share'
    config_dir = share / 'config'
    config_dir.mkdir(parents=True)
    config = config_dir / 'gesture.yaml'
    config.touch()
    import ament_index_python.packages
    monkeypatch.setattr(
        ament_index_python.packages, 'get_package_share_directory',
        lambda package: str(share))
    assert _default_config_path() == config


def test_relative_model_assets_resolve_from_explicit_model_root(tmp_path):
    config = tmp_path / 'share' / 'config' / 'gesture.yaml'
    root = tmp_path / 'checkout with spaces'
    paths = _resolve_model_paths(
        config, root, '.gesture-model/recognizer.task',
        '.gesture-model/recognizer.task.sha256')
    assert paths == (
        root / '.gesture-model' / 'recognizer.task',
        root / '.gesture-model' / 'recognizer.task.sha256')


def test_installed_runner_uses_workspace_root_and_passes_installed_config(tmp_path):
    workspace = tmp_path / 'workspace with spaces'
    package_prefix = workspace / 'install' / 'tb4_voice_control'
    scripts = package_prefix / 'share' / 'tb4_voice_control' / 'scripts'
    scripts.mkdir(parents=True)
    package_share = scripts.parent
    (package_share / 'config').mkdir()
    (package_share / 'config' / 'gesture.yaml').touch()
    (workspace / 'install' / 'setup.bash').write_text('')
    ros_setup = tmp_path / 'ros setup.bash'
    ros_setup.write_text('')
    venv = workspace / '.venv-gesture'
    (venv / 'bin').mkdir(parents=True)
    (venv / 'bin' / 'activate').write_text('')
    (venv / 'bin' / 'python').write_text(
        '#!/bin/sh\necho /fake/gesture/site-packages\n')
    (venv / 'bin' / 'python').chmod(0o755)
    model_dir = workspace / '.gesture-model'
    model_dir.mkdir()
    model = model_dir / 'gesture_recognizer.task'
    model.write_bytes(b'fake model')
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    (model_dir / 'gesture_recognizer.task.sha256').write_text(
        f'{digest}  gesture_recognizer.task\n')
    fake_bin = tmp_path / 'bin'
    fake_bin.mkdir()
    ros2 = fake_bin / 'ros2'
    ros2.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    ros2.chmod(0o755)
    runner = scripts / 'run_gesture_recognition.sh'
    runner.write_bytes((Path(__file__).resolve().parents[1] /
                        'scripts' / runner.name).read_bytes())
    (scripts / 'gesture_paths.sh').write_bytes(
        (Path(__file__).resolve().parents[1] /
         'scripts' / 'gesture_paths.sh').read_bytes())
    result = subprocess.run(
        ['bash', str(runner)],
        capture_output=True, text=True,
        env={**os.environ, 'TB4_VOICE_CONTROL_ROOT': '',
             'ROS_SETUP': str(ros_setup), 'PATH': f'{fake_bin}:{os.environ["PATH"]}'})
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        'run', 'tb4_voice_control', 'gesture_recognition', '--config',
        str(package_share / 'config' / 'gesture.yaml'),
        '--ros-args', '-p', f'model_root:={workspace}']
