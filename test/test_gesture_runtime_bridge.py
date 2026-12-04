"""Tests for the ROS/Qt gesture subscription bridge and event filtering."""

from types import SimpleNamespace

from PyQt5.QtCore import QThread
import pytest

from tb4_voice_control.delivery import DeliveryState
from tb4_voice_control.delivery_coordinator import (
    GestureEvent as CoordinatorGestureEvent)
from tb4_voice_control.gesture_protocol import (
    encode_event, GestureEvent as ProtocolGestureEvent, GestureLabel)
from tb4_voice_control.qt_workers import (
    GESTURE_TOPIC, GestureRuntimeBridge, NavigationWorker)

from test_runtime_controller import Backend, delivery_runtime, wait_until


class SpyController:
    """Capture forwarded gesture events and camera health transitions."""

    def __init__(self):
        """Initialize empty call logs."""
        self.gestures = []
        self.camera_health = []
        self.delivery_config = SimpleNamespace(gesture_timeout_seconds=0.75)

    def on_gesture(self, event):
        """Record one accepted gesture event."""
        self.gestures.append(event)

    def on_camera_health(self, healthy):
        """Record one camera health notification."""
        self.camera_health.append(healthy)


class FakeRosNode:
    """Capture ROS subscription registration, spin threads, and cleanup."""

    def __init__(self):
        """Initialize subscription and spin thread tracking."""
        self.subscriptions = []
        self.destroyed = []
        self.subscription_threads = []
        self.spin_threads = []

    def create_subscription(self, message_type, topic, callback, qos):
        """Record subscription parameters, thread affinity, and return a handle."""
        self.subscription_threads.append(QThread.currentThread())
        handle = SimpleNamespace(
            message_type=message_type, topic=topic,
            callback=callback, qos=qos)
        self.subscriptions.append(handle)
        return handle

    def destroy_subscription(self, subscription):
        """Record subscription teardown."""
        self.destroyed.append(subscription)

    def spin_once(self, timeout_sec=0.0):
        """Record the thread executing periodic ROS spin work."""
        self.spin_threads.append(QThread.currentThread())


def _message(event: ProtocolGestureEvent):
    return SimpleNamespace(data=encode_event(event))


def test_bridge_uses_its_own_executor_and_releases_it(monkeypatch):
    """Gesture polling never shares rclpy's global Nav2 executor."""
    import rclpy
    import rclpy.executors

    calls = []

    class Executor:

        def add_node(self, node):
            calls.append(('add', node))

        def spin_once(self, timeout_sec):
            calls.append(('spin', timeout_sec))

        def remove_node(self, node):
            calls.append(('remove', node))

        def shutdown(self):
            calls.append(('shutdown',))

    class Node:

        def create_subscription(self, *args):
            return object()

        def destroy_subscription(self, subscription):
            calls.append(('destroy',))

    monkeypatch.setattr(rclpy.executors, 'SingleThreadedExecutor', Executor)
    monkeypatch.setattr(rclpy, 'ok', lambda: True)
    monkeypatch.setattr(rclpy, 'spin_once', lambda *args, **kwargs: calls.append(('global',)))
    node = Node()
    bridge = GestureRuntimeBridge(SpyController(), node=node, message_type=str)
    bridge.spin_once()
    bridge.close()
    assert calls == [('add', node), ('spin', 0.0), ('destroy',),
                     ('remove', node), ('shutdown',)]


@pytest.mark.parametrize('payload', [
    '',
    '{',
    '[]',
    '{"version": 2}',
    '{"version": true, "label": "THUMB_UP", "sequence": 1, '
    '"monotonic_stamp": 1.0, "source_healthy": true}',
    '{"version": 1, "label": "WAVE", "sequence": 1, '
    '"monotonic_stamp": 1.0, "source_healthy": true}',
    '{"version": 1, "label": "THUMB_UP", "sequence": 0, '
    '"monotonic_stamp": 1.0, "source_healthy": true}',
    '{"version": 1, "label": "THUMB_UP", "sequence": 1, '
    '"monotonic_stamp": "bad", "source_healthy": true}',
    '{"version": 1, "label": "THUMB_UP", "sequence": 1, '
    '"monotonic_stamp": 1.0, "source_healthy": "yes"}',
    None,
    123,
])
def test_bridge_rejects_malformed_and_unsupported_payloads(payload):
    """Malformed or invalid payloads must never reach RuntimeController.on_gesture."""
    controller = SpyController()
    bridge = GestureRuntimeBridge(controller, clock=lambda: 1.0)
    assert bridge.receive_message(payload) is False
    assert controller.gestures == []


def test_bridge_rejects_stale_and_future_events():
    """Events outside the freshness window must not reach RuntimeController.on_gesture."""
    controller = SpyController()
    now = 10.0
    bridge = GestureRuntimeBridge(
        controller, freshness_timeout=0.75, clock=lambda: now)
    stale = ProtocolGestureEvent(GestureLabel.THUMB_UP, 1, 9.0, True)
    future = ProtocolGestureEvent(GestureLabel.THUMB_UP, 2, 10.5, True)
    assert bridge.receive_message(_message(stale)) is False
    assert bridge.receive_message(_message(future)) is False
    assert controller.gestures == []


def test_bridge_rejects_unhealthy_events_and_restores_health_on_valid_accept():
    """source_healthy=false never calls on_gesture; healthy accept restores health once."""
    controller = SpyController()
    now = 5.0
    bridge = GestureRuntimeBridge(controller, clock=lambda: now)

    # Stale unhealthy event must not flip camera health.
    stale_unhealthy = ProtocolGestureEvent(GestureLabel.THUMB_UP, 1, 3.0, False)
    assert bridge.receive_message(_message(stale_unhealthy)) is False
    assert controller.camera_health == []
    assert controller.gestures == []

    # Fresh unhealthy event notifies camera health once and never calls on_gesture.
    unhealthy = ProtocolGestureEvent(GestureLabel.THUMB_UP, 2, 4.9, False)
    assert bridge.receive_message(_message(unhealthy)) is False
    assert controller.gestures == []
    assert controller.camera_health == [False]

    # Repeated or older unhealthy event does not emit duplicate health callbacks.
    older_unhealthy = ProtocolGestureEvent(GestureLabel.UNKNOWN, 3, 4.8, False)
    repeated_unhealthy = ProtocolGestureEvent(GestureLabel.UNKNOWN, 4, 5.0, False)
    assert bridge.receive_message(_message(older_unhealthy)) is False
    assert bridge.receive_message(_message(repeated_unhealthy)) is False
    assert controller.camera_health == [False]

    # Next accepted healthy gesture restores camera health once and forwards coordinator event.
    now = 5.2
    healthy_thumb = ProtocolGestureEvent(GestureLabel.THUMB_UP, 5, 5.2, True)
    assert bridge.receive_message(_message(healthy_thumb)) is True
    assert controller.camera_health == [False, True]
    assert controller.gestures == [CoordinatorGestureEvent('thumb_up', 5.2)]

    # Subsequent accepted healthy event does not re-emit camera_health(True).
    now = 5.4
    assert bridge.receive_message(_message(
        ProtocolGestureEvent(GestureLabel.OPEN_PALM, 6, 5.4, True))) is True
    assert controller.camera_health == [False, True]
    assert controller.gestures == [
        CoordinatorGestureEvent('thumb_up', 5.2),
        CoordinatorGestureEvent('open_palm', 5.4),
    ]


def test_bridge_converts_accepted_protocol_events_and_suppresses_duplicates_and_holds():
    """Accepted protocol events become explicit coordinator GestureEvents once per edge."""
    controller = SpyController()
    now = 1.0
    bridge = GestureRuntimeBridge(controller, clock=lambda: now)

    first = ProtocolGestureEvent(GestureLabel.THUMB_UP, 2, 1.0, True)
    duplicate_seq = ProtocolGestureEvent(GestureLabel.OPEN_PALM, 2, 1.05, True)
    old_seq = ProtocolGestureEvent(GestureLabel.OPEN_PALM, 1, 1.05, True)
    held = ProtocolGestureEvent(GestureLabel.THUMB_UP, 3, 1.1, True)
    release = ProtocolGestureEvent(GestureLabel.NO_HAND, 4, 1.2, True)
    second = ProtocolGestureEvent(GestureLabel.THUMB_UP, 5, 1.3, True)

    assert bridge.receive_message(_message(first)) is True
    now = 1.05
    assert bridge.receive_message(_message(duplicate_seq)) is False
    assert bridge.receive_message(_message(old_seq)) is False
    now = 1.1
    assert bridge.receive_message(_message(held)) is False
    now = 1.2
    assert bridge.receive_message(_message(release)) is False
    now = 1.3
    assert bridge.receive_message(_message(second)) is True

    assert controller.gestures == [
        CoordinatorGestureEvent(label='thumb_up', timestamp=1.0),
        CoordinatorGestureEvent(label='thumb_up', timestamp=1.3),
    ]
    assert all(type(ev) is CoordinatorGestureEvent for ev in controller.gestures)


def test_bridge_subscribes_to_detected_gesture_and_owns_no_publishers():
    """The ROS node adapter subscribes to /detected_gesture and never publishes /cmd_vel."""
    controller = SpyController()
    node = FakeRosNode()
    bridge = GestureRuntimeBridge(
        controller, node=node, clock=lambda: 2.0, message_type=str)
    assert len(node.subscriptions) == 1
    subscription = node.subscriptions[0]
    assert subscription.topic == GESTURE_TOPIC
    assert not bridge.has_publisher('/cmd_vel')

    event = ProtocolGestureEvent(GestureLabel.OPEN_PALM, 1, 1.9, True)
    subscription.callback(_message(event))
    assert controller.gestures == [
        CoordinatorGestureEvent(label='open_palm', timestamp=1.9)]

    bridge.close()
    assert node.destroyed == [subscription]
    subscription.callback(_message(
        ProtocolGestureEvent(GestureLabel.CLOSED_FIST, 2, 2.0, True)))
    assert len(controller.gestures) == 1


def test_bridge_drives_real_runtime_controller_delivery_flow(tmp_path):
    """Accepted protocol events advance RuntimeController through pickup, dropoff, and home."""
    runtime, backend, events = delivery_runtime(tmp_path)
    now = 10.0
    worker = NavigationWorker(runtime, clock=lambda: now)
    try:
        runtime.process_text('giao hàng từ A đến B')
        assert wait_until(lambda: backend.calls == ['a'])
        assert wait_until(
            lambda: events['delivery_state'][-1] is DeliveryState.WAIT_PICKUP_CONFIRM)

        # Malformed, stale, and unhealthy events must not advance WAIT_PICKUP_CONFIRM.
        assert worker.receive_gesture('{malformed') is False
        assert worker.receive_gesture(_message(
            ProtocolGestureEvent(GestureLabel.THUMB_UP, 1, 8.0, True))) is False
        assert worker.receive_gesture(_message(
            ProtocolGestureEvent(GestureLabel.THUMB_UP, 2, 9.9, False))) is False
        assert backend.calls == ['a']
        assert events['delivery_state'][-1] is DeliveryState.WAIT_PICKUP_CONFIRM

        # First valid THUMB_UP confirms pickup and dispatches dropoff leg 'b'.
        assert worker.receive_gesture(_message(
            ProtocolGestureEvent(GestureLabel.THUMB_UP, 3, 9.9, True))) is True
        assert wait_until(lambda: backend.calls == ['a', 'b'])
        assert wait_until(
            lambda: events['delivery_state'][-1] is DeliveryState.WAIT_DROPOFF_CONFIRM)

        # Held THUMB_UP without release must not confirm dropoff early.
        now = 10.2
        assert worker.receive_gesture(_message(
            ProtocolGestureEvent(GestureLabel.THUMB_UP, 4, 10.2, True))) is False
        assert backend.calls == ['a', 'b']

        # Release then fresh THUMB_UP confirms dropoff and dispatches 'home'.
        now = 10.3
        assert worker.receive_gesture(_message(
            ProtocolGestureEvent(GestureLabel.NO_HAND, 5, 10.3, True))) is False
        now = 10.4
        assert worker.receive_gesture(_message(
            ProtocolGestureEvent(GestureLabel.THUMB_UP, 6, 10.4, True))) is True
        assert wait_until(lambda: backend.calls == ['a', 'b', 'home'])
        assert runtime.wait(2)
        assert events['delivery_state'][-1] is DeliveryState.IDLE
    finally:
        worker.detach()
        runtime.shutdown(2)


def test_unhealthy_gesture_event_pauses_active_leg_and_healthy_resumes(tmp_path):
    """Camera loss pauses an active leg without confirming wait; healthy event recovers."""
    backend = Backend(block=True)
    runtime, _, events = delivery_runtime(tmp_path, backend=backend)
    now = 5.0
    bridge = GestureRuntimeBridge(runtime, clock=lambda: now)
    try:
        runtime.process_text('Giao đến B')
        assert backend.entered.wait(2)
        unhealthy = ProtocolGestureEvent(GestureLabel.UNKNOWN, 1, 4.9, False)
        assert bridge.receive_message(_message(unhealthy)) is False
        assert wait_until(
            lambda: events['delivery_state'][-1] is DeliveryState.PAUSED)

        # Resume after healthy THUMB_UP.
        backend.block = False
        now = 5.2
        healthy_resume = ProtocolGestureEvent(GestureLabel.THUMB_UP, 2, 5.2, True)
        assert bridge.receive_message(_message(healthy_resume)) is True
        assert wait_until(
            lambda: events['delivery_state'][-1] is DeliveryState.WAIT_DROPOFF_CONFIRM)
        assert backend.calls == ['b', 'b']
    finally:
        bridge.close()
        backend.block = False
        runtime.shutdown(2)
