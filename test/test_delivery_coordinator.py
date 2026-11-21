"""Exercise delivery orchestration without ROS or Qt."""

import threading
import time
from types import SimpleNamespace

from tb4_voice_control.delivery import (
    DeliveryMachine, DeliveryState, DeliveryTask,
)
from tb4_voice_control.delivery_coordinator import DeliveryCoordinator, GestureEvent
from tb4_voice_control.route_executor import CleanupState, RouteState


def wait_until(predicate, timeout=1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(.005)
    return predicate()


class PendingBackend:

    def __init__(self):
        self.region_calls = []
        self.entered = threading.Event()
        self.allow_return = threading.Event()
        self.condition = threading.Condition()
        self.cleanup_state = CleanupState.QUIESCENT
        self.cancel_observations = []

    def execute(self, region, cancel_event, on_progress):
        self.region_calls.append(region.id)
        if len(self.region_calls) > 1:
            return RouteState.SUCCEEDED
        self.entered.set()
        self.cancel_observations.append(cancel_event.is_set())
        cancel_event.wait(1)
        with self.condition:
            if self.cleanup_state is CleanupState.QUIESCENT:
                self.cleanup_state = CleanupState.PENDING
        self.allow_return.wait(1)
        return RouteState.CANCELED

    def wait_for_cleanup(self, timeout=None):
        with self.condition:
            self.condition.wait_for(
                lambda: self.cleanup_state is not CleanupState.PENDING, timeout)
            return self.cleanup_state

    def confirm_cleanup(self):
        with self.condition:
            self.cleanup_state = CleanupState.QUIESCENT
            self.condition.notify_all()
        self.allow_return.set()

    def finish_successfully(self):
        self.allow_return.set()
        with self.condition:
            self.cleanup_state = CleanupState.QUIESCENT
            self.condition.notify_all()

    def force_abort_cleanup(self):
        with self.condition:
            self.cleanup_state = CleanupState.FORCE_ABORTED
            self.condition.notify_all()
        self.allow_return.set()
        return True


def coordinator_with_pending_cleanup():
    backend = PendingBackend()
    regions = tuple(SimpleNamespace(id=value) for value in ('a', 'b', 'home'))
    return DeliveryCoordinator(backend, regions, confirmation_timeout_seconds=1), backend


def test_pause_waits_for_cleanup_before_resume_goal():
    coordinator, backend = coordinator_with_pending_cleanup()
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert backend.entered.wait(1)
    coordinator.on_gesture(GestureEvent.open_palm(1))
    coordinator.on_gesture(GestureEvent.thumb_up(2))
    time.sleep(.03)
    assert backend.region_calls == ['b']
    backend.confirm_cleanup()
    assert wait_until(lambda: backend.region_calls == ['b', 'b'])
    coordinator.cancel()
    backend.finish_successfully()
    assert coordinator.wait(1)


def test_interrupt_between_action_dispatch_and_execute_is_not_lost():
    backend = PendingBackend()
    regions = tuple(SimpleNamespace(id=value) for value in ('a', 'b', 'home'))
    coordinator = DeliveryCoordinator(backend, regions, confirmation_timeout_seconds=1)
    navigate = coordinator._navigate

    def interrupt_before_execute(region_id):
        coordinator.on_gesture(GestureEvent.open_palm(1))
        return navigate(region_id)

    coordinator._navigate = interrupt_before_execute
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert backend.entered.wait(1)
    assert backend.cancel_observations == [True]
    assert wait_until(lambda: backend.cleanup_state is CleanupState.PENDING)
    assert backend.region_calls == ['b']
    backend.confirm_cleanup()
    assert wait_until(lambda: coordinator.state is DeliveryState.PAUSED)
    coordinator.on_gesture(GestureEvent.thumb_up(2))
    assert wait_until(lambda: backend.region_calls == ['b', 'b'])
    backend.finish_successfully()
    assert coordinator.wait(1)


def test_camera_loss_during_navigation_waits_for_cleanup_before_resume():
    coordinator, backend = coordinator_with_pending_cleanup()
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert backend.entered.wait(1)
    coordinator.on_camera_health(False)
    assert wait_until(lambda: backend.cleanup_state is CleanupState.PENDING)
    assert backend.region_calls == ['b']
    backend.confirm_cleanup()
    assert wait_until(lambda: coordinator.state is DeliveryState.PAUSED)
    coordinator.on_camera_health(True)
    coordinator.on_gesture(GestureEvent.thumb_up(1))
    assert wait_until(lambda: backend.region_calls == ['b', 'b'])
    backend.finish_successfully()
    assert coordinator.wait(1)


def test_fist_during_pending_cleanup_does_not_send_home_early():
    coordinator, backend = coordinator_with_pending_cleanup()
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert backend.entered.wait(1)
    coordinator.on_gesture(GestureEvent.closed_fist(1))
    assert wait_until(lambda: backend.cleanup_state is CleanupState.PENDING)
    assert backend.region_calls == ['b']
    backend.confirm_cleanup()
    assert coordinator.wait(1)
    assert backend.region_calls == ['b', 'home']
    assert coordinator.state is DeliveryState.IDLE


def test_fresh_thumb_advances_to_home_only_after_confirmations():
    coordinator, backend = coordinator_with_pending_cleanup()
    outcomes = iter((RouteState.SUCCEEDED, RouteState.SUCCEEDED, RouteState.SUCCEEDED))
    backend.execute = lambda region, cancel, progress: (
        backend.region_calls.append(region.id) or next(outcomes))
    assert coordinator.start(DeliveryTask('a', 'b', 'home'))
    assert wait_until(lambda: coordinator.state is DeliveryState.WAIT_PICKUP_CONFIRM)
    coordinator.on_gesture(GestureEvent.thumb_up(1))
    assert wait_until(lambda: coordinator.state is DeliveryState.WAIT_DROPOFF_CONFIRM)
    coordinator.on_gesture(GestureEvent.thumb_up(2))
    assert coordinator.wait(1)
    assert coordinator.state is DeliveryState.IDLE
    assert backend.region_calls == ['a', 'b', 'home']


def test_confirmation_timeout_cancels_leg_then_returns_home():
    coordinator, backend = coordinator_with_pending_cleanup()
    backend.execute = lambda region, cancel, progress: (
        backend.region_calls.append(region.id) or RouteState.SUCCEEDED)
    coordinator._machine = DeliveryMachine(.03)
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert coordinator.wait(1)
    assert coordinator.state is DeliveryState.IDLE
    assert backend.region_calls == ['b', 'home']


def test_force_aborted_cleanup_locks_task_without_resume_or_home():
    coordinator, backend = coordinator_with_pending_cleanup()
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert backend.entered.wait(1)
    coordinator.on_gesture(GestureEvent.open_palm(1))
    assert backend.force_abort_cleanup()
    assert coordinator.wait(1)
    assert coordinator.state is DeliveryState.FAILED
    assert backend.region_calls == ['b']
    assert not coordinator.start(DeliveryTask(None, 'b', 'home'))


def test_camera_loss_pauses_navigation_but_does_not_confirm_wait():
    coordinator, backend = coordinator_with_pending_cleanup()
    backend.execute = lambda region, cancel, progress: RouteState.SUCCEEDED
    assert coordinator.start(DeliveryTask(None, 'b', 'home'))
    assert wait_until(lambda: coordinator.state is DeliveryState.WAIT_DROPOFF_CONFIRM)
    coordinator.on_camera_health(False)
    time.sleep(.03)
    assert coordinator.state is DeliveryState.WAIT_DROPOFF_CONFIRM
    coordinator.on_camera_health(True)
    coordinator.on_gesture(GestureEvent.thumb_up(1))
    assert coordinator.wait(1)
