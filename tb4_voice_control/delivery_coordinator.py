"""Asynchronous owner for one semantic delivery task and its Nav2 legs."""

from collections import deque
from dataclasses import dataclass
import logging
import threading
import time

from tb4_voice_control.delivery import (
    CameraLost, CancelNavigation, ClosedFist, DeliveryMachine, DeliveryState,
    DeliveryTask, NavCanceled, NavFailed, Navigate, NavSucceeded, OpenPalm,
    PauseNavigation, ResumeNavigation, ThumbUp, Tick, WaitForGesture,
)
from tb4_voice_control.route_executor import CleanupState, LegProgress, RouteState


@dataclass(frozen=True)
class GestureEvent:
    """A gesture label and monotonically increasing capture timestamp."""

    label: str
    timestamp: float

    @classmethod
    def open_palm(cls, timestamp):
        return cls('open_palm', timestamp)

    @classmethod
    def thumb_up(cls, timestamp):
        return cls('thumb_up', timestamp)

    @classmethod
    def closed_fist(cls, timestamp):
        return cls('closed_fist', timestamp)


class DeliveryCoordinator:
    """Run reducer actions on one owner thread; serialize every backend call."""

    _GESTURES = {'thumb_up': ThumbUp, 'open_palm': OpenPalm,
                 'closed_fist': ClosedFist}

    def __init__(self, backend, regions, *, confirmation_timeout_seconds=30.0,
                 on_state=None, on_progress=None, on_error=None):
        self._backend = backend
        self._regions = {region.id: region for region in regions}
        self._machine = DeliveryMachine(confirmation_timeout_seconds)
        self._on_state = on_state
        self._on_progress = on_progress
        self._on_error = on_error
        self._condition = threading.Condition()
        self._events = deque()
        self._state = DeliveryState.IDLE
        self._worker = None
        self._cancel_event = None
        self._camera_healthy = True
        self._last_gesture_timestamp = float('-inf')
        self._locked = False

    @property
    def state(self):
        with self._condition:
            return self._state

    @property
    def cleanup_state(self):
        return getattr(self._backend, 'cleanup_state', CleanupState.QUIESCENT)

    def start(self, task):
        if not isinstance(task, DeliveryTask):
            raise TypeError('task must be a DeliveryTask')
        identifiers = (task.dropoff_id, task.home_id)
        if task.pickup_id is not None:
            identifiers += (task.pickup_id,)
        missing = [identifier for identifier in identifiers if identifier not in self._regions]
        if missing:
            raise ValueError(f'Unknown delivery region(s): {", ".join(missing)}')
        with self._condition:
            if (self._locked or self._state not in (DeliveryState.IDLE,
                                                    DeliveryState.CANCELED,
                                                    DeliveryState.FAILED)
                    or (self._worker is not None and self._worker.is_alive())
                    or self.cleanup_state is not CleanupState.QUIESCENT):
                return False
            if self._state in (DeliveryState.CANCELED, DeliveryState.FAILED):
                self._machine = DeliveryMachine(
                    self._machine.confirmation_timeout_seconds)
            self._events.clear()
            self._cancel_event = threading.Event()
            actions = self._machine.start(task)
            self._set_state(self._machine.state)
            self._worker = threading.Thread(target=self._run, args=(actions,),
                                            name='delivery-coordinator', daemon=True)
            self._worker.start()
        return True

    def on_gesture(self, event):
        if not isinstance(event, GestureEvent) or event.label not in self._GESTURES:
            return
        with self._condition:
            if event.timestamp <= self._last_gesture_timestamp:
                return
            self._last_gesture_timestamp = event.timestamp
            self._events.append(self._GESTURES[event.label]())
            if event.label in ('open_palm', 'closed_fist') and self._cancel_event is not None:
                self._cancel_event.set()
            self._condition.notify_all()

    def on_camera_health(self, healthy):
        with self._condition:
            healthy = bool(healthy)
            if healthy == self._camera_healthy:
                return
            self._camera_healthy = healthy
            if not healthy and self._state in (
                    DeliveryState.NAV_TO_PICKUP, DeliveryState.NAV_TO_DROPOFF,
                    DeliveryState.RETURN_HOME):
                self._events.append(CameraLost())
                if self._cancel_event is not None:
                    self._cancel_event.set()
                self._condition.notify_all()

    def cancel(self):
        self.on_gesture(GestureEvent.closed_fist(self._last_gesture_timestamp + 1))

    def wait(self, timeout=None):
        with self._condition:
            worker = self._worker
        if worker is None:
            return True
        if worker is threading.current_thread():
            return False
        worker.join(timeout)
        return not worker.is_alive()

    def _set_state(self, state):
        self._state = state
        self._notify(self._on_state, state)

    @staticmethod
    def _notify(callback, value):
        if callback is not None:
            try:
                callback(value)
            except Exception:
                logging.getLogger(__name__).exception('Delivery callback failed')

    def _run(self, actions):
        pending_actions = list(actions)
        while pending_actions:
            action = pending_actions.pop(0)
            if isinstance(action, WaitForGesture):
                pending_actions.extend(self._wait_for_event())
            elif isinstance(action, (Navigate, ResumeNavigation)):
                with self._condition:
                    self._cancel_event = threading.Event()
                    if any(isinstance(event, (OpenPalm, ClosedFist, CameraLost))
                           for event in self._events):
                        self._cancel_event.set()
                pending_actions.extend(self._navigate(action.region_id))
            elif isinstance(action, (PauseNavigation, CancelNavigation)):
                # The running backend call has returned before this action is handled.
                if isinstance(action, CancelNavigation):
                    pending_actions.extend(self._apply(NavCanceled()))
                elif self._machine.state is DeliveryState.PAUSED:
                    pending_actions.extend(self._wait_for_event())
        self._set_state(self._machine.state)

    def _navigate(self, region_id):
        # The owner thread prepares this event at action dispatch. Input callbacks
        # can therefore cancel the new leg even before execute() begins.
        with self._condition:
            cancel_event = self._cancel_event
        self._notify(self._on_progress, LegProgress(region_id))
        try:
            result = self._backend.execute(
                self._regions[region_id], cancel_event,
                lambda progress: self._notify(self._on_progress, progress))
        except Exception as error:
            self._notify(self._on_error, error)
            result = RouteState.FAILED
        cleanup = self.cleanup_state
        if cleanup is CleanupState.PENDING:
            cleanup = self._backend.wait_for_cleanup(None)
        if cleanup is CleanupState.FORCE_ABORTED:
            self._locked = True
            self._machine.state = DeliveryState.FAILED
            self._set_state(DeliveryState.FAILED)
            return []
        with self._condition:
            interrupt = self._events.popleft() if self._events else None
        if interrupt is not None and self._machine.state in (
                DeliveryState.NAV_TO_PICKUP, DeliveryState.NAV_TO_DROPOFF,
                DeliveryState.RETURN_HOME):
            actions = self._apply(interrupt)
            if isinstance(interrupt, ClosedFist):
                actions.extend(self._apply(NavCanceled()))
            if self._machine.state is DeliveryState.PAUSED or actions:
                return actions
        event = (NavSucceeded() if result is RouteState.SUCCEEDED else
                 NavCanceled() if result is RouteState.CANCELED else NavFailed())
        return self._apply(event)

    def _wait_for_event(self):
        while True:
            with self._condition:
                deadline = self._machine.confirmation_deadline
                remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
                if self._events:
                    event = self._events.popleft()
                elif remaining == 0:
                    event = Tick()
                else:
                    self._condition.wait(remaining)
                    continue
            actions = self._apply(event)
            if actions:
                return actions

    def _apply(self, event):
        previous = self._machine.state
        actions = self._machine.apply(event, time.monotonic())
        if self._machine.state is not previous:
            self._set_state(self._machine.state)
        if self._machine.state is DeliveryState.PAUSED and self._machine.confirmation_deadline:
            self._machine.confirmation_deadline = None
        return list(actions)
